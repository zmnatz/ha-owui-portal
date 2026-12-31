"""Client for the Portal REST API."""

from __future__ import annotations

from dataclasses import dataclass
from http.cookies import SimpleCookie
from typing import Any

import aiohttp
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.json import json_dumps
from yarl import URL

from .const import CAST_SECONDS, CAST_SIZE, RESPONSE_SECONDS, SOUND_SECONDS, STORE_WAIT

TIMEOUT = aiohttp.ClientTimeout(total=15)
CAST_TIMEOUT = aiohttp.ClientTimeout(total=CAST_SECONDS)
STATE_KEY = "home_assistant"
TICKS_KEY = "home_assistant_ticks"


class PortalError(HomeAssistantError):
    """Portal could not be reached or refused the request."""


class PortalAuthError(PortalError):
    """The API key is invalid, expired or revoked."""


class PortalForbiddenError(PortalError):
    """The API key may not do this."""


class PortalConflictError(PortalError):
    """The request does not fit what Portal has, such as a name in use."""


class PortalNotFoundError(PortalError):
    """The viewer is not connected, or the key cannot see it."""


_TOO_OLD = "This needs Portal 0.8.0 or later. Update Portal, or its app"


@dataclass(frozen=True, slots=True)
class Viewer:
    """A browser paired with Portal, or a device that only shows pictures.

    Portal draws those itself, and calls them image screens.
    """

    id: str
    name: str
    connected: bool
    width: int | None = None
    height: int | None = None
    theme: str | None = None
    image: bool = False


@dataclass(frozen=True, slots=True)
class SavedPage:
    """A page in a viewer's library, which Portal keeps by itself."""

    viewer: str
    id: int
    title: str
    preview: str
    live: bool


@dataclass(frozen=True, slots=True)
class PendingScreen:
    """A browser that waits for approval, and the code it shows."""

    id: str
    name: str
    code: str
    browser: str


@dataclass(frozen=True, slots=True)
class CastDisplay:
    """A Google Cast display, with the ID of its screen if Portal has one for it."""

    id: str
    name: str
    screen: str | None


@dataclass(frozen=True, slots=True)
class Listing:
    """The viewers a key can see.

    `complete` tells whether that includes offline ones. Only the admin key
    sees screens that wait for approval, and tags.
    """

    viewers: dict[str, Viewer]
    complete: bool
    pending: dict[str, PendingScreen]
    tags: dict[str, list[str]]


@dataclass(frozen=True, slots=True)
class Screen:
    """What a viewer is showing."""

    content: str | None
    overlays: list[str]


def _offline(item: dict[str, Any]) -> Viewer:
    """Return a paired viewer, of which only the size of an image screen is known."""
    # How Portal draws it.
    image = item["image"] or {}
    return Viewer(
        item["id"],
        item["name"],
        False,
        image.get("width"),
        image.get("height"),
        image=bool(image),
    )


def _tags(listing: dict[str, Any]) -> dict[str, list[str]]:
    try:
        return {item["id"]: item["tags"] for item in listing["paired"]}
    except KeyError as err:
        raise PortalError(_TOO_OLD) from err


def cookie_name(server: URL) -> str:
    """Return the name of Portal's cookie, which depends on its own address."""
    return "__Host-portal" if server.scheme == "https" else f"portal_local_{server.port}"


def normalize_url(value: str) -> str:
    """Return the server's base URL from any Portal link a user may paste."""
    url = URL(value.strip())
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("Not an HTTP URL")
    path = url.path.rstrip("/")
    for suffix in ("/mcp", "/admin", "/viewer"):
        path = path.removesuffix(suffix)
    return str(url.with_path(path).with_query(None).with_fragment(None)).rstrip("/")


