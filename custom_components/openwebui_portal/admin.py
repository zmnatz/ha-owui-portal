"""Portal's Admin at a Home Assistant address, for its administrators.

A tab or a frame cannot send Home Assistant's access token. So whoever has no
cookie yet gets a page that signs in with the login that the browser has, or
else through Home Assistant's own login page.
"""

from __future__ import annotations

import json
import re
from functools import partial
from http import HTTPStatus
from urllib.parse import urlencode

import segno
from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.components.http.const import KEY_HASS_REFRESH_TOKEN_ID
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import HomeAssistant, callback
from yarl import URL

from .const import DOMAIN
from .logins import Logins
from .screen import SHORT_URL as SCREEN_URL
from .screen import (
    ADMIN_SHORT_URL,
    NAME,
    PAGE_FILE,
    PAGE_FILES,
    PICTURE_URL,
    RESPONSE_HEADERS,
    PortalPageView,
    goes_up,
    move_links,
    refuse_away,
    not_connected,
    same_origin,
)

# Under /api, where Home Assistant's service worker does not cache anything.
BASE = f"/api/{DOMAIN}/admin"
COOKIE = f"{DOMAIN}_admin"
PAGE = "/admin"

# What Admin's page asks for. Portal wants its admin key for all but the page.
# Where it says at which address a new screen finds Portal.
_ADD_SCREEN = "/admin/screens"
# Where it makes the link of a screen for a device without a browser.
_MAKES_LINK = re.compile(rf"{_ADD_SCREEN}(?:/{NAME}/link)?")
_ROUTES = {
    "GET": re.compile(
        rf"{PAGE}|/_app/(?:{NAME}/)*{NAME}|/pwa/{NAME}|/events|{PAGE_FILES}"
        rf"|/admin/(?:devices|keys|stores)|{_ADD_SCREEN}(?:/cast)?"
        rf"|/stores/{NAME}|/portal/history(?:/{NAME})?"
    ),
    "POST": re.compile(
        rf"/admin/(?:devices|keys)|/admin/devices/{NAME}/key|/stores"
        rf"|{_ADD_SCREEN}(?:/{NAME}/(?:link|show))?|/portal/history(?:/{NAME})?"
    ),
    "PATCH": re.compile(
        rf"/admin/(?:devices|keys|stores)/{NAME}|/stores/{NAME}|/portal/history/{NAME}"
    ),
    "DELETE": re.compile(
        rf"/admin/(?:pairings|devices|keys|stores)/{NAME}|/admin/devices/{NAME}/key"
        rf"|/portal/history(?:/{NAME})?"
    ),
}

_KEY_HEADER = "X-API-Key"
# What the page sends as its key, for Home Assistant's. A site elsewhere cannot
# send this header, and the browser never gets the key itself.
_OWN_KEY = "home-assistant"
# On answers that did not come from Portal, because there is no login.
_NO_LOGIN = {"X-Login-Needed": "true", "Cache-Control": "no-store"}

# Home Assistant restarted, or the login ended: go back to signing in.
_RENEW = """<script>(() => {
  const { fetch } = window;
  window.fetch = async (...request) => {
    const response = await fetch(...request);
    if (response.headers.has('X-Login-Needed')) location.reload();
    return response;
  };
})();</script>"""

# Portal's viewer is at the root of its own address, and Admin links to it there.
# At this address, that is Home Assistant.
_MOVE_LINKS = move_links("/", SCREEN_URL)

# Fills in Portal's form, also when it comes back because Portal restarted. An
# event from a script does not send a form by itself, so this repeats until
# Portal's code is there to take it. Who signs out or types a key is left alone.
_FILL_IN = """<script>(() => {
  // Signing out loads the page again, once.
  const signedOut = 'openwebui_portal_signed_out';
  let done = sessionStorage.getItem(signedOut) !== null, next = 0;
  sessionStorage.removeItem(signedOut);
  addEventListener('click', (event) => {
    if (event.target.closest?.('[aria-label="Sign out"]')) sessionStorage.setItem(signedOut, '');
  }, true);
  for (const type of ['keydown', 'paste']) {
    addEventListener(type, (event) => { if (event.target.id === 'key') done = true; }, true);
  }
  setInterval(() => {
    const input = document.querySelector('form #key');
    if (done || !input || input.disabled || Date.now() < next) return;
    input.value = %s;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    const taken = !input.form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    if (taken) next = Date.now() + 5000;
  }, 100);
})();</script>""" % json.dumps(_OWN_KEY)

_SIGN_IN = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light dark">
<title>Portal's Admin</title>
<style>
  body { font: 16px/1.5 system-ui, sans-serif; max-width: 34em; margin: 3em auto; padding: 0 1em }
  button { font: inherit; padding: .4em 1em }
