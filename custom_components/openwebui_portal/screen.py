"""Portal's viewer at a Home Assistant address, so that screens need no other one."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from http import HTTPStatus
from ipaddress import ip_address

import aiohttp
from aiohttp import hdrs, web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url, is_cloud_connection
from homeassistant.util.network import is_local
from yarl import URL

from .api import cookie_name
from .const import DOMAIN

SHORT_URL = "/portal"
ADMIN_SHORT_URL = f"{SHORT_URL}/admin"
# Followed by what Portal has after /screen/, in the link of a device that can only
# show pictures. A person may have to type it into that device.
PICTURE_URL = f"{SHORT_URL}/screen"
# A browser is one screen. With ?screen=<name> it can be several, each with a
# cookie of its own, for frames next to each other on one page.
_SCREEN = "[a-z0-9]{1,32}"
# Under /api, where Home Assistant's service worker does not cache anything.
BASE = f"/api/{DOMAIN}/screen"
COOKIE = f"{DOMAIN}_screen"
COOKIE_SECONDS = 34560000

# What a screen needs, and nothing else: not Admin, the REST API or MCP.
NAME = r"[\w%.~-]+"
VIEWER = rf"/|/_app/(?:{NAME}/)*{NAME}|/pwa/{NAME}|/events"
VIEWER_EVENTS = "viewer=true&register=true"
PAGE_FILES = rf"/files/{NAME}|/proxy"
# The same, at the address that a login has for them. See Login.page.
PAGE_FILE = re.compile(rf"/page-([\w-]+)({PAGE_FILES})")
_ROUTES = {
    "GET": re.compile(rf"{VIEWER}|{PAGE_FILES}|/pairings/{NAME}"),
    "POST": re.compile(rf"/pairings|/viewers/{NAME}(?:/media)?"),
}
_PICTURE_ROUTES = {
    "GET": re.compile(r"/[\w-]+\.(?:jpg|png)"),
    "POST": re.compile(r"/[\w-]+/input"),
}
_REQUEST = (
    *("Accept", "Content-Length", "Content-Type", "If-Modified-Since", "If-None-Match"),
    *("If-Range", "Last-Event-ID", "Range", "User-Agent"),
    *("X-Portal-Error", "X-Portal-Token"),
)
RESPONSE_HEADERS = (
    *("Accept-Ranges", "Access-Control-Allow-Origin", "Cache-Control", "Content-Length"),
    *("Content-Range", "Content-Type", "ETag", "Last-Modified", "Retry-After", "X-Viewer-Id"),
    "X-Accel-Buffering",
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


def move_links(href: str, url: str) -> str:
    """Return a script that points Portal's links to `href` to Home Assistant's address.

    Portal's code makes the links later on, so this changes them as they appear.
    """
    return """<script>(() => {
  new MutationObserver(() => {
    for (const link of document.querySelectorAll(%s)) link.setAttribute('href', %s);
  }).observe(document, { childList: true, subtree: true });
})();</script>""" % (json.dumps(f'a[href="{href}"]'), json.dumps(url))


# The screen that waits for approval links to Admin, on Portal's page of devices.
_MOVE_ADMIN_LINK = move_links("/admin#devices", f"{ADMIN_SHORT_URL}#devices")


def refuse_away(request: web.Request) -> web.Response | None:
    """Refuse a request that does not come from the home network."""
    try:
        if is_local(ip_address(request.remote or "")) and not is_cloud_connection(
            request.app[KEY_HASS]
        ):
            return None
    except ValueError:
        pass
    return web.Response(
        status=HTTPStatus.FORBIDDEN,
        text="Portal only opens on your home network. If this device is on it, "
        f"Home Assistant sees another address: {request.remote}",
    )


def not_connected() -> web.Response:
    """Say that there is no Portal to pass a request on to."""
    return web.Response(
        status=HTTPStatus.SERVICE_UNAVAILABLE,
        text="Portal is not connected. Add it in Settings > Devices & services.",
    )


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


class PortalPageView(HomeAssistantView):
    """Pass the requests of one of Portal's pages on to it.

    This has no login, so a subclass checks who asks, and for what.
    """

    requires_auth = False
    page: str
    response_headers = RESPONSE_HEADERS
    # Portal only lets a viewer pair or rename itself from Portal's own origin.
    sends_origin = True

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
        api_key: str | None = None,
        extra_head: str = "",
        page_base: str | None = None,
        rewrite: Callable[[bytes], bytes] | None = None,
        may_go_on: Callable[[], bool] = lambda: True,
    ) -> web.StreamResponse:
        """Answer with what Portal has at a path, for the viewer or the key given.

        The browser finds Portal at `base`, and the files of the pages it shows
        at `page_base`. `extra_head` is added to the page itself. `rewrite` changes
        a successful answer that is not the page. The answer ends once
        `may_go_on` says no.
        """
        query = request.rel_url.raw_query_string
        if path == "/events":
            # Portal has streams for screens, for its Admin and for agents here.
            query = self._events_query(request)
        target = f"{str(server).rstrip('/')}{path}{'?' if query else ''}{query}"
        headers = {
            name: request.headers[name] for name in _REQUEST if name in request.headers
        }
        headers["Accept-Encoding"] = "identity"
        if self.sends_origin and hdrs.ORIGIN in request.headers:
            headers["Origin"] = str(server.origin())
        if api_key:
            headers["X-API-Key"] = api_key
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
                is_page = path == self.page
                changes = upstream.status == HTTPStatus.OK and (is_page or rewrite)
                if changes or (rewrite and upstream.status == HTTPStatus.CREATED):
                    # These are about what Portal sent.
                    for name in ("Content-Length", "ETag", "Last-Modified"):
                        kept.pop(name, None)
                    if rewrite and not is_page:
                        body = rewrite(await upstream.read())
                        return web.Response(status=upstream.status, body=body, headers=kept)
                    shim = _SHIM % (json.dumps(base), json.dumps(page_base or base))
                    page = (await upstream.text()).replace(
                        "<head>", "<head>" + shim + extra_head, 1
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


class ScreenView(PortalPageView):
    """A screen. Portal's own approval guards what it may see, with a cookie.

    A new one has no login, so the internet should not get to ask for approval.
    """

    name = f"api:{DOMAIN}:screen"
    url = f"/api/{DOMAIN}/{{screen:screen(?:-{_SCREEN})?}}{{path:/.*}}"
    page = "/"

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
        """Pass on a page, a file or the event stream, or a request for approval or report."""
        base = f"/api/{DOMAIN}/{screen}"
        path = request.rel_url.raw_path.removeprefix(base)
        if goes_up(path) or not _ROUTES[request.method].fullmatch(path):
            raise web.HTTPNotFound
        if (refused := refuse_away(request)) is not None:
            return refused
        if request.method != "GET" and not same_origin(request):
            raise web.HTTPForbidden
        entries = request.app[KEY_HASS].config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return not_connected()
        return await self._fetch(
            request,
            URL(entries[0].data[CONF_URL]),
            path,
            base=base,
            token=request.cookies.get(COOKIE),
            extra_head=_MOVE_ADMIN_LINK,
        )

    post = get


class PictureView(PortalPageView):
    """Pictures of a screen, for a device without a browser, and what is tapped on it.

    The secret in the link is all that such a device has, and Portal checks it.
    """

    name = f"{DOMAIN}:picture"
    url = f"{PICTURE_URL}{{path:/.*}}"
    # None of what this passes on is a page.
    page = ""
    response_headers = (*RESPONSE_HEADERS, "X-Content-Type-Options")

    async def get(self, request: web.Request, path: str) -> web.StreamResponse:
        """Pass on a picture, or an input."""
        path = request.rel_url.raw_path.removeprefix(PICTURE_URL)
        if not _PICTURE_ROUTES[request.method].fullmatch(path):
            raise web.HTTPNotFound
        if (refused := refuse_away(request)) is not None:
            return refused
        if request.method != "GET" and not same_origin(request):
            raise web.HTTPForbidden
        entries = request.app[KEY_HASS].config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return not_connected()
        server = URL(entries[0].data[CONF_URL])
        return await self._fetch(request, server, f"/screen{path}", base=PICTURE_URL)

    post = get


@callback
def picture_link(hass: HomeAssistant, link: str) -> str:
    """Return Portal's picture link at Home Assistant's address, which devices can reach."""
    try:
        home = get_url(hass, allow_cloud=False)
    except NoURLAvailableError:
        home = ""
    return f"{home}{PICTURE_URL}/{URL(link).name}"


class _HideLinks(logging.Filter):
    """Keep the links to pictures out of the log. Whoever has one can see the screen."""

    _secret = re.compile(rf"({PICTURE_URL}/)[\w-]+")

    def filter(self, record: logging.LogRecord) -> bool:
        """Take the secret out of a message, and let it through."""
        message = record.getMessage()
        if PICTURE_URL in message:
            record.msg, record.args = self._secret.sub(r"\1...", message), ()
        return True


_HIDE_LINKS = _HideLinks()
# Those that write the address of a request. A filter only sees what its own logger gets.
_REQUEST_LOGGERS = (
    "aiohttp.access",
    "homeassistant.components.http.ban",
    "homeassistant.components.http.security_filter",
    "homeassistant.components.http.auth",
    "homeassistant.helpers.http",
)


@callback
def async_setup_screens(hass: HomeAssistant) -> None:
    """Register the addresses that screens use."""
    for name in _REQUEST_LOGGERS:
        logging.getLogger(name).addFilter(_HIDE_LINKS)
    for view in (ScreenView(hass), ShortUrlView(), PictureView(hass)):
        hass.http.register_view(view)