class PortalClient:
    """Talk to one Portal server.

    Every write names a viewer. Portal treats a write without one as a broadcast
    that replaces the screen of every viewer the key can reach.
    """

    def __init__(self, session: aiohttp.ClientSession, url: str, key: str) -> None:
        """Initialize the client.

        Pairing needs a session that keeps no cookies.
        """
        self._session = session
        self._url = url
        self._headers = {"X-API-Key": key}
        self._admin = True

    @property
    def is_admin(self) -> bool:
        """Tell whether the key may approve viewers, once these were listed."""
        return self._admin

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        cookies: SimpleCookie | None = None,
        headers: dict[str, str] | None = None,
        timeout: aiohttp.ClientTimeout | None = None,
    ) -> Any:
        try:
            async with self._session.request(
                method,
                f"{self._url}{path}",
                headers=self._headers,
                params=params,
                json=json,
                timeout=timeout or TIMEOUT,
                allow_redirects=False,
            ) as response:
                if response.status in (200, 201):
                    if cookies is not None:
                        cookies.update(response.cookies)
                    if headers is not None:
                        headers.update(
                            {name.lower(): value for name, value in response.headers.items()}
                        )
                    return await response.json()
                try:
                    detail = (await response.json())["detail"]
                except (aiohttp.ClientError, ValueError, KeyError, TypeError):
                    detail = f"HTTP {response.status}"
                error = {
                    401: PortalAuthError,
                    403: PortalForbiddenError,
                    404: PortalNotFoundError,
                    409: PortalConflictError,
                }.get(response.status, PortalError)
                raise error(f"Portal refused the request: {detail}")
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise PortalError(f"Cannot reach Portal: {err or type(err).__name__}") from err

    async def _async_state(self, **params: str) -> dict[str, Any]:
        """Return Portal's state."""
        state = await self._request("GET", "/portal", params=params)
        if "devices" not in state:
            raise PortalError(_TOO_OLD)
        return state

    async def async_viewers(self) -> Listing:
        """Return the viewers, and the screens that wait for approval.

        Portal also lists devices without a screen, such as buttons, which cannot
        show anything. Those are left out.
        """
        state = await self._async_state()
        paired: dict[str, Viewer] = {}
        pending: dict[str, PendingScreen] = {}
        tags: dict[str, list[str]] = {}
        complete = False
        if self._admin:
            try:
                listing = await self._request("GET", "/admin/devices")
            except PortalForbiddenError:
                # A scoped key only ever sees connected viewers.
                self._admin = False
            else:
                complete = listing["required"]
                tags = _tags(listing)
                paired = {
                    item["id"]: _offline(item)
                    for item in listing["paired"]
                    if item["screen"]
                }
                pending = {
                    item["id"]: PendingScreen(
                        item["id"], item["name"], item["code"], item["browser"]
                    )
                    for item in listing["pending"]
                }
        connected = {
            item["id"]: Viewer(
                item["id"],
                item["name"] or item["id"][:6],
                True,
                item["width"],
                item["height"],
                item["theme"],
                item["image"],
            )
            for item in state["devices"]
            # Not `screen`, which is also false while a browser has it turned off.
            if "width" in item
        }
        return Listing(paired | connected, complete, pending, tags)

    async def async_approve(self, viewer: str, name: str) -> None:
        """Pair a screen that waits for approval."""
        await self._request("POST", "/admin/devices", json={"id": viewer, "name": name})

    async def async_pair(self, name: str) -> tuple[str, str]:
        """Ask for approval as a new viewer. Return its ID and token."""
        cookies = SimpleCookie()
        pairing = await self._request("POST", "/pairings", json={"name": name}, cookies=cookies)
        cookie = cookies.get(cookie_name(URL(self._url)))
        if pairing["status"] != "pending" or cookie is None:
            raise PortalError("Portal does not ask for approval of viewers, which cards need")
        return pairing["id"], cookie.value

    async def async_unpair(self, viewer: str) -> None:
        """Delete a viewer, with the pages Portal saved for it."""
        await self._request("DELETE", f"/admin/devices/{viewer}")

    async def async_tags(self) -> dict[str, list[str]]:
        """Return the tags of each paired viewer. Requires admin key."""
        return _tags(await self._request("GET", "/admin/devices"))

    async def async_set_tags(self, viewer: str, tags: list[str]) -> None:
        """Replace a viewer's tags. Requires admin key."""
        await self._request("PATCH", f"/admin/devices/{viewer}", json={"tags": tags})

    async def async_why_no_image_screens(self) -> str | None:
        """Return why Portal cannot draw screens, if it cannot. Requires admin key."""
        answer = await self._request("GET", "/admin/screens")
        return None if answer["available"] else answer["reason"]

    async def async_create_image_screen(
        self, name: str, width: int, height: int, timezone: str
    ) -> tuple[str, str]:
        """Add a screen for a device without a browser. Requires admin key.

        Return its ID and picture link, at Portal's own address. Portal only keeps
        a hash of the secret in the link, so nothing can ask for it again.
        """
        image = {"width": width, "height": height, "timezone": timezone}
        body = {"name": name, "image": image}
        made = await self._request("POST", "/admin/screens", json=body)
        return made["id"], made["url"]

    async def async_added_casts(self) -> list[CastDisplay]:
        """Return the Google Cast displays that Portal has a screen for. Requires admin key."""
        listing = await self._request("GET", "/admin/devices")
        return [
            CastDisplay(cast["id"], cast["name"], item["id"])
            for item in listing["paired"]
            if (cast := item["cast"])
        ]

    async def async_cast_displays(self) -> list[CastDisplay]:
        """Search the network for Google Cast displays. Requires admin key.

        This takes some seconds. Portal finds none if it lacks what it needs for it.
        """
        found = await self._request("GET", "/admin/screens/cast", timeout=CAST_TIMEOUT)
        return [CastDisplay(item["id"], item["name"], item["device"]) for item in found]

    async def async_add_cast(
        self, display: CastDisplay, timezone: str
    ) -> tuple[str, str | None]:
        """Add a screen for a display from the last search, and show it there.

        Return its ID, and what went wrong with showing it: the screen stays then.
        """
        width, height = CAST_SIZE
        image = {"width": width, "height": height, "timezone": timezone}
        body = {"name": display.name, "cast": display.id, "image": image}
        made = await self._request("POST", "/admin/screens", json=body, timeout=CAST_TIMEOUT)
        return made["id"], made.get("error")

    async def async_show_cast(self, viewer: str) -> None:
        """Show a screen on its Google Cast display again. Requires admin key."""
        await self._request("POST", f"/admin/screens/{viewer}/show", timeout=CAST_TIMEOUT)

    async def async_screen(self, viewer: str) -> Screen:
        """Return what a viewer is showing."""
        state = await self._async_state(device=viewer)
        overlays = {overlay for item in state["devices"] for overlay in item["overlays"]}
        return Screen(state["content"], sorted(overlays))

    async def async_library(self, viewer: str) -> list[SavedPage]:
        """Return the pages Portal saved for a viewer, newest first."""
        return [
            SavedPage(viewer, item["id"], title, item["preview"], item["live"])
            for item in await self._request("GET", "/portal/history", params={"device": viewer})
            if (title := (item["title"] or "").strip())
        ]

    async def async_show_saved(self, viewer: str, page: SavedPage) -> None:
        """Show a saved page, also one from another viewer's library."""
        path = f"/portal/history/{page.id}"
        if page.viewer == viewer:
            await self._request("POST", path, params={"device": viewer})
            return
        saved = await self._request("GET", path, params={"device": page.viewer})
        await self._request("POST", "/portal", json={"device": viewer, **saved})

    async def async_show(
        self, viewer: str, content: str | None, store: str | None = None, ticks: str | None = None
    ) -> None:
        """Replace a viewer's screen, or clear it with None.

        The page can read the store, and write to the one for ticks.
        """
        body: dict[str, Any] = {"device": viewer, "content": content}
        if store:
            body["stores"] = {STATE_KEY: {"id": store, "access": "read"}}
            if ticks:
                body["stores"][TICKS_KEY] = {"id": ticks, "access": "write"}
        await self._request("POST", "/portal", json=body)

    async def async_create_store(self, name: str, data: dict[str, Any]) -> str:
        """Create a store and return its ID."""
        return (await self._request("POST", "/stores", json={"name": name, "data": data}))["id"]

    async def async_find_store(self, name: str) -> str | None:
        """Return the ID of a store that this key can write to."""
        for store in await self._request("GET", "/stores"):
            if store["name"].casefold() == name.casefold() and store["access"] == "write":
                return store["id"]
        return None

    async def async_update_store(
        self, store: str, data: dict[str, Any], rev: str | None = None
    ) -> None:
        """Merge data into a store. Screens that show it change right away.

        With a rev, this fails with a conflict if the store has changed since.
        """
        params = None if rev is None else {"rev": rev}
        await self._request("PATCH", f"/stores/{store}", params=params, json=data)

    async def async_read_store(
        self, store: str, since: str | None = None
    ) -> tuple[dict[str, Any], str]:
        """Return a store's data and rev.

        With since, this waits a while for the rev to become another one.
        """
        params = None if since is None else {"since": since, "timeout": str(STORE_WAIT)}
        headers: dict[str, str] = {}
        data = await self._request("GET", f"/stores/{store}", params=params, headers=headers)
        return data, headers.get("etag", "").strip('"')

    async def async_delete_store(self, store: str) -> None:
        """Delete a store. Needs an admin key."""
        await self._request("DELETE", f"/admin/stores/{store}")

    async def async_set_data(self, viewer: str, data: dict[str, Any]) -> None:
        """Send new data to the page on screen without reloading it."""
        # As text, so that Portal replaces it whole. Merging would keep
        # attributes that an entity no longer has.
        state = {STATE_KEY: json_dumps(data)}
        await self._request("POST", "/portal/state", params={"device": viewer}, json=state)

    async def async_overlay(
        self, viewer: str, content: str, seconds: float, overlay_id: str = "home_assistant"
    ) -> None:
        """Show something on top of the screen for a while."""
        await self._request(
            "POST",
            "/portal",
            json={
                "device": viewer,
                "content": content,
                "overlay": True,
                "overlay_id": overlay_id,
                "duration": seconds,
            },
        )

    async def async_dismiss(self, viewer: str, overlay: str) -> None:
        """Take away something that is on top of the screen."""
        body: dict[str, Any] = {"device": viewer, "content": None, "overlay": True}
        if overlay:  # Portal lists one without a name as "".
            body["overlay_id"] = overlay
        await self._request("POST", "/portal", json=body)

    async def async_play(self, viewer: str, content: str) -> Any:
        """Run an invisible page that plays a sound, and return its answer once it is over."""
        answer = await self._request(
            "POST",
            "/portal",
            json={
                "device": viewer,
                "content": content,
                "overlay": True,
                "overlay_id": "home_assistant_sound",
                "wait": True,
                "timeout": SOUND_SECONDS,
            },
            timeout=aiohttp.ClientTimeout(total=SOUND_SECONDS + 10),
        )
        return answer["result"]

    async def async_responds(self, viewer: str) -> bool:
        """Check that a viewer draws what Portal sends.

        Portal can list a tablet as connected long after it dropped off the
        network. So run an invisible page on it, and wait for its answer.
        """
        try:
            await self._request(
                "POST",
                "/portal",
                json={
                    "device": viewer,
                    "content": "<script>portal.resolve(true)</script>",
                    "overlay": True,
                    "overlay_id": "home_assistant_check",
                    "wait": True,
                    "timeout": RESPONSE_SECONDS,
                },
            )
        except PortalError:
            return False
        return True
