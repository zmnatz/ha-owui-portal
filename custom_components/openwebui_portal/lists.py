"""To-do lists, which screens show and can tick items off in.

The items go to a screen in the store that calendar events are in, which pages
can only read. A tick comes back through a second store, which the page can
write to. Anyone who can touch the screen can write anything there, so only a
new status for an item that is on a list of this dashboard is taken from it.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from homeassistant.components.todo.const import DATA_COMPONENT, TodoListEntityFeature
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .api import PortalClient, PortalConflictError, PortalError, PortalNotFoundError
from .calendars import async_create_or_take, store_name
from .const import ITEMS_LIMIT, ITEMS_SECONDS, LOGGER, TICKED_SECONDS, TICKS_LIMIT

_FIELDS = ("uid", "summary", "status", "due")
_STATUSES = ("needs_action", "completed")


def todo_lists(entities: dict[str, str]) -> dict[str, str]:
    """Return the to-do lists among a dashboard's entities."""
    return {ref: entity_id for ref, entity_id in entities.items() if entity_id.startswith("todo.")}


@callback
def can_tick(hass: HomeAssistant, entity_id: str) -> bool:
    """Tell whether the items of a list can be changed."""
    state = hass.states.get(entity_id)
    if state is None or state.state == STATE_UNAVAILABLE:
        return False
    supported = state.attributes.get("supported_features", 0)
    return bool(supported & TodoListEntityFeature.UPDATE_TODO_ITEM)


async def async_read_list(hass: HomeAssistant, entity_id: str) -> list[dict[str, Any]] | None:
    """Return the items of a list, those still to do first, or nothing if it cannot be read."""
    try:
        async with asyncio.timeout(ITEMS_SECONDS):
            response = await hass.services.async_call(
                "todo",
                "get_items",
                target={"entity_id": entity_id},
                blocking=True,
                return_response=True,
            )
        items = response[entity_id]["items"]
    except Exception as err:  # noqa: BLE001
        # Whatever a to-do integration raises, the values must still be sent.
        LOGGER.debug("Could not read %s: %r", entity_id, err)
        return None
    items = sorted(items, key=lambda item: item.get("status") == "completed")
    return [
        {name: str(item[name]) for name in _FIELDS if item.get(name)}
        for item in items
    ]


@callback
def subscribe(
    hass: HomeAssistant, entity_id: str, listener: Callable[[object], None]
) -> Callable[[], None] | None:
    """Hear of changes to the items of a list, if it is there."""
    component = hass.data.get(DATA_COMPONENT)
    if component is None or (entity := component.get_entity(entity_id)) is None:
        return None
    return entity.async_subscribe_updates(listener)


