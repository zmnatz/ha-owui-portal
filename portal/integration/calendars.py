"""Calendar events and to-do items, kept in Portal stores that pages read.

An entity's state has one event, and no items. Each dashboard with any gets a store
of its own, so that a screen can read no more than what its dashboard shows.
"""

from __future__ import annotations

import asyncio
import time
from datetime import timedelta
from hashlib import sha256
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .api import PortalClient, PortalConflictError, PortalForbiddenError, PortalNotFoundError
from .const import EVENTS_INTERVAL, EVENTS_LIMIT, EVENTS_SECONDS, LOGGER

_FIELDS = ("start", "end", "summary", "location")


class DashboardStores:
    """Keeps the events and to-do items of dashboards in Portal up to date."""

    def __init__(self, hass: HomeAssistant, client: PortalClient) -> None:
        """Initialize without stores."""
        self.hass = hass
        self.client = client
        # Tells this Home Assistant from others that use the same Portal.
        self.owner = ""
        # Dashboard key to store ID. The manager saves this.
        self.ids: dict[str, str] = {}
        self._sent: dict[str, dict[str, Any]] = {}
        self._read_at: dict[str, float] = {}
        self._warned = False

    def expire(self, key: str) -> None:
        """Read a dashboard's calendars again the next time."""
        self._read_at.pop(key, None)

    async def async_sync(
        self,
        key: str,
        name: str,
        entities: dict[str, str | None],
        lists: list[dict[str, Any]],
    ) -> str | None:
        """Update a dashboard's store. Return its ID, or nothing if it has none.

        Entities map the names on the page to entity IDs, or to nothing where
        the assistant that made the page may not see the entity. Lists are the
        to-do lists as the page gets them, which share the store.
        """
        if not entities and not lists:
            await self.async_drop(key)
            return None
        if not self.client.has_stores:
            return None
        read_at = self._read_at.get(key)
        fresh = (
            read_at is not None
            and time.monotonic() - read_at < EVENTS_INTERVAL.total_seconds()
        )
        sent = self._sent.get(key, {})
        if fresh and sent.get("lists") == lists:
            return self.ids.get(key)
        events = sent["calendars"] if fresh else await self._async_read(key, entities)
        data = {"calendars": events, "lists": lists}
        try:
            if (store := self.ids.get(key)) and self._sent.get(key) != data:
                try:
                    await self.client.async_update_store(store, data)
                except PortalNotFoundError:
                    # Deleted in Portal's Admin, or this is another Portal.
                    del self.ids[key]
            if key not in self.ids:
                self.ids[key] = await async_create_or_take(
                    self.client, store_name(self.owner, key, name), data
                )
        except PortalForbiddenError as err:
            if not self._warned:
                self._warned = True
                LOGGER.warning(
                    "Dashboards get no calendar events, and to-do lists cannot be ticked, because "
                    "the Portal key may not write to stores. Allow it to write to all stores "
                    "in Portal's Admin. %s",
                    err,
                )
            self.ids.pop(key, None)
        self._sent[key] = data
        if not fresh:
            self._read_at[key] = time.monotonic()
        return self.ids.get(key)

    async def async_drop(self, key: str) -> None:
        """Delete a dashboard's store."""
        self._sent.pop(key, None)
        self._read_at.pop(key, None)
        if store := self.ids.pop(key, None):
            try:
                await self.client.async_delete_store(store)
            except HomeAssistantError as err:
                # Only an admin key can. Do not leave the contents behind.
                LOGGER.debug("Could not delete store %s: %s", store, err)
                try:
                    await self.client.async_update_store(store, {"calendars": [], "lists": []})
                except HomeAssistantError as problem:
                    LOGGER.debug("Could not empty store %s: %s", store, problem)

    async def _async_read(self, key: str, entities: dict[str, str | None]) -> list[dict[str, Any]]:
        """Return the events from this month to the end of the month after next.

        The week before and after are there for pages that show whole weeks.
        """
        first = dt_util.start_of_local_day().replace(day=1)
        month = first.month + 3
        last = first.replace(year=first.year + (month > 12), month=(month - 1) % 12 + 1)
        period = {
            "start_date_time": (first - timedelta(days=7)).isoformat(),
            "end_date_time": (last + timedelta(days=7)).isoformat(),
        }
        before = {item["id"]: item["events"] for item in self._sent.get(key, {}).get("calendars", ())}

        async def read(ref: str, entity_id: str | None) -> dict[str, Any]:
            if entity_id is None:
                return {"id": ref, "events": []}
            try:
                async with asyncio.timeout(EVENTS_SECONDS):
                    response = await self.hass.services.async_call(
                        "calendar",
                        "get_events",
                        period,
                        target={"entity_id": entity_id},
                        blocking=True,
                        return_response=True,
                    )
                events = response[entity_id]["events"]
            except (HomeAssistantError, TimeoutError, KeyError) as err:
                # Keep what is on screen while a calendar is unavailable.
                LOGGER.debug("Could not read %s: %r", entity_id, err)
                return {"id": ref, "events": before.get(ref, [])}
            return {
                "id": ref,
                "events": [
                    {name: event[name] for name in _FIELDS if event.get(name)}
                    for event in events[:EVENTS_LIMIT]
                ],
            }

        # A list, because Portal replaces those whole and merges objects.
        return list(await asyncio.gather(*(read(*item) for item in entities.items())))


def store_name(owner: str, key: str, name: str, suffix: str = "") -> str:
    """Return the name of a dashboard's store, of up to the 64 characters Portal takes.

    A store with the name is taken over. So it must differ from that of another
    dashboard whose name is cut, and of another Home Assistant with the same one.
    """
    suffix = f" {sha256(f'{owner} {key}'.encode()).hexdigest()[:8]}{suffix}"
    return f"Home Assistant: {name}"[: 64 - len(suffix)] + suffix


async def async_create_or_take(client: PortalClient, name: str, data: dict[str, Any]) -> str:
    """Create a store, or take the one with this name that this key can write to."""
    try:
        return await client.async_create_store(name, data)
    except PortalConflictError:
        # Left from before Home Assistant lost track of it.
        store = await client.async_find_store(name)
        if store is None:
            raise
        await client.async_update_store(store, data)
        return store


def calendars(entities: dict[str, str]) -> dict[str, str]:
    """Return the calendars among a dashboard's entities."""
    return {ref: entity_id for ref, entity_id in entities.items() if entity_id.startswith("calendar.")}
