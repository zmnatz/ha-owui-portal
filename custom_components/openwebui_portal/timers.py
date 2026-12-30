"""Voice timers, shown over the screens in the same room.

Home Assistant keeps the timers of a voice satellite in a `timer_list` entity. It
only loads that integration when something needs it, so nothing here imports it: it
is found in `hass.data` once it is there, and without it nothing happens.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import pages
from .api import PortalError
from .const import CONF_TIMERS, LOGGER, TIMER_FINISHED_SECONDS
from .coordinator import PortalCoordinator
from .screens import viewer_place

OVERLAY = "home_assistant_timers"
_DOMAIN = "timer_list"
# Portal takes the overlay away after its time even if Home Assistant cannot.
_SPARE_SECONDS = 60
_PAUSED_SECONDS = 86400
_ORDER = ("finished", "active", "paused")


class ScreenTimers:
    """Keep the timers over the screens up to date."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, coordinator: PortalCoordinator
    ) -> None:
        """Initialize without timers."""
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self.client = coordinator.client
        # Entity ID to the entity followed, and how to stop.
        self._followed: dict[str, tuple[Any, Callable[[], None]]] = {}
        # Viewer ID to what was last put over it.
        self._shown: dict[str, list[dict[str, Any]]] = {}
        # Viewers without anything left on them by a run before this one.
        self._checked: set[str] = set()
        self._stop: list[Callable[[], None]] = []
        self._later: Callable[[], None] | None = None
        self._lock = asyncio.Lock()
        self._changed = False
        self._syncing = False

    @callback
    def async_start(self) -> None:
        """Follow the timer lists, also ones that come later."""
        self._stop = [
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED,
                self._async_changed,
                event_filter=callback(lambda data: data["entity_id"].startswith(f"{_DOMAIN}.")),
            ),
            # Screens connect and move, and lose what was over them when they reload.
            self.coordinator.async_add_listener(self._async_changed),
        ]
        self._async_changed()

    async def async_stop(self) -> None:
        """Take the timers off the screens."""
        while self._stop:
            self._stop.pop()()
        if self._later:
            self._later()
            self._later = None
        for _, stop in self._followed.values():
            stop()
        self._followed.clear()
        async with self._lock:
            await asyncio.gather(*(self._async_dismiss(viewer) for viewer in self._shown))
            self._shown.clear()

    async def _async_dismiss(self, viewer: str) -> None:
        try:
            await self.client.async_dismiss(viewer, OVERLAY)
        except PortalError as err:
            LOGGER.debug("Could not take the timers off %s: %s", viewer, err)

    @callback
    def _async_changed(self, *_: object) -> None:
        if _DOMAIN not in self.hass.data:
            return
        self._changed = True
        if not self._syncing:
            self._syncing = True
            self.hass.async_create_background_task(self._async_sync_all(), "portal timers")

    async def _async_sync_all(self) -> None:
        # Not a Debouncer, which drops a change that comes while a slow Portal answers.
        try:
            while self._changed and self._stop:
                self._changed = False
                await self._async_sync()
        finally:
            self._syncing = False

    @callback
    def _follow(self) -> None:
        component = self.hass.data[_DOMAIN]
        entities = {
            entity_id: entity
            for entity_id in self.hass.states.async_entity_ids(_DOMAIN)
            if (entity := component.get_entity(entity_id)) is not None
        }
        # A reload makes a new entity under the same ID.
        for entity_id, (entity, stop) in list(self._followed.items()):
            if entities.get(entity_id) is not entity:
                stop()
                del self._followed[entity_id]
        for entity_id, entity in entities.items():
            if entity_id not in self._followed:
                stop = entity.async_subscribe_updates(self._async_changed)
                self._followed[entity_id] = (entity, stop)

    @callback
    def _area(self, entity_id: str) -> str | None:
        if not (entry := er.async_get(self.hass).async_get(entity_id)):
            return None
        if entry.area_id:
            return entry.area_id
        device = dr.async_get(self.hass).async_get(entry.device_id) if entry.device_id else None
        return device.area_id if device else None

    @callback
    def _timers(self) -> dict[str, list[dict[str, Any]]]:
        """Return the timers to show, by area."""
        now = dt_util.utcnow()
        kept = timedelta(seconds=TIMER_FINISHED_SECONDS)
        areas: dict[str, list[dict[str, Any]]] = {}
        over: list[timedelta] = []
        for entity_id, (entity, _) in self._followed.items():
            if not (area := self._area(entity_id)):
                continue
            for timer in entity.timers:
                item: dict[str, Any] = {
                    "id": timer.timer_id,
                    "name": timer.name,
                    "status": str(timer.status),
                    # As people know it: "the 5 minute timer", also with time added.
                    "length": timer.created_duration.total_seconds(),
                }
                if timer.status == "active" and timer.finishes_at:
                    item["finishes_at"] = timer.finishes_at.isoformat()
                elif timer.status == "paused" and timer.paused_remaining is not None:
                    item["remaining"] = timer.paused_remaining.total_seconds()
                elif timer.status == "finished" and timer.ended_at and now - timer.ended_at < kept:
                    over.append(timer.ended_at + kept - now)
                else:
                    continue
                areas.setdefault(area, []).append(item)
        for items in areas.values():
            # Finished ones, then the next to finish, then paused ones.
            items.sort(
                key=lambda item: (_ORDER.index(item["status"]), item.get("finishes_at", ""))
            )
        if self._later:
            self._later()
            self._later = None
        if over:
            self._later = async_call_later(
                self.hass, min(over) + timedelta(seconds=0.1), self._async_changed
            )
        return areas

    async def _async_sync(self) -> None:
        async with self._lock:
            if not self._stop:
                return
            self._follow()
            areas = self._timers() if self.entry.options.get(CONF_TIMERS, True) else {}
            for viewer in list((self.coordinator.data or {}).values()):
                if not self._stop:
                    return
                if not viewer.connected:
                    continue
                area = viewer_place(self.coordinator, viewer)[1]
                timers = areas.get(area, []) if area else []
                if not timers and viewer.id not in self._shown and viewer.id in self._checked:
                    continue
                try:
                    await self._async_put(viewer.id, timers)
                    self._checked.add(viewer.id)
                except PortalError as err:
                    # The next update tries again.
                    LOGGER.debug("Could not show the timers on %s: %s", viewer.id, err)

    async def _async_put(self, viewer: str, timers: list[dict[str, Any]]) -> None:
        screen = await self.client.async_screen(viewer)
        present = OVERLAY in screen.overlays
        # A screen with another agent's page is left alone.
        ours = screen.content is None or pages.is_ours(screen.content)
        if not timers or not ours:
            if present:
                await self.client.async_dismiss(viewer, OVERLAY)
            self._shown.pop(viewer, None)
            return
        if present and self._shown.get(viewer) == timers:
            return
        # It can arrive even if this fails, and must still be taken away then.
        self._shown[viewer] = []
        await self.client.async_overlay(
            viewer, pages.timer_overlay(timers), _seconds(timers), OVERLAY
        )
        self._shown[viewer] = timers


def _seconds(timers: list[dict[str, Any]]) -> float:
    """Return how long the overlay is of use without news."""
    now = dt_util.utcnow()
    longest = TIMER_FINISHED_SECONDS
    for timer in timers:
        if timer["status"] == "paused":
            return _PAUSED_SECONDS
        if finishes := timer.get("finishes_at"):
            longest = max(longest, (dt_util.parse_datetime(finishes) - now).total_seconds())
    return round(longest) + _SPARE_SECONDS
