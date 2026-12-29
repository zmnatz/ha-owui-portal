"""Portal's viewer and Admin at a Home Assistant address, so they need no other one."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from http import HTTPStatus
from ipaddress import ip_address
from urllib.parse import urlencode

import aiohttp
from aiohttp import hdrs, web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util.network import is_local
from yarl import URL

from .api import cookie_name
from .const import DOMAIN

SHORT_URL = "/portal"
ADMIN_SHORT_URL = "/portal/admin"
# A browser is one screen. With ?screen=<name> it can be several, each with a
# cookie of its own, for frames next to each other on one page.
_SCREEN = "[a-z0-9]{1,32}"
# Under /api, where Home Assistant's service worker does not cache anything.
BASE = f"/api/{DOMAIN}/screen"
ADMIN_BASE = f"/api/{DOMAIN}/admin"
COOKIE = f"{DOMAIN}_screen"
COOKIE_SECONDS = 34560000

# What a screen needs, and nothing else: not Admin, the REST API or MCP.
NAME = r"[\w%.~-]+"
VIEWER = rf"/|/_app/(?:{NAME}/)*{NAME}|/pwa/{NAME}|/events"
VIEWER_EVENTS = "viewer=true&register=true"
PAGE_FILES = rf"/files/{NAME}|/proxy"
_SCREEN_ROUTES = {
    "GET": re.compile(rf"{VIEWER}|{PAGE_FILES}|/pairings/{NAME}"),
    "POST": re.compile(rf"/pairings|/viewers/{NAME}(?:/media)?"),
}
# What Admin's page asks for. Portal wants its admin key for all but the page.
_ADMIN_ROUTES = {
    "GET": re.compile(
        rf"/admin|/_app/(?:{NAME}/)*{NAME}|/pwa/{NAME}|/events|/files/{NAME}|/proxy"
        rf"|/admin/(?:viewers|keys|stores)|/stores/{NAME}|/portal/history(?:/{NAME})?"
    ),
    "POST": re.compile(rf"/admin/(?:viewers|keys)|/portal/history(?:/{NAME})?"),
    "PATCH": re.compile(
        rf"/admin/(?:viewers|keys|stores)/{NAME}|/stores/{NAME}|/portal/history/{NAME}"
    ),
    "DELETE": re.compile(
        rf"/admin/(?:pairings|viewers|keys|stores)/{NAME}|/portal/history(?:/{NAME})?"
    ),
}
_REQUEST = (
    *("Accept", "Content-Length", "Content-Type", "If-Modified-Since", "If-None-Match"),
    *("If-Range", "Last-Event-ID", "Range", "User-Agent"),
    *("X-Portal-Error", "X-Portal-Token"),
)
_RESPONSE = (
    *("Accept-Ranges", "Access-Control-Allow-Origin", "Cache-Control", "Content-Length"),
    *("Content-Range", "Content-Type", "ETag", "Last-Modified", "Retry-After", "X-Viewer-Id"),
    "X-Accel-Buffering",
)
# Also for Admin, which sends the key that the user signed in with.
_ADMIN_REQUEST = (*_REQUEST, "X-API-Key")
_ADMIN_RESPONSE = (
    *(*_RESPONSE, "Referrer-Policy", "X-Frame-Options"),
    *("X-Proxy-Access", "X-Updated-At", "X-Updated-By"),
)
# No total: an event stream stays open for as long as the screen does.
_TIMEOUT = aiohttp.ClientTimeout(total=None, connect=10)

# Portal's viewer finds its own files wherever it is, but asks for data at the
# root of its address. This sends those requests here, also from the pages that
# it shows, which refer to shared files and Portal's proxy.
_SHIM = """<script>(() => {
  const base = %s, pageBase = %s;
  const move = (url) => {
    if (url instanceof URL && url.origin === location.origin) url = url.pathname + url.search;
    return typeof url === 'string' && url[0] === '/' && url[1] !== '/'
      && !url.startsWith(base + '/') ? base + url : url;
  };
  const { fetch, EventSource } = window;
  window.fetch = (url, options) => fetch(move(url), options);
  // A screen stays open for months. Load the new viewer when Portal was updated.
  let version;
  const renew = async () => {
    try {
      const response = await fetch(base + '/_app/version.json', { cache: 'no-store' });
      if (!response.ok) return;
      const now = (await response.json()).version;
      if (version && now !== version) location.reload();
      version = now;
    } catch { /* The next connection tries again. */ }
  };
  window.EventSource = class extends EventSource {
    constructor(url, options) {
      super(move(url), options);
      this.addEventListener('open', renew);
    }
  };
  const page = (html) => String(html).replace(/(["'`])\\/(files\\/|proxy\\?)/g, `$1${pageBase}/$2`);
  const { setAttribute } = Element.prototype;
  Element.prototype.setAttribute = function (name, value) {
    setAttribute.call(this, name, name === 'srcdoc' ? page(value) : value);
  };
  const srcdoc = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, 'srcdoc');
  Object.defineProperty(HTMLIFrameElement.prototype, 'srcdoc', {
    ...srcdoc, set(value) { srcdoc.set.call(this, page(value)); },
  });
})();</script>"""


def _allowed(hass: HomeAssistant, request: web.Request) -> bool:
    """Tell whether a request comes from the home network.

    A new screen has no login, so the internet should not get to ask for one.
    """
    try:
        return is_local(ip_address(request.remote or "")) and not is_cloud_connection(hass)
    except ValueError:
        return False


def same_origin(request: web.Request) -> bool:
    """Tell whether a request comes from Home Assistant's own pages, or from no page."""
    origin = request.headers.get(hdrs.ORIGIN)
    return origin is None or origin.partition("://")[2].lower() == request.host.lower()


def goes_up(path: str) -> bool:
    """Tell whether a path has parts that lead out of it."""
    return not {".", ".."}.isdisjoint(
        part.lower().replace("%2e", ".") for part in path.split("/")
    )


class ShortUrlView(HomeAssistantView):
    """An address that is easy to type on a tablet."""

    name = f"{DOMAIN}:short"
    url = SHORT_URL
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Go to the viewer."""
        screen = request.query.get("screen")
        if screen and not re.fullmatch(_SCREEN, screen):
            return web.Response(
                status=HTTPStatus.BAD_REQUEST,
                text="A screen's name has up to 32 lowercase letters and digits.",
            )
        base = f"{BASE}-{screen}" if screen else BASE
        return web.Response(
            status=HTTPStatus.FOUND, headers={"Location": f"{base}/", "Cache-Control": "no-store"}
        )


class AdminShortUrlView(HomeAssistantView):
    """An address for Admin that is easy to type."""

    name = f"{DOMAIN}:admin_short"
    url = ADMIN_SHORT_URL
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Go to Admin."""
        return web.Response(
            status=HTTPStatus.FOUND,
            headers={"Location": f"{ADMIN_BASE}/admin", "Cache-Control": "no-store"},
        )


class PortalPageView(HomeAssistantView):
    """Pass the requests of one of Portal's pages on to it.

    This has no login, so a subclass checks who asks, and for what. It never
    adds Home Assistant's Portal key.
    """

    requires_auth = False
    page: str
    routes: dict[str, re.Pattern[str]]
    request_headers = _REQUEST
    response_headers = _RESPONSE
    # Portal only lets a viewer pair or rename itself from Portal's own origin.
    sends_origin = True
    # Added to the page.
    extra_head = ""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the view."""
        # Home Assistant's shared session keeps cookies. With those, a new
        # screen would pass for one that was approved.
        self._session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())

    def _events_query(self, request: web.Request) -> str:
        """Return which of Portal's event streams the page may open."""
        raise NotImplementedError

    def _set_token(
        self, request: web.Request, response: web.StreamResponse, base: str, token: str
    ) -> None:
        """Handle a token that Portal gave the browser. It is dropped here."""

    async def _fetch(
        self,
        request: web.Request,
        server: URL,
        path: str,
        *,
        base: str,
        token: str | None = None,
        page_base: str | None = None,
        may_go_on: Callable[[], bool] = lambda: True,
    ) -> web.StreamResponse:
        """Answer with what Portal has at a path, for the viewer with this token.

        The browser finds Portal at `base`, and the files of the pages it shows
        at `page_base`. The answer ends once `may_go_on` says no.
        """
        query = request.rel_url.raw_query_string
        if path == "/events":
            # Portal has streams for screens, for its Admin and for agents here.
            query = self._events_query(request)
        target = f"{str(server).rstrip('/')}{path}{'?' if query else ''}{query}"
        headers = {
            name: request.headers[name] for name in self.request_headers if name in request.headers
        }
        headers["Accept-Encoding"] = "identity"
        if self.sends_origin and hdrs.ORIGIN in request.headers:
            headers["Origin"] = str(server.origin())
        if token:
            headers["Cookie"] = f"{cookie_name(server)}={token}"

        response: web.StreamResponse | None = None
        try:
            async with self._session.request(
                request.method,
                URL(target, encoded=True),
                data=request.content if request.can_read_body else None,
                headers=headers,
                timeout=_TIMEOUT,
                allow_redirects=False,
            ) as upstream:
                kept = {
                    name: upstream.headers[name]
                    for name in self.response_headers
                    if name in upstream.headers
                }
                if path == self.page and upstream.status == HTTPStatus.OK:
                    kept.pop("Content-Length", None)
                    kept.pop("ETag", None)
                    kept.pop("Last-Modified", None)
                    shim = _SHIM % (json.dumps(base), json.dumps(page_base or base))
                    page = (await upstream.text()).replace(
                        "<head>", "<head>" + shim + self.extra_head, 1
                    )
                    page = re.sub(r'(href|src)="/(?=_app/|pwa/)', rf'\1="{base}/', page)
                    return web.Response(body=page.encode(), headers=kept)
                response = web.StreamResponse(status=upstream.status, headers=kept)
                if cookie := upstream.cookies.get(cookie_name(server)):
                    self._set_token(request, response, base, cookie.value)
                await response.prepare(request)
                async for chunk in upstream.content.iter_any():
                    if not may_go_on():
                        break
                    await response.write(chunk)
                await response.write_eof()
                return response
        except ConnectionResetError:
            # The screen went away. There is no one left to answer.
            if response is not None:
                return response
            raise
        except (aiohttp.ClientError, TimeoutError):
            if response is not None and response.prepared:
                # The screen reconnects by itself.
                return response
            return web.Response(status=HTTPStatus.BAD_GATEWAY, text="Cannot reach Portal")


class _HomePageView(PortalPageView):
    """A page without a login, which only opens on the home network."""

    async def _pass_on(
        self, request: web.Request, base: str, token: str | None = None
    ) -> web.StreamResponse:
        hass = request.app[KEY_HASS]
        path = request.rel_url.raw_path.removeprefix(base)
        if not self.routes[request.method].fullmatch(path) or goes_up(path):
            raise web.HTTPNotFound
        if not _allowed(hass, request):
            return web.Response(
                status=HTTPStatus.FORBIDDEN,
                text="Portal only opens on your home network. If this device is on it, "
                f"Home Assistant sees another address: {request.remote}",
            )
        if request.method != "GET" and not same_origin(request):
            raise web.HTTPForbidden
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return web.Response(
                status=HTTPStatus.SERVICE_UNAVAILABLE,
                text="Portal is not connected. Add it in Settings > Devices & services.",
            )

        return await self._fetch(
            request, URL(entries[0].data[CONF_URL]), path, base=base, token=token
        )


class ScreenView(_HomePageView):
    """A screen. Portal's own approval guards what it may see, with a cookie."""

    name = f"api:{DOMAIN}:screen"
    url = f"/api/{DOMAIN}/{{screen:screen(?:-{_SCREEN})?}}{{path:/.*}}"
    page = "/"
    routes = _SCREEN_ROUTES

    def _events_query(self, request: web.Request) -> str:
        return VIEWER_EVENTS

    def _set_token(
        self, request: web.Request, response: web.StreamResponse, base: str, token: str
    ) -> None:
        response.set_cookie(
            COOKIE,
            token,
            path=base,
            max_age=COOKIE_SECONDS,
            httponly=True,
            secure=request.scheme == "https",
            samesite="Strict",
        )

    async def get(self, request: web.Request, screen: str, path: str) -> web.StreamResponse:
        """Pass on a page, a file or the event stream."""
        return await self._pass_on(
            request, f"/api/{DOMAIN}/{screen}", request.cookies.get(COOKIE)
        )

    async def post(self, request: web.Request, screen: str, path: str) -> web.StreamResponse:
        """Pass on a request for approval, or a report from the screen."""
        return await self._pass_on(
            request, f"/api/{DOMAIN}/{screen}", request.cookies.get(COOKIE)
        )


class AdminView(_HomePageView):
    """Admin. The user signs in there with Portal's admin key.

    The page sends that key with each request, and Portal checks it.
    """

    name = f"api:{DOMAIN}:admin"
    url = f"{ADMIN_BASE}{{path:/.*}}"
    page = "/admin"
    routes = _ADMIN_ROUTES
    request_headers = _ADMIN_REQUEST
    response_headers = _ADMIN_RESPONSE

    def _events_query(self, request: web.Request) -> str:
        viewer = request.query.get("viewer")
        return urlencode({"admin": "true"} | ({"viewer": viewer} if viewer else {}))

    async def get(self, request: web.Request, path: str) -> web.StreamResponse:
        """Pass on the page, or a request that it makes."""
        return await self._pass_on(request, ADMIN_BASE)

    post = patch = delete = get
