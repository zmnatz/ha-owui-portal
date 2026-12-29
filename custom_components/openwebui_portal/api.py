"""Client for the Portal REST API."""

from __future__ import annotations

import json as jsonlib
from dataclasses import dataclass
from typing import Any

import aiohttp
from homeassistant.exceptions import HomeAssistantError
from yarl import URL

from .const import RESPONSE_SECONDS

TIMEOUT = aiohttp.ClientTimeout(total=15)
STATE_KEY = "home_assistant"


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


@dataclass(frozen=True, slots=True)
class Viewer:
    """A browser paired with Portal."""

    id: str
    name: str
    connected: bool
    width: int | None = None
    height: int | None = None
    theme: str | None = None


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
class Listing:
    """The viewers a key can see.

    `complete` tells whether that includes offline ones. Only the admin key
    sees screens that wait for approval.
    """

    viewers: dict[str, Viewer]
    complete: bool
    pending: dict[str, PendingScreen]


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
        """Initialize the client."""
        self._session = session
        self._url = url
        self._headers = {"X-API-Key": key}
        self._admin = True
        # Portal 0.5.0 replaced a page's data with state, which it merges.
        self._has_state = False

    @property
    def has_stores(self) -> bool:
        """Tell whether Portal has stores, which came with state."""
        return self._has_state

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        try:
            async with self._session.request(
                method,
                f"{self._url}{path}",
                headers=self._headers,
                params=params,
                json=json,
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                if response.status in (200, 201):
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
        """Return Portal's state, and note which version's API it has."""
        state = await self._request("GET", "/portal", params=params)
        self._has_state = "data" not in state
        return state

    async def async_viewers(self) -> Listing:
        """Return the viewers, and the screens that wait for approval."""
        state = await self._async_state()
        paired: dict[str, Viewer] = {}
        pending: dict[str, PendingScreen] = {}
        complete = False
        if self._admin:
            try:
                listing = await self._request("GET", "/admin/viewers")
            except PortalForbiddenError:
                # A scoped key only ever sees connected viewers.
                self._admin = False
            else:
                complete = listing["required"]
                paired = {
                    item["id"]: Viewer(item["id"], item["name"], False)
                    for item in listing["paired"]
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
            )
            for item in state["viewers"]
        }
        return Listing(paired | connected, complete, pending)

    async def async_approve(self, viewer: str, name: str) -> None:
        """Pair a screen that waits for approval."""
        await self._request("POST", "/admin/viewers", json={"id": viewer, "name": name})

    async def async_screen(self, viewer: str) -> str | None:
        """Return the HTML a viewer is showing."""
        return (await self._async_state(viewer=viewer))["content"]

    async def async_library(self, viewer: str) -> list[SavedPage]:
        """Return the pages Portal saved for a viewer, newest first."""
        return [
            SavedPage(viewer, item["id"], title, item["preview"], item["live"])
            for item in await self._request("GET", "/portal/history", params={"viewer": viewer})
            if (title := (item["title"] or "").strip())
        ]

    async def async_show_saved(self, viewer: str, page: SavedPage) -> None:
        """Show a saved page, also one from another viewer's library."""
        path = f"/portal/history/{page.id}"
        if page.viewer == viewer:
            await self._request("POST", path, params={"viewer": viewer})
            return
        saved = await self._request("GET", path, params={"viewer": page.viewer})
        await self._request("POST", "/portal", json={"viewer": viewer, **saved})

    async def async_show(self, viewer: str, content: str | None, store: str | None = None) -> None:
        """Replace a viewer's screen, or clear it with None.

        The page can read the store.
        """
        body: dict[str, Any] = {"viewer": viewer, "content": content}
        if store:
            body["stores"] = {STATE_KEY: {"id": store, "access": "read"}}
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

    async def async_update_store(self, store: str, data: dict[str, Any]) -> None:
        """Merge data into a store. Screens that show it change right away."""
        await self._request("PATCH", f"/stores/{store}", json=data)

    async def async_delete_store(self, store: str) -> None:
        """Delete a store. Needs an admin key."""
        await self._request("DELETE", f"/admin/stores/{store}")

    async def async_set_data(self, viewer: str, data: dict[str, Any]) -> None:
        """Send new data to the page on screen without reloading it."""
        path = "/portal/data"
        if self._has_state:
            # As text, so that Portal replaces it whole. Merging would keep
            # attributes that an entity no longer has.
            path, data = "/portal/state", {STATE_KEY: jsonlib.dumps(data)}
        await self._request("POST", path, params={"viewer": viewer}, json=data)

    async def async_overlay(self, viewer: str, content: str, seconds: float) -> None:
        """Show something on top of the screen for a while."""
        await self._request(
            "POST",
            "/portal",
            json={
                "viewer": viewer,
                "content": content,
                "overlay": True,
                "overlay_id": "home_assistant",
                "duration": seconds,
            },
        )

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
                    "viewer": viewer,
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