</style>
<p id="text">Signing in with Home Assistant...</p>
<button id="button" hidden>Sign in with Home Assistant</button>
<noscript>Turn on JavaScript to sign in with Home Assistant.</noscript>
<script>
(async () => {
  const base = %(base)s, page = base + %(page)s, client = location.origin + '/', stateKey = %(state)s;
  // A link can name a page of Admin, such as #devices, which Home Assistant's login page drops.
  const pageKey = %(page_key)s;
  if (location.hash) sessionStorage.setItem(pageKey, location.hash);
  const text = document.getElementById('text'), button = document.getElementById('button');
  const send = (refresh_token) => fetch(base, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token }),
  });

  // Home Assistant's login page, which comes back here with a code.
  button.onclick = () => {
    const state = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16)).join('');
    sessionStorage.setItem(stateKey, state);
    location.href = '/auth/authorize?' + new URLSearchParams({
      response_type: 'code', client_id: client, redirect_uri: location.origin + page, state,
    });
  };

  async function fromLoginPage() {
    const query = new URLSearchParams(location.search), code = query.get('code');
    if (!code) return;
    history.replaceState(null, '', page);
    const state = sessionStorage.getItem(stateKey);
    sessionStorage.removeItem(stateKey);
    if (!state || state !== query.get('state')) return;
    const response = await fetch('/auth/token', {
      method: 'POST', body: new URLSearchParams({ grant_type: 'authorization_code', code, client_id: client }),
    });
    if (!response.ok) return;
    const token = (await response.json()).refresh_token, answer = await send(token);
    // Don't leave a login behind that is of no use here.
    if (!answer.ok) await fetch('/auth/revoke', { method: 'POST', body: new URLSearchParams({ token }) });
    return answer;
  }

  // Framed by the app's page, in Home Assistant.
  function fromAround() {
    try {
      for (let frame = window; frame !== frame.parent; frame = frame.parent) {
        const hass = frame.parent.document.querySelector('home-assistant')?.hass;
        if (hass) return hass.fetchWithAuth(base, { method: 'POST' });
      }
    } catch { /* Another site frames it. */ }
  }

  // Where Home Assistant's frontend keeps a login. Its own way to use one,
  // /auth/token, would count one that has ended as a failed login.
  function fromBrowser() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem('hassTokens')); } catch { /* None. */ }
    if (saved?.refresh_token) return send(saved.refresh_token);
  }

  let problem = "Portal's Admin needs a Home Assistant login. Sign in as an administrator.";
  try {
    const response = await fromLoginPage() ?? await fromAround() ?? await fromBrowser();
    if (response?.ok) {
      if (!(await fetch(page, { cache: 'no-store' })).headers.has('X-Login-Needed')) {
        // Going to another part of the same page would not load it again.
        history.replaceState(null, '', page + (sessionStorage.getItem(pageKey) ?? ''));
        sessionStorage.removeItem(pageKey);
        return location.reload();
      }
      problem = 'You are signed in, but this browser did not keep the cookie. Allow cookies for this address, then try again.';
    } else if (response) problem = await response.text();
  } catch {
    problem = 'Could not sign in with Home Assistant. Try again in a moment.';
  }
  text.textContent = problem;
  button.hidden = false;
})();
</script>
</html>
""" % {
    "base": json.dumps(BASE),
    "page": json.dumps(PAGE),
    "state": json.dumps(f"{DOMAIN}_state"),
    "page_key": json.dumps(f"{DOMAIN}_page"),
}


def _with_address(address: str, info: bytes) -> bytes:
    """Have Admin send new screens to an address. Portal only knows its own."""
    qr = segno.make_qr(address).svg_data_uri(scale=4, border=3)
    return json.dumps(json.loads(info) | {"url": address, "qr": qr}).encode()


def _with_link(origin: URL, made: bytes) -> bytes:
    """Have Admin show an image screen's link at Home Assistant's address."""
    result = json.loads(made)
    # A Google Cast device has no link to show.
    if "url" in result:
        result["url"] = f"{origin}{PICTURE_URL}/{URL(result['url']).name}"
    return json.dumps(result).encode()


class AdminShortUrlView(HomeAssistantView):
    """An address for Admin that is easy to type, and the one that Portal links to.

    A screen's script moves its link to ADMIN_SHORT_URL. Where that did not
    happen, such as on a page that was open before an update, the link still
    leads to /admin. This takes that address from a sidebar panel of that name,
    if there is one, when the panel is loaded directly.
    """

    name = f"{DOMAIN}:admin_short"
    url = ADMIN_SHORT_URL
    extra_urls = [PAGE]
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Go to Admin."""
        return web.Response(
            status=HTTPStatus.FOUND,
            headers={"Location": f"{BASE}{PAGE}", "Cache-Control": "no-store"},
        )


