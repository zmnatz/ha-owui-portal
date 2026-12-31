"""Dashboards, and the live values sent to the viewers that show them."""

from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from functools import partial
from hashlib import sha256
from typing import Any, NotRequired, TypedDict

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import instance_id
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.json import json_dumps
from homeassistant.helpers.storage import Store
from homeassistant.helpers.template.states import TemplateState
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify
from homeassistant.util.json import json_loads

from . import cameras, pages
from .api import PortalError, PortalForbiddenError, PortalNotFoundError, SavedPage
from .calendars import DashboardStores, calendars
from .cards import CardViewers
from .const import (
    DOMAIN,
    HEARTBEAT,
    ITEMS_IN_VALUES,
    LOGGER,
    PUSH_COOLDOWN,
    STATE_LIMIT,
)
from .coordinator import PortalCoordinator
from .forecasts import Forecasts, weather
from .lists import TickStores, async_read_list, can_tick, subscribe, todo_lists

# Attributes that hold credentials, or links that contain them.
_SECRET = ("token", "password", "secret", "entity_picture", "stream_source")
# No name of a dashboard gives a key that starts like this.
_DRAFT = "_draft_"


class DashboardExistsError(HomeAssistantError):
    """Another dashboard has this name."""


@dataclass(slots=True)
class Dashboard:
    """A page and the entities it shows.

    Entities map the name the page uses to an entity ID. When an assistant made
    the dashboard, `assistant` keeps it to the entities exposed to it.
    """

    name: str
    entities: dict[str, str] = field(default_factory=dict)
    html: str | None = None
    note: str | None = None
    clock: bool = True
    assistant: str | None = None

    def render(self) -> str:
        """Return the page to send to Portal."""
        if self.html is not None:
            return pages.custom_page(self.html)
        return pages.tile_page(self.name, list(self.entities), self.note, self.clock)


class Active(TypedDict):
    """What this integration last put on a viewer."""

    dashboard: str
    digest: str
    store: NotRequired[str | None]
    ticks: NotRequired[str | None]
    # Portal refused to attach the stores to this viewer.
    detached: NotRequired[bool]


def _digest(content: str) -> str:
    return sha256(content.encode()).hexdigest()


def _size(values: dict[str, Any]) -> int:
    """Return how much values count for in Portal, which gets them as text in JSON."""
    return len(json.dumps(json_dumps(values)))


def _plain(value: Any) -> Any:
    """Return an attribute as JSON has it. Integrations also use sets, dates and more."""
    try:
        return json_loads(json_dumps(value))
    except (TypeError, ValueError):
        return str(value)


def describe_state(hass: HomeAssistant, state: State) -> dict[str, Any]:
    """Return what a page gets to know about an entity."""
    result: dict[str, Any] = {
        "state": state.state,
        "name": state.name,
        "domain": state.domain,
        "unit": state.attributes.get("unit_of_measurement"),
        "last_changed": state.last_changed.isoformat(),
        "attributes": {
            key: _plain(value)
            for key, value in state.as_dict()["attributes"].items()
            if not any(secret in key for secret in _SECRET)
        },
    }
    if result["unit"]:
        # Applies the display precision and unit the user chose.
        result["text"] = TemplateState(hass, state, collect=False).state_with_unit
    return result


