"""What a card in the browser talks to: its status, a login for its frame, and Portal's viewer.

A frame cannot send Home Assistant's access token. So the card, which is signed
in, asks for a cookie first. It works for as long as that login does.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path
from typing import Any

import probatio
from aiohttp import web
from homeassistant.components import websocket_api
from homeassistant.components.http import KEY_HASS, HomeAssistantView, StaticPathConfig
from homeassistant.components.http.auth_util import async_user_not_allowed_do_auth
from homeassistant.components.http.const import KEY_HASS_REFRESH_TOKEN_ID
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.loader import async_get_integration
from homeassistant.util import slugify
from yarl import URL

from .api import PortalError
from .const import DOMAIN
from .screen import (
    NAME,
    PAGE_FILES,
    VIEWER,
    VIEWER_EVENTS,
    PortalPageView,
    goes_up,
    same_origin,
)

# Under /api, where Home Assistant's service worker does not cache anything.
BASE = f"/api/{DOMAIN}/card"
COOKIE = f"{DOMAIN}_card"
SCRIPT_URL = f"/api/{DOMAIN}/card.js"
_UPDATE = f"{DOMAIN}_card_update"

# Less than a screen gets: no approval, and no camera or microphone.
_ROUTES = {
    "GET": re.compile(VIEWER),
    "POST": re.compile(rf"/pairings|/viewers/{NAME}"),
}
# Browsers send no cookies from the sandbox that pages run in. So the address of
# their files has a secret of its own, which opens nothing else.
_PAGE = re.compile(rf"/page-([\w-]+)({PAGE_FILES})")


@dataclass(frozen=True, slots=True)
class _Login:
    """What lets the frames of one Home Assistant login in."""

    refresh_token: str
    cookie: str = field(default_factory=secrets.token_urlsafe)
    page: str = field(default_factory=secrets.token_urlsafe)


class _Logins:
    """The logins that have a card open. Gone after a restart, when cards ask again."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._by_token: dict[str, _Login] = {}

    @callback
    def get(self, refresh_token: str) -> _Login:
        """Return the login of a refresh token, which may be a new one."""
        if refresh_token not in self._by_token:
            self._by_token[refresh_token] = _Login(refresh_token)
            self._hass.auth.async_register_revoke_token_callback(
                refresh_token, lambda: self._by_token.pop(refresh_token, None)
            )
        return self._by_token[refresh_token]

    @callback
    def find(self, request: web.Request, *, page: str | None = None) -> _Login | None:
        """Return the login that a request belongs to, if it may still be used."""
        given = request.cookies.get(COOKIE, "") if page is None else page
        for login in self._by_token.values():
            secret = login.cookie if page is None else login.page
            if secrets.compare_digest(secret.encode(), given.encode()):
                return login if self.valid(login, request) else None
        return None

    @callback
    def valid(self, login: _Login, request: web.Request) -> bool:
        """Tell whether Home Assistant still accepts a login from this address."""
        token = self._hass.auth.async_get_refresh_token(login.refresh_token)
        return token is not None and not async_user_not_allowed_do_auth(
            self._hass, token.user, request
        )


class CardLoginView(HomeAssistantView):
    """Give a signed-in card the cookie for its frame."""

    name = f"api:{DOMAIN}:card_login"
    url = BASE

    def __init__(self, logins: _Logins) -> None:
        """Initialize the view."""
        self._logins = logins

    async def post(self, request: web.Request) -> web.Response:
        """Set the cookie. Every card of this login gets the same one."""
        response = web.Response(
            status=HTTPStatus.NO_CONTENT, headers={"Cache-Control": "no-store"}
        )
        response.set_cookie(
            COOKIE,
            self._logins.get(request[KEY_HASS_REFRESH_TOKEN_ID]).cookie,
            path=BASE,
            httponly=True,
            secure=request.scheme == "https",
            samesite="Strict",
        )
        return response


