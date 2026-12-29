"""The viewers behind cards.

Portal only shows pages to viewers, so each dashboard on a card has one here.
All cards with that dashboard share it. They are not screens, so the coordinator
keeps them away from everything that is about screens.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, replace
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .api import PortalClient, PortalConflictError, PortalError, PortalNotFoundError
from .const import CARD_UNUSED, DOMAIN, LOGGER
from .coordinator import PortalCoordinator

_USED_SAVE_SECONDS = 86400


@dataclass(frozen=True, slots=True)
class CardViewer:
    """A viewer that cards share. The token must never reach a browser."""

    id: str
    token: str
    used: float


def _store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    return Store(hass, 1, f"{DOMAIN}.cards", private=True)


class CardViewers:
    """Makes and removes the viewers of dashboards that cards show."""

    def __init__(self, hass: HomeAssistant, coordinator: PortalCoordinator) -> None:
        """Initialize without viewers."""
        self.client = coordinator.client
        self.coordinator = coordinator
        # By dashboard key.
        self.viewers: dict[str, CardViewer] = {}
        # Viewer IDs that Portal may still have. They stay hidden until it does not.
        self._leftovers: list[str] = []
        self._store = _store(hass)

    async def async_load(self) -> None:
        """Load the viewers. Do this before the coordinator lists any."""
        if data := await self._store.async_load():
            self.viewers = {key: CardViewer(**item) for key, item in data["viewers"].items()}
            self._leftovers = data["leftovers"]
        for viewer_id in _ids(self._data()):
            self.coordinator.hide(viewer_id)

    def _data(self) -> dict[str, Any]:
        return {
            "viewers": {key: asdict(viewer) for key, viewer in self.viewers.items()},
            "leftovers": self._leftovers,
        }

    async def _async_save(self) -> None:
        await self._store.async_save(self._data())

    @callback
    def owns(self, viewer_id: str) -> bool:
        """Tell whether a viewer is behind a card."""
        return any(viewer.id == viewer_id for viewer in self.viewers.values())

    @callback
    def touch(self, key: str) -> None:
        """Note that a card is open."""
        viewer, now = self.viewers.get(key), time.time()
        if viewer and now - viewer.used > _USED_SAVE_SECONDS:
            self.viewers[key] = replace(viewer, used=now)
            self._store.async_delay_save(self._data, 1)

    @callback
    def unused(self) -> list[str]:
        """Return the dashboards that no card has shown for a long time."""
        before = time.time() - CARD_UNUSED.total_seconds()
        return [key for key, viewer in self.viewers.items() if viewer.used < before]

    async def async_make(self, key: str, name: str) -> str:
        """Pair a viewer for a dashboard, in place of any it had, and return its ID.

        Only call this for a dashboard that an administrator put on a card.
        """
        name = f"Card: {name}"[:64].strip()
        with self.coordinator.no_offers():
            viewer_id, token = await self.client.async_pair(name)
            self.coordinator.hide(viewer_id)
        # Saved before Portal approves it, and until Portal deleted it. So it
        # never turns up as a screen, whatever goes wrong in between.
        self._leftovers.append(viewer_id)
        await self._async_save()
        try:
            await self.client.async_approve(viewer_id, name)
        except PortalConflictError:
            await self.client.async_approve(viewer_id, f"{name[:57]} {viewer_id[:6]}")
        self._leftovers.remove(viewer_id)
        if previous := self.viewers.get(key):
            self._leftovers.append(previous.id)
        self.viewers[key] = CardViewer(viewer_id, token, time.time())
        await self._async_save()
        return viewer_id

    async def async_drop(self, key: str) -> None:
        """Delete a dashboard's viewer from Portal, now or once that is possible."""
        if viewer := self.viewers.pop(key, None):
            self._leftovers.append(viewer.id)
            await self._async_save()
            await self.async_tidy()

    async def async_tidy(self) -> None:
        """Delete the viewers that are left over in Portal."""
        if self._leftovers:
            self._leftovers = await _async_unpair(self.client, self._leftovers)
            await self._async_save()


def _ids(data: dict[str, Any]) -> list[str]:
    return [item["id"] for item in data["viewers"].values()] + data["leftovers"]


async def _async_unpair(client: PortalClient, viewer_ids: list[str]) -> list[str]:
    """Delete viewers from Portal. Return those that are still there."""
    remaining = []
    for viewer_id in viewer_ids:
        try:
            await client.async_unpair(viewer_id)
        except PortalNotFoundError:
            pass
        except PortalError as err:
            LOGGER.debug("Could not delete viewer %s: %s", viewer_id, err)
            remaining.append(viewer_id)
    return remaining


async def async_remove_all(hass: HomeAssistant, client: PortalClient) -> None:
    """Delete every viewer behind a card, because the integration is removed."""
    store = _store(hass)
    if data := await store.async_load():
        if remaining := await _async_unpair(client, _ids(data)):
            LOGGER.warning(
                "Delete these viewers in Portal's Admin, which did not work from here: %s",
                ", ".join(remaining),
            )
        await store.async_remove()