class DashboardManager:
    """Store dashboards, show them, and push new values."""

    def __init__(
        self, hass: HomeAssistant, coordinator: PortalCoordinator, cards: CardViewers
    ) -> None:
        """Initialize the manager."""
        self.hass = hass
        self.coordinator = coordinator
        self.client = coordinator.client
        self.dashboards: dict[str, Dashboard] = {}
        # What the card's editor is making, by key. Never saved. Empty until something is made.
        self.drafts: dict[str, Dashboard | None] = {}
        self.active: dict[str, Active] = {}
        self._store: Store[dict[str, Any]] = Store(hass, 1, DOMAIN)
        self._lock = asyncio.Lock()
        self._dirty: set[str] = set()
        self._stopped = False
        self.cards = cards
        self.stores = DashboardStores(hass, self.client)
        self.ticks = TickStores(hass, self.client, self._may_tick)
        self.forecasts = Forecasts(hass)
        self.pictures = cameras.Pictures(hass)
        self._stop_states: Callable[[], None] | None = None
        self._stop_lists: list[Callable[[], None]] = []
        self._stop_heartbeat: Callable[[], None] | None = None
        self._debouncer = Debouncer(
            hass,
            LOGGER,
            cooldown=PUSH_COOLDOWN,
            immediate=False,
            function=self._async_push_dirty,
            background=True,
        )

    async def async_start(self) -> None:
        """Load saved dashboards and start sending values."""
        await self.hass.async_add_executor_job(pages.load)
        if data := await self._store.async_load():
            self.dashboards = {key: Dashboard(**item) for key, item in data["dashboards"].items()}
            self.active = {
                viewer: item
                for viewer, item in data["active"].items()
                if item["dashboard"] in self.dashboards
            }
            self.stores.ids = data.get("stores", {})
            self.ticks.ids = data.get("ticks", {})
        self.stores.owner = self.ticks.owner = await instance_id.async_get(self.hass)
        self._sync_devices()
        await self._async_drop_old_drafts()
        for key, viewer in self.cards.viewers.items():
            if key in self.dashboards:
                self._show_later(viewer.id, key)
        await self._async_recover()
        self._track()
        self._stop_heartbeat = async_track_time_interval(
            self.hass, self._async_heartbeat, HEARTBEAT, cancel_on_shutdown=True
        )
        self._mark(self.active)

    @callback
    def async_stop(self) -> None:
        """Stop sending values."""
        self._debouncer.async_shutdown()
        self.ticks.async_stop()
        self._unsubscribe_lists()
        for stop in (self._stop_states, self._stop_heartbeat):
            if stop:
                stop()
        self._stop_states = self._stop_heartbeat = None

    async def async_finish(self) -> None:
        """Wait until what is being made is saved, and make nothing more."""
        async with self._lock:
            self._stopped = True

    @callback
    def showing(self, viewer: str) -> Dashboard | None:
        """Return the dashboard on a viewer."""
        active = self.active.get(viewer)
        return self.get(active["dashboard"]) if active else None

    @callback
    def get(self, key: str) -> Dashboard | None:
        """Return a saved dashboard, or a draft once something is made."""
        return self.dashboards.get(key) or self.drafts.get(key)

    @callback
    def key(self, name: str) -> str:
        """Return the key of a dashboard, or of a draft, which has no other name."""
        return name if name in self.drafts else slugify(name)

    @callback
    def find(self, name: str) -> Dashboard | None:
        """Find a saved dashboard by name."""
        return self.dashboards.get(slugify(name))

    async def async_save(self, dashboard: Dashboard, viewers: Iterable[str] = ()) -> bool:
        """Save a dashboard and show it on viewers, and on those already showing it.

        Returns True when it replaced one with the same name.
        """
        key = slugify(dashboard.name)
        async with self._lock:
            replaced = key in self.dashboards
            self.dashboards[key] = dashboard
            await self._async_update(key, dashboard, viewers)
        return replaced

    async def _async_update(
        self, key: str, dashboard: Dashboard, viewers: Iterable[str] = ()
    ) -> None:
        """Show a dashboard that changed on viewers, and on those already showing it."""
        self.stores.expire(key)
        try:
            for viewer in viewers:
                await self._async_publish(viewer, key)
            for viewer, active in list(self.active.items()):
                if viewer in viewers or active["dashboard"] != key:
                    continue
                try:
                    if self.cards.owns(viewer) or await self._async_is_ours(viewer):
                        await self._async_publish(viewer, key)
                except PortalError as err:
                    LOGGER.warning("Could not update a viewer: %s", err)
        finally:
            if not calendars(dashboard.entities) and not todo_lists(dashboard.entities):
                await self.stores.async_drop(key)
            if not todo_lists(dashboard.entities):
                await self.ticks.async_drop(key)
            await self._async_changed()

    @callback
    def async_open_draft(self, name: str | None = None) -> str:
        """Return the key of a new draft, which can start as a copy of a saved dashboard.

        Always drop it afterwards.
        """
        start = None
        if name is not None and (start := self.find(name)) is None:
            raise PortalNotFoundError(f'There is no Portal named "{name}". It may be deleted.')
        key = f"{_DRAFT}{secrets.token_hex(8)}"
        self.drafts[key] = start and replace(start)
        return key

    async def async_save_draft(self, key: str, dashboard: Dashboard) -> None:
        """Change a draft. Only a card that previews it shows it."""
        async with self._lock:
            self._check_draft(key)
            self.drafts[key] = dashboard
            await self._async_update(key, dashboard)

    async def async_keep_draft(self, key: str, name: str, replace_existing: bool) -> None:
        """Make a draft a saved dashboard."""
        async with self._lock:
            self._check_draft(key)
            if (draft := self.drafts[key]) is None:
                raise PortalNotFoundError("There is no dashboard to save yet")
            saved = slugify(name)
            if (existing := self.dashboards.get(saved)) and not replace_existing:
                raise DashboardExistsError(
                    f'There is already a dashboard named "{existing.name}". Replacing it '
                    "changes it on every card and screen that shows it."
                )
            await self._async_drop_draft(key)
            self.dashboards[saved] = dashboard = replace(draft, name=name)
            await self._async_update(saved, dashboard)

    async def async_drop_draft(self, key: str) -> None:
        """Forget a draft, with everything that was made for its preview."""
        async with self._lock:
            # After a stop, the next start does this.
            if key in self.drafts and not self._stopped:
                await self._async_drop_draft(key)
                await self._async_changed()

    @callback
    def _check_draft(self, key: str) -> None:
        if self._stopped or key not in self.drafts:
            raise PortalNotFoundError("This draft is gone")

    async def _async_drop_draft(self, key: str) -> None:
        self.drafts.pop(key, None)
        await self._async_drop_card(key)
        await self.stores.async_drop(key)
        await self.ticks.async_drop(key)

    async def _async_drop_old_drafts(self) -> None:
        for key in {*self.cards.viewers, *self.stores.ids}:
            if key.startswith(_DRAFT):
                await self._async_drop_draft(key)

    async def async_delete(self, name: str) -> bool:
        """Delete a dashboard, clearing the viewers that show it."""
        key = slugify(name)
        async with self._lock:
            if key not in self.dashboards:
                return False
            await self._async_drop_card(key)
            for viewer, active in list(self.active.items()):
                if active["dashboard"] != key:
                    continue
                if await self._async_is_ours(viewer):
                    await self.client.async_show(viewer, None)
                self.active.pop(viewer, None)
            del self.dashboards[key]
            await self.stores.async_drop(key)
            await self.ticks.async_drop(key)
            await self._async_changed()
        return True

    async def async_show(self, viewer: str, name: str) -> None:
        """Show a saved dashboard on a viewer."""
        async with self._lock:
            await self._async_publish(viewer, slugify(name))
            await self._async_changed()

    @callback
    def is_on_card(self, name: str) -> bool:
        """Tell whether cards show a dashboard."""
        return slugify(name) in self.cards.viewers

    async def async_start_card(self, name: str) -> None:
        """Make the viewer for cards with a dashboard, unless there is one.

        This approves a viewer, so only do it for an administrator.
        """
        async with self._lock:
            key = self.key(name)
            if self._stopped:
                raise PortalError("Portal is not connected")
            if self.get(key) is None:
                raise PortalNotFoundError(f"No dashboard named {name}")
            if key not in self.cards.viewers:
                await self._async_make_card(key)

    async def _async_drop_card(self, key: str) -> None:
        if card := self.cards.viewers.get(key):
            self.active.pop(card.id, None)
            await self.cards.async_drop(key)

    @callback
    def _show_later(self, viewer: str, key: str) -> None:
        """Have a dashboard put on a viewer along with the next values."""
        self.active.setdefault(viewer, {"dashboard": key, "digest": ""})

    async def _async_make_card(self, key: str) -> None:
        name = self._require(key).name
        viewer = await self.cards.async_make(key, f"{name} (draft)" if key in self.drafts else name)
        self._show_later(viewer, key)
        try:
            await self._async_publish(viewer, key)
        finally:
            await self._async_changed()

    async def async_clear(self, viewer: str) -> None:
        """Clear a viewer."""
        async with self._lock:
            await self.client.async_show(viewer, None)
            if self.active.pop(viewer, None):
                await self._async_changed()
        await self.coordinator.async_refresh()

    @callback
    def choices(self, viewer: str) -> dict[str, Dashboard | SavedPage]:
        """Return what a viewer can show, by name: dashboards, then Portal's saved pages.

        Portal saves everything it shows. Of pages with the same title this
        keeps the viewer's own, then the newest. It skips the ones made here,
        which are copies of a dashboard that would not get values.
        """
        result: dict[str, Dashboard | SavedPage] = {}
        taken: set[str] = set()
        dashboards = sorted(self.dashboards.values(), key=lambda item: item.name.casefold())
        library = self.coordinator.library
        others = [page for key, items in library.items() if key != viewer for page in items]
        others.sort(key=lambda page: page.id, reverse=True)
        saved: dict[str, SavedPage] = {}
        for dashboard in dashboards:
            taken.add(dashboard.name.casefold())
            result[dashboard.name] = dashboard
        for page in [*library.get(viewer, []), *others]:
            if page.title.casefold() not in taken and not pages.is_ours(page.preview):
                taken.add(page.title.casefold())
                saved[page.title] = page
        return result | dict(sorted(saved.items(), key=lambda item: item[0].casefold()))

    @callback
    def chosen(self, viewer: str) -> str | None:
        """Return the name of what a viewer shows, if it is one of its choices."""
        if dashboard := self.showing(viewer):
            return dashboard.name
        live = next((p for p in self.coordinator.library.get(viewer, []) if p.live), None)
        if live is None or pages.is_ours(live.preview):
            return None
        names = (name for name in self.choices(viewer) if name.casefold() == live.title.casefold())
        return next(names, None)

    async def async_choose(self, viewer: str, name: str) -> None:
        """Show one of a viewer's choices."""
        choice = self.choices(viewer).get(name)
        if isinstance(choice, Dashboard):
            await self.async_show(viewer, choice.name)
        elif choice:
            async with self._lock:
                await self.client.async_show_saved(viewer, choice)
                if self.active.pop(viewer, None):
                    await self._async_changed()
        else:
            raise PortalNotFoundError(f"{name} is no longer saved")
        await self.coordinator.async_refresh()

    @callback
    def _require(self, key: str) -> Dashboard:
        if (dashboard := self.get(key)) is None:
            raise PortalNotFoundError("This dashboard is no longer saved")
        return dashboard

    async def _async_publish(self, viewer: str, key: str) -> None:
        dashboard = self._require(key)
        content = dashboard.render()
        store, ticks = await self._async_stores(viewer, key)
        detached = False
        try:
            await self.client.async_show(viewer, content, store, ticks)
        except PortalForbiddenError:
            if store is None:
                raise
            # A Portal without approval of screens does not let them use stores.
            await self.client.async_show(viewer, content)
            detached = True
        self.active[viewer] = {
            "dashboard": key,
            "digest": _digest(content),
            "store": store,
            "ticks": ticks,
            "detached": detached,
        }
        await self.client.async_set_data(viewer, await self._async_values(viewer, key))

    async def _async_stores(self, viewer: str, key: str) -> tuple[str | None, str | None]:
        """Update a dashboard's stores. Return those a viewer reads and ticks in."""
        dashboard = self._require(key)
        # A store with a dashboard's name would be taken over, and deleted with the draft.
        name = key if key in self.drafts else dashboard.name
        entities = {
            ref: entity_id if self._may_show(dashboard, entity_id) else None
            for ref, entity_id in calendars(dashboard.entities).items()
        }
        lists = await self._async_lists(dashboard)
        try:
            store = await self.stores.async_sync(key, name, entities, lists)
        except PortalError as err:
            # The rest of the dashboard works without. The next heartbeat tries again.
            LOGGER.debug("Could not send the events and lists of %s: %s", dashboard.name, err)
            store = self.stores.ids.get(key)
        # Cards cannot be tapped, so whoever opens one gets nothing to write to.
        if store is None or self.cards.owns(viewer):
            return store, None
        # Keep a store that is there while a list is unavailable. Without it, the
        # page would have to be sent again, now and once the list is back.
        if not any(item["tick"] for item in lists) and key not in self.ticks.ids:
            return store, None
        try:
            return store, await self.ticks.async_ensure(key, name)
        except PortalError as err:
            LOGGER.debug("Screens cannot tick on %s: %s", dashboard.name, err)
            return store, None

    async def _async_lists(self, dashboard: Dashboard) -> list[dict[str, Any]]:
        """Return the to-do lists of a dashboard as its page gets them."""
        result = []
        for ref, entity_id in todo_lists(dashboard.entities).items():
            items = None
            if self._may_show(dashboard, entity_id):
                items = await async_read_list(self.hass, entity_id)
            result.append(
                {
                    "id": ref,
                    "tick": items is not None and can_tick(self.hass, entity_id),
                    "items": self.ticks.async_shorten(entity_id, items or []),
                }
            )
        return result

    @callback
    def _may_tick(self, key: str, ref: str) -> str | None:
        """Return the list a screen may tick in, under the name its page uses."""
        dashboard = self.dashboards.get(key)
        if dashboard is None:
            return None
        entity_id = todo_lists(dashboard.entities).get(ref)
        if entity_id is None or not self._may_show(dashboard, entity_id):
            return None
        return entity_id if can_tick(self.hass, entity_id) else None

    async def _async_recover(self) -> None:
        """Take dashboards that are on a screen but no longer known to be back.

        Versions before 0.2.2 let go of them once Portal was updated to 0.5.0.
        """
        known = {
            pages.without_helper(dashboard.render()): key
            for key, dashboard in self.dashboards.items()
        }
        for viewer in self.coordinator.data.keys() - self.active.keys() if known else ():
            try:
                content = (await self.client.async_screen(viewer)).content
            except PortalError as err:
                LOGGER.debug("Could not read what %s shows: %s", viewer, err)
                continue
            if content and (key := known.get(pages.without_helper(content))):
                self.active[viewer] = {"dashboard": key, "digest": _digest(content)}

    async def _async_is_ours(self, viewer: str) -> bool:
        """Check that a viewer still shows our page.

        Other agents use the same screens. Portal data has no owner, so sending
        values to their page would replace theirs.
        """
        content = (await self.client.async_screen(viewer)).content
        if content is not None and _digest(content) == self.active[viewer]["digest"]:
            return True
        del self.active[viewer]
        return False

    async def _async_keep_card(self, viewer: str) -> None:
        """Put a card's dashboard back if another agent showed something else."""
        active = self.active[viewer]
        screen = await self.client.async_screen(viewer)
        for overlay in screen.overlays:
            with contextlib.suppress(PortalNotFoundError):  # The browser with it was closed.
                await self.client.async_dismiss(viewer, overlay)
        if screen.content is None or _digest(screen.content) != active["digest"]:
            await self._async_publish(viewer, active["dashboard"])

    @callback
    def _sync_devices(self) -> None:
        self.coordinator.async_sync_dashboards(
            {key: dashboard.name for key, dashboard in self.dashboards.items()}
        )

    async def _async_changed(self) -> None:
        self._track()
        # Only listen for ticks while a screen can make them.
        self.ticks.async_keep(
            {item["dashboard"] for item in self.active.values() if item.get("ticks")}
        )
        self._sync_devices()
        self.coordinator.async_update_listeners()
        await self._store.async_save(
            {
                "dashboards": {key: asdict(item) for key, item in self.dashboards.items()},
                "active": self.active,
                "stores": self.stores.ids,
                "ticks": self.ticks.ids,
            }
        )

    @callback
    def _may_show(self, dashboard: Dashboard, entity_id: str) -> bool:
        return dashboard.assistant is None or async_should_expose(
            self.hass, dashboard.assistant, entity_id
        )

    async def _async_values(self, viewer: str, key: str) -> dict[str, Any]:
        dashboard = self._require(key)
        await self.forecasts.async_refresh(
            entity_id
            for entity_id in weather(dashboard.entities.values())
            if self._may_show(dashboard, entity_id)
        )
        states: dict[str, Any] = {}
        for name, entity_id in dashboard.entities.items():
            state = self.hass.states.get(entity_id)
            if state and self._may_show(dashboard, entity_id):
                states[name] = describe_state(self.hass, state)
                if forecast := self.forecasts.get(entity_id):
                    states[name]["forecast"] = forecast
                if source := cameras.source(self.hass, entity_id):
                    states[name]["camera"] = source
            else:
                states[name] = None
        # Without a store, lists go with the values and nothing can be ticked.
        if key not in self.stores.ids or self.active[viewer].get("detached"):
            for item in await self._async_lists(dashboard):
                if states[item["id"]]:
                    states[item["id"]]["items"] = item["items"][:ITEMS_IN_VALUES]
        values = {"updated": dt_util.utcnow().isoformat(), "states": states}
        forecasts = [item["forecast"] for item in states.values() if item and "forecast" in item]
        for kind in ("hourly", "daily") if forecasts else ():
            if _size(values) > STATE_LIMIT:
                for forecast in forecasts:
                    forecast.pop(kind, None)
        screen = self.coordinator.data.get(viewer)
        if screen and screen.image:
            sources = [
                (dashboard.entities[name], item["camera"])
                for name, item in states.items()
                if item and "camera" in item
            ]
            room = STATE_LIMIT - _size(values)
            await self.pictures.async_replace(sources, screen, room)
        return values

    @callback
    def _track(self) -> None:
        if self._stop_states:
            self._stop_states()
            self._stop_states = None
        self._unsubscribe_lists()
        entities = {
            entity_id
            for viewer in self.active
            if (dashboard := self.showing(viewer))
            for entity_id in dashboard.entities.values()
        }
        if entities:
            self._stop_states = async_track_state_change_event(
                self.hass, entities, self._state_changed
            )
        # A list can change without its state, such as when an item is renamed.
        for entity_id in entities:
            if entity_id.startswith("todo."):
                changed = partial(self._list_changed, entity_id)
                if stop := subscribe(self.hass, entity_id, changed):
                    self._stop_lists.append(stop)

    @callback
    def _unsubscribe_lists(self) -> None:
        while self._stop_lists:
            self._stop_lists.pop()()

    @callback
    def _list_changed(self, entity_id: str, _items: object = None) -> None:
        self._mark(self._showing_entity(entity_id))

    @callback
    def _showing_entity(self, entity_id: str) -> list[str]:
        return [
            viewer
            for viewer in self.active
            if (dashboard := self.showing(viewer)) and entity_id in dashboard.entities.values()
        ]

    @callback
    def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        viewers = self._showing_entity(entity_id)
        if entity_id.startswith("calendar."):
            for viewer in viewers:
                self.stores.expire(self.active[viewer]["dashboard"])
        self._mark(viewers)

    @callback
    def _mark(self, viewers: Iterable[str]) -> None:
        self._dirty.update(viewers)
        if self._dirty:
            self._debouncer.async_schedule_call()

    async def _async_heartbeat(self, _now: datetime) -> None:
        self._track()  # A list may only now be there to follow.
        self._mark(self.active)
        async with self._lock:
            if self._stopped:
                return
            await self.cards.async_tidy()
            for key in self.cards.unused():
                await self._async_drop_card(key)
                await self._async_changed()

    async def _async_renew_card(self, viewer: str) -> None:
        """Replace a card's viewer that Portal lost, or that was deleted there.

        An administrator allowed the dashboard on cards, and that still holds.
        """
        try:
            await self._async_make_card(self.active[viewer]["dashboard"])
        except PortalError as err:
            LOGGER.debug("Could not replace viewer %s: %s", viewer, err)
        if not self.cards.owns(viewer):
            self.active.pop(viewer, None)
            await self._async_changed()

    async def _async_push_dirty(self) -> None:
        """Send values to the viewers whose entities changed."""
        async with self._lock:
            if self._stopped:  # Or it would listen for ticks again.
                return
            dirty, self._dirty = self._dirty, set()
            before, renewed = len(self.active), False
            for viewer in dirty:
                if not (dashboard := self.showing(viewer)):
                    continue
                is_card = self.cards.owns(viewer)
                try:
                    if is_card:
                        await self._async_keep_card(viewer)
                    elif not await self._async_is_ours(viewer):
                        continue
                    active = self.active[viewer]
                    store, ticks = await self._async_stores(viewer, active["dashboard"])
                    if (
                        active["digest"] != _digest(dashboard.render())
                        or store != active.get("store")
                        or ticks != active.get("ticks")
                    ):
                        # An update changed how pages are made, or the store was
                        # deleted. Portal only attaches one along with a page.
                        await self._async_publish(viewer, active["dashboard"])
                        renewed = True
                    else:
                        await self.client.async_set_data(
                            viewer, await self._async_values(viewer, active["dashboard"])
                        )
                except PortalNotFoundError:
                    # Unpaired, or taken away from this key.
                    if is_card and self.client.is_admin:
                        await self._async_renew_card(viewer)
                    elif not is_card:
                        self.active.pop(viewer, None)
                except PortalError as err:
                    # The next heartbeat tries again.
                    LOGGER.debug("Could not send values to %s: %s", viewer, err)
            if renewed or len(self.active) != before:
                await self._async_changed()