class CardView(PortalPageView):
    """The viewer in a card's frame, which gets the token of the dashboard's viewer.

    This works away from home, so it checks the login itself on every request.
    """

    name = f"api:{DOMAIN}:card"
    url = f"{BASE}/{{key:[a-z0-9_]+}}{{path:/.*}}"
    page = "/"
    routes = _ROUTES
    sends_origin = False
    # Cards take no clicks, and this button covers the page until the viewer is idle.
    extra_head = '<style>button[aria-label="Viewer settings"] { display: none }</style>'

    def __init__(self, hass: HomeAssistant, logins: _Logins) -> None:
        """Initialize the view."""
        super().__init__(hass)
        self._logins = logins

    def _events_query(self, request: web.Request) -> str:
        return VIEWER_EVENTS

    async def get(self, request: web.Request, key: str, path: str) -> web.StreamResponse:
        """Pass on the viewer, the event stream, or a file of the page."""
        return await self._pass_on(request, key)

    async def post(self, request: web.Request, key: str, path: str) -> web.StreamResponse:
        """Pass on a report from the viewer."""
        return await self._pass_on(request, key)

    async def _pass_on(self, request: web.Request, key: str) -> web.StreamResponse:
        hass = request.app[KEY_HASS]
        base = f"{BASE}/{key}"
        path = request.rel_url.raw_path.removeprefix(base)
        page = _PAGE.fullmatch(path) if request.method == "GET" else None
        if goes_up(path) or not (page or self.routes[request.method].fullmatch(path)):
            raise web.HTTPNotFound
        # Not an exception, which would count as a failed login and get a wall
        # tablet banned after Home Assistant restarts.
        if (login := self._logins.find(request, page=page and page[1])) is None:
            return web.Response(
                status=HTTPStatus.UNAUTHORIZED, text="Open this from a Home Assistant dashboard."
            )
        if request.method == "POST" and not same_origin(request):
            raise web.HTTPForbidden
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return web.Response(
                status=HTTPStatus.SERVICE_UNAVAILABLE, text="Portal is not connected"
            )
        cards = entries[0].runtime_data.manager.cards
        if (viewer := cards.viewers.get(key)) is None:
            raise web.HTTPNotFound
        if path == "/pairings":
            # Portal would take an unknown token as a request for a new viewer.
            return self.json({"status": "approved", "id": viewer.id, "name": ""})

        def may_go_on() -> bool:
            cards.touch(key)
            return self._logins.valid(login, request)

        return await self._fetch(
            request,
            URL(entries[0].data[CONF_URL]),
            page[2] if page else path,
            base=base,
            page_base=f"{base}/page-{login.page}",
            token=viewer.token,
            may_go_on=may_go_on,
        )


@callback
def async_update_cards(hass: HomeAssistant) -> None:
    """Have open cards check whether they can show their dashboard."""
    async_dispatcher_send(hass, _UPDATE)


async def _async_status(hass: HomeAssistant, name: str, is_admin: bool) -> dict[str, Any]:
    """Return what a card shows. For an administrator this starts the dashboard's viewer."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries or not entries[0].runtime_data.coordinator.last_update_success:
        return {"status": "not_connected"}
    manager = entries[0].runtime_data.manager
    key = slugify(name)
    if key not in manager.dashboards:
        return {"status": "not_found"}
    if not manager.client.is_admin:
        return {"status": "limited_key"}
    if key not in manager.cards.viewers:
        if not is_admin:
            return {"status": "not_started"}
        try:
            await manager.async_start_card(name)
        except PortalError as err:
            return {"status": "failed", "error": str(err)}
    return {"status": "ready", "path": f"{BASE}/{key}/"}


@websocket_api.websocket_command(
    {probatio.Required("type"): f"{DOMAIN}/card", probatio.Required("dashboard"): cv.string}
)
@websocket_api.async_response
async def _ws_card(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell a card what it can show, now and whenever that changes."""
    last: dict[str, Any] | None = None
    running = again = False

    async def check() -> None:
        nonlocal last, running, again
        if running:
            again = True
            return
        running = True
        try:
            while True:
                again = False
                status = await _async_status(hass, msg["dashboard"], connection.user.is_admin)
                if msg["id"] not in connection.subscriptions:
                    return
                if status != last:
                    last = status
                    connection.send_event(msg["id"], status)
                if not again:
                    return
        finally:
            running = False

    @callback
    def update() -> None:
        hass.async_create_task(check(), f"{DOMAIN} card status", eager_start=True)

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, _UPDATE, update)
    connection.send_result(msg["id"])
    await check()


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/dashboards"})
@websocket_api.require_admin
@callback
def _ws_dashboards(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell the card's editor which dashboards there are, or what is in the way."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    result: dict[str, Any] = {"connected": bool(entries), "limited_key": False, "dashboards": []}
    if entries:
        manager = entries[0].runtime_data.manager
        result["limited_key"] = not manager.client.is_admin
        result["dashboards"] = sorted(
            (dashboard.name for dashboard in manager.dashboards.values()), key=str.casefold
        )
    connection.send_result(msg["id"], result)


async def async_setup_cards(hass: HomeAssistant) -> None:
    """Register the card with the frontend, and what it talks to."""
    logins = _Logins(hass)
    hass.http.register_view(CardLoginView(logins))
    hass.http.register_view(CardView(hass, logins))
    websocket_api.async_register_command(hass, _ws_card)
    websocket_api.async_register_command(hass, _ws_dashboards)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(SCRIPT_URL, str(Path(__file__).parent / "www" / "card.js"))]
    )
    if "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url

        version = (await async_get_integration(hass, DOMAIN)).version
        add_extra_js_url(hass, f"{SCRIPT_URL}?v={version}")