class TickStores:
    """The stores screens tick in, and what listens to them."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: PortalClient,
        may_tick: Callable[[str, str], str | None],
    ) -> None:
        """Initialize without stores.

        `may_tick` takes a dashboard key and the name a page uses for a list,
        and returns the list if a screen may tick in it.
        """
        self.hass = hass
        self.client = client
        self.may_tick = may_tick
        # Tells this Home Assistant from others that use the same Portal.
        self.owner = ""
        # Dashboard key to store ID. The manager saves this.
        self.ids: dict[str, str] = {}
        self._watching: dict[str, asyncio.Task[None]] = {}
        # When an item of a list was last ticked on a screen.
        self._ticked: dict[tuple[str, str], float] = {}
        self._stop_listener = hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._async_home_assistant_stops
        )

    async def async_ensure(self, key: str, name: str) -> str:
        """Return the store of a dashboard, and listen to it."""
        if (task := self._watching.get(key)) and not task.done():
            return self.ids[key]
        if store := self.ids.get(key):
            try:
                await self._async_take(store)  # What is left over is too old to act on.
            except PortalNotFoundError:
                del self.ids[key]
        if key not in self.ids:
            full = store_name(self.owner, key, name, " (ticks)")
            store = await async_create_or_take(self.client, full, {})
            await self._async_take(store)
            self.ids[key] = store
        # Not a task of Home Assistant's: it only ends when it is cancelled.
        self._watching[key] = self.hass.loop.create_task(self._async_watch(key, self.ids[key]))
        return self.ids[key]

    @callback
    def async_keep(self, keys: set[str]) -> None:
        """Stop listening for dashboards other than these."""
        for key in self._watching.keys() - keys:
            self._watching.pop(key).cancel()

    async def async_drop(self, key: str) -> None:
        """Delete the store a dashboard is ticked in."""
        if task := self._watching.pop(key, None):
            task.cancel()
        if store := self.ids.pop(key, None):
            try:
                await self.client.async_delete_store(store)
            except HomeAssistantError as err:
                # Only an admin key can. It is emptied before it is used again.
                LOGGER.debug("Could not delete store %s: %s", store, err)

    @callback
    def async_stop(self) -> None:
        """Stop listening."""
        self.async_keep(set())
        if self._stop_listener:
            self._stop_listener()
            self._stop_listener = None

    @callback
    def _async_home_assistant_stops(self, _event: Event) -> None:
        self._stop_listener = None
        self.async_keep(set())

    @callback
    def async_shorten(self, entity_id: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return as many items as a screen gets.

        Done ones come last. One that was just ticked on a screen stays for a
        while all the same, so that a slip can be undone there.
        """
        now = time.monotonic()
        self._ticked = {
            item: at for item, at in self._ticked.items() if now - at < TICKED_SECONDS
        }
        rest = items[ITEMS_LIMIT:]
        kept = [item for item in rest if (entity_id, item.get("uid")) in self._ticked]
        return items[: ITEMS_LIMIT - len(kept)] + kept

    async def _async_take(self, store: str) -> None:
        """Empty a store."""
        data, rev = await self.client.async_read_store(store)
        if data:
            await self.client.async_update_store(store, dict.fromkeys(data), rev)

    async def _async_watch(self, key: str, store: str) -> None:
        """Wait for ticks and take them, until cancelled or the store is gone."""
        rev = done = None
        while True:
            try:
                data, rev = await self.client.async_read_store(store, rev)
                if not data:
                    continue
                unclear = None
                try:
                    # Fails if the screen wrote again, so that nothing is lost.
                    await self.client.async_update_store(store, dict.fromkeys(data), rev)
                except (PortalConflictError, PortalNotFoundError):
                    raise
                except PortalError as err:
                    # The store can be empty all the same, so this may be the last of the ticks.
                    unclear = err
                if rev != done:
                    done = rev
                    # They are no longer in the store, so finish them even when the
                    # screen shows something else before that.
                    await asyncio.shield(
                        self.hass.async_create_task(self._async_tick(key, data), "Portal ticks")
                    )
                    await asyncio.sleep(0.5)  # A screen cannot keep Home Assistant busy.
                if unclear:
                    rev = None  # Look again now, not once something changes.
                    raise unclear
            except PortalConflictError:
                await asyncio.sleep(0.1)
            except PortalNotFoundError:
                # Deleted in Portal's Admin. The next update makes another.
                self.ids.pop(key, None)
                self._watching.pop(key, None)
                return
            except PortalError as err:
                LOGGER.debug("Could not listen for ticks: %s", err)
                await asyncio.sleep(2)
            except Exception:  # noqa: BLE001
                LOGGER.exception("Could not take ticks from a screen")
                await asyncio.sleep(2)

    async def _async_tick(self, key: str, data: dict[str, Any]) -> None:
        """Do what a screen asked for, as far as it may."""
        left = TICKS_LIMIT
        for ref, changes in data.items():
            if not isinstance(changes, dict) or not (entity_id := self.may_tick(key, ref)):
                continue
            items = await async_read_list(self.hass, entity_id)
            known = {item.get("uid") for item in items or ()}
            for uid, status in changes.items():
                # Not compared to the status the item has, which can be out of date.
                if status not in _STATUSES or uid not in known:
                    continue
                if not left:
                    return
                left -= 1
                self._ticked[entity_id, uid] = time.monotonic()
                try:
                    await self.hass.services.async_call(
                        "todo",
                        "update_item",
                        {"item": uid, "status": status},
                        target={"entity_id": entity_id},
                        blocking=True,
                    )
                except Exception as err:  # noqa: BLE001
                    LOGGER.warning("Could not tick an item on %s: %s", entity_id, err)