class AdminLoginView(HomeAssistantView):
    """Give an administrator's browser the cookie for Admin.

    It checks the login itself, because Home Assistant would count one that has
    ended as a failed login, and ban who still has it.
    """

    name = f"api:{DOMAIN}:admin_login"
    url = BASE
    requires_auth = False

    def __init__(self, logins: Logins) -> None:
        """Initialize the view."""
        self._logins = logins

    async def post(self, request: web.Request) -> web.Response:
        """Set the cookie, for an access token in the header or a refresh token in the body."""
        if (refused := refuse_away(request)) is not None:
            return refused
        if not same_origin(request):
            raise web.HTTPForbidden
        token_id = request.get(KEY_HASS_REFRESH_TOKEN_ID) or await self._sent_token_id(request)
        if token_id is None:
            return web.Response(
                status=HTTPStatus.UNAUTHORIZED,
                text="Your Home Assistant login has ended. Sign in as an administrator.",
                headers=_NO_LOGIN,
            )
        if not self._logins.valid(token_id, request):
            return web.Response(
                status=HTTPStatus.FORBIDDEN,
                text="Portal's Admin is for administrators of Home Assistant, and this "
                "login is not one. Sign in as an administrator.",
                headers=_NO_LOGIN,
            )
        response = web.Response(
            status=HTTPStatus.NO_CONTENT, headers={"Cache-Control": "no-store"}
        )
        self._logins.set_cookie(request, response, token_id)
        return response

    async def _sent_token_id(self, request: web.Request) -> str | None:
        """Return the id of the refresh token in the body, if there is one."""
        try:
            sent = (await request.json())["refresh_token"]
        except (ValueError, KeyError, TypeError):
            return None
        if not isinstance(sent, str):
            return None
        token = request.app[KEY_HASS].auth.async_get_refresh_token_by_token(sent)
        return token.id if token else None


class AdminView(PortalPageView):
    """Admin, on the home network and with an administrator's login.

    Portal checks its admin key on each request too. The page sends the one that
    the user typed, or asks for the one that Home Assistant has.
    """

    name = f"api:{DOMAIN}:admin"
    url = f"{BASE}{{path:/.*}}"
    page = PAGE
    response_headers = (
        *(*RESPONSE_HEADERS, "Referrer-Policy", "X-Frame-Options"),
        *("X-Proxy-Access", "X-Updated-At", "X-Updated-By"),
    )

    def __init__(self, hass: HomeAssistant, logins: Logins) -> None:
        """Initialize the view."""
        super().__init__(hass)
        self._logins = logins

    def _events_query(self, request: web.Request) -> str:
        viewer = request.query.get("viewer")
        return urlencode({"admin": "true"} | ({"viewer": viewer} if viewer else {}))

    async def get(self, request: web.Request, path: str) -> web.StreamResponse:
        """Pass on the page, or a request that it makes."""
        hass = request.app[KEY_HASS]
        path = request.rel_url.raw_path.removeprefix(BASE)
        file = PAGE_FILE.fullmatch(path) if request.method == "GET" else None
        if goes_up(path) or not (file or _ROUTES[request.method].fullmatch(path)):
            raise web.HTTPNotFound
        if (refused := refuse_away(request)) is not None:
            return refused
        # Not an exception, which would count as a failed login.
        if (login := self._logins.find(request, page=file and file[1])) is None:
            if request.method == "GET" and path == PAGE:
                return web.Response(text=_SIGN_IN, content_type="text/html", headers=_NO_LOGIN)
            return web.Response(
                status=HTTPStatus.UNAUTHORIZED,
                text=f"Open {ADMIN_SHORT_URL} to sign in as a Home Assistant administrator.",
                headers=_NO_LOGIN,
            )
        if request.method != "GET" and not same_origin(request):
            raise web.HTTPForbidden
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return not_connected()
        has_key = entries[0].runtime_data.manager.client.is_admin
        # A page in a preview must not get further than its own files.
        key = None if file else request.headers.get(_KEY_HEADER)
        if key == _OWN_KEY and has_key:
            key = entries[0].data[CONF_API_KEY]
        rewrite = None
        if request.method == "GET" and path == _ADD_SCREEN:
            rewrite = partial(_with_address, f"{request.url.origin()}{SCREEN_URL}")
        elif request.method == "POST" and _MAKES_LINK.fullmatch(path):
            rewrite = partial(_with_link, request.url.origin())
        return await self._fetch(
            request,
            URL(entries[0].data[CONF_URL]),
            file[2] if file else path,
            base=BASE,
            page_base=f"{BASE}/page-{login.page}",
            api_key=key,
            extra_head=_RENEW + _MOVE_LINKS + (_FILL_IN if has_key else ""),
            rewrite=rewrite,
            may_go_on=lambda: self._logins.valid(login.token_id, request),
        )

    post = patch = delete = get


@callback
def async_setup_admin(hass: HomeAssistant) -> None:
    """Register Admin and its login."""
    logins = Logins(hass, COOKIE, BASE, only_admins=True)
    hass.http.register_view(AdminShortUrlView())
    hass.http.register_view(AdminLoginView(logins))
    hass.http.register_view(AdminView(hass, logins))
