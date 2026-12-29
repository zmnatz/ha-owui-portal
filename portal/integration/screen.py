"""Portal's viewer at a Home Assistant address, so screens need no other one."""

from __future__ import annotations

import json
import re
from http import HTTPStatus
from ipaddress import ip_address

import aiohttp
from aiohttp import hdrs, web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util.network import is_local
from yarl import URL

from .const import DOMAIN

SHORT_URL = "/portal"
# A browser is one screen. With ?screen=<name> it can be several, each with a
# cookie of its own, for frames next to each other on one page.
_SCREEN = "[a-z0-9]{1,32}"
# Under /api, where Home Assistant's service worker does not cache anything.
BASE = f"/api/{DOMAIN}/screen"
COOKIE = f"{DOMAIN}_screen"
COOKIE_SECONDS = 34560000

# What a screen needs, and nothing else: not Admin, the REST API or MCP.
_NAME = r"[\w%.~-]+"
_ROUTES = {
    "GET": re.compile(
        rf"/|/_app/(?:{_NAME}/)*{_NAME}|/pwa/{_NAME}|/pairings/{_NAME}|/events|/files/{_NAME}|/proxy"
    ),
    "POST": re.compile(rf"/pairings|/viewers/{_NAME}(?:/media)?"),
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
# No total: an event stream stays open for as long as the screen does.
_TIMEOUT = aiohttp.ClientTimeout(total=None, connect=10)

# Portal's viewer finds its own files wherever it is, but asks for data at the
# root of its address. This sends those requests here, also from the pages that
# it shows, which refer to shared files and Portal's proxy.
_SHIM = """<script>(() => {
  const base = %s;
  const move = (url) => typeof url === 'string' && url[0] === '/' && url[1] !== '/'
    && !url.startsWith(base + '/') ? base + url : url;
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
  const page = (html) => String(html).replace(/(["'`])\\/(files\\/|proxy\\?)/g, `$1${base}/$2`);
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


def _same_origin(request: web.Request) -> bool:
    origin = request.headers.get(hdrs.ORIGIN)
    return origin is None or origin.partition("://")[2].lower() == request.host.lower()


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


class ScreenView(HomeAssistantView):
    """Pass a screen's requests on to Portal.

    There is no Home Assistant login here. Portal's own approval guards what a
    screen may see, with a cookie. This never adds Home Assistant's Portal key.
    """

    name = f"api:{DOMAIN}:screen"
    url = f"/api/{DOMAIN}/{{screen:screen(?:-{_SCREEN})?}}{{path:/.*}}"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the view."""
        # Home Assistant's shared session keeps cookies. With those, a new
        # screen would pass for one that was approved.
        self._session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())

    async def get(self, request: web.Request, screen: str, path: str) -> web.StreamResponse:
        """Pass on a page, a file or the event stream."""
        return await self._pass_on(request)

    async def post(self, request: web.Request, screen: str, path: str) -> web.StreamResponse:
        """Pass on a request for approval, or a report from the screen."""
        return await self._pass_on(request)

    async def _pass_on(self, request: web.Request) -> web.StreamResponse:
        hass = request.app[KEY_HASS]
        base = f"/api/{DOMAIN}/{request.match_info['screen']}"
        path = request.rel_url.raw_path.removeprefix(base)
        if not _ROUTES[request.method].fullmatch(path) or {".", ".."} & {
            part.lower().replace("%2e", ".") for part in path.split("/")
        }:
            raise web.HTTPNotFound
        if not _allowed(hass, request):
            return web.Response(
                status=HTTPStatus.FORBIDDEN,
                text="Portal screens only open on your home network. If this screen is on it, "
                f"Home Assistant sees another address: {request.remote}",
            )
        if request.method == "POST" and not _same_origin(request):
            raise web.HTTPForbidden
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return web.Response(
                status=HTTPStatus.SERVICE_UNAVAILABLE,
                text="Portal is not connected. Add it in Settings > Devices & services.",
            )

        server = URL(entries[0].data[CONF_URL])
        query = request.rel_url.raw_query_string
        if path == "/events":
            # Portal has other streams here, for its Admin and for agents.
            query = "viewer=true&register=true"
        target = f"{str(server).rstrip('/')}{path}{'?' if query else ''}{query}"
        # Portal names its cookie after its own address.
        cookie = "__Host-portal" if server.scheme == "https" else f"portal_local_{server.port}"
        headers = {name: request.headers[name] for name in _REQUEST if name in request.headers}
        headers["Accept-Encoding"] = "identity"
        if hdrs.ORIGIN in request.headers:
            headers["Origin"] = str(server.origin())
        if token := request.cookies.get(COOKIE):
            headers["Cookie"] = f"{cookie}={token}"

        response: web.StreamResponse | None = None
        try:
            async with self._session.request(
                request.method,
                URL(target, encoded=True),
                data=request.content if request.method == "POST" else None,
                headers=headers,
                timeout=_TIMEOUT,
                allow_redirects=False,
            ) as upstream:
                kept = {n: upstream.headers[n] for n in _RESPONSE if n in upstream.headers}
                if path == "/" and upstream.status == HTTPStatus.OK:
                    kept.pop("Content-Length", None)
                    kept.pop("ETag", None)
                    kept.pop("Last-Modified", None)
                    page = (await upstream.text()).replace(
                        "<head>", "<head>" + _SHIM % json.dumps(base), 1
                    )
                    page = re.sub(r'(href|src)="/(?=_app/|pwa/)', rf'\1="{base}/', page)
                    return web.Response(body=page.encode(), headers=kept)
                response = web.StreamResponse(status=upstream.status, headers=kept)
                if cookie in upstream.cookies:
                    response.set_cookie(
                        COOKIE,
                        upstream.cookies[cookie].value,
                        path=base,
                        max_age=COOKIE_SECONDS,
                        httponly=True,
                        secure=request.scheme == "https",
                        samesite="Strict",
                    )
                await response.prepare(request)
                async for chunk in upstream.content.iter_any():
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
