"""Calendar events, which pages read from a Portal store."""

from datetime import timedelta

import pytest
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import ADMIN, DOMAIN
from .test_assist import tools  # noqa: F401
from .test_setup import make


class Family(CalendarEntity):
    _attr_name = "Family"
    entity_id = "calendar.family"

    def __init__(self):
        today = dt_util.now().date()
        self.events = [
            CalendarEvent(
                today, today + timedelta(days=1), "Trash", description="private", location="Curb"
            )
        ]
        self.broken = False

    @property
    def event(self):
        return None

    async def async_get_events(self, hass, start_date, end_date):
        if self.broken:
            raise TimeoutError
        assert start_date < dt_util.now().replace(day=1) and end_date - start_date > timedelta(89)
        return self.events

    def add(self, summary):
        start = dt_util.now() + timedelta(hours=1)
        self.events = [*self.events, CalendarEvent(start, start + timedelta(hours=1), summary)]


@pytest.fixture
async def family(hass, portal):
    if "data" in await portal.call("GET", "/portal"):
        pytest.skip("Portal 0.4 has no stores")
    for store in await portal.call("GET", "/stores"):
        await portal.call("DELETE", f"/admin/stores/{store['id']}")
    assert await async_setup_component(hass, "calendar", {})
    entity = Family()
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    return entity


async def stores(portal):
    return {store["name"].rpartition(" ")[0]: store["id"] for store in await portal.call("GET", "/stores")}


async def summaries(portal, name="Home Assistant: Week"):
    data = await portal.call("GET", f"/stores/{(await stores(portal))[name]}")
    return {c["id"]: [event["summary"] for event in c["events"]] for c in data["calendars"]}


async def push(hass, manager):
    for key in manager.dashboards:
        manager.stores.expire(key)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done(wait_background_tasks=True)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=65))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_events_follow_the_calendar(hass, portal, setup, family):
    viewer = await portal.connect("Kitchen")
    manager = (await setup()).runtime_data.manager
    hass.states.async_set("lock.front", "locked")
    await make(hass, viewer, "Week", entities=["calendar.family", "lock.front"])
    assert await summaries(portal) == {"calendar.family": ["Trash"]}
    store = (await stores(portal))["Home Assistant: Week"]
    [event] = (await portal.call("GET", f"/stores/{store}"))["calendars"][0]["events"]
    assert event.keys() == {"start", "end", "summary", "location"}
    assert len(event["start"]) == 10

    before = (await portal.screen(viewer))["content"]
    family.add("Gymnastics")
    await push(hass, manager)
    assert await summaries(portal) == {"calendar.family": ["Trash", "Gymnastics"]}
    # It changed without loading the page again.
    history = await portal.call("GET", "/portal/history", viewer=viewer)
    assert len(history) == 1 and (await portal.screen(viewer))["content"] == before

    # An outage keeps what is there.
    family.broken = True
    await push(hass, manager)
    assert await summaries(portal) == {"calendar.family": ["Trash", "Gymnastics"]}


async def test_store_comes_back_and_goes_with_its_dashboard(hass, portal, setup, family):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    await make(hass, viewer, "Week", entities=["calendar.family"])
    first = (await stores(portal))["Home Assistant: Week"]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data.manager
    await push(hass, manager)
    assert await stores(portal) == {"Home Assistant: Week": first}

    await portal.call("DELETE", f"/admin/stores/{first}")
    family.add("Swim")
    await push(hass, manager)
    second = (await stores(portal))["Home Assistant: Week"]
    assert second != first and manager.active[viewer]["store"] == second
    assert await summaries(portal) == {"calendar.family": ["Trash", "Swim"]}

    # Home Assistant lost track of it.
    manager.stores.ids.clear()
    await push(hass, manager)
    assert await stores(portal) == {"Home Assistant: Week": second}

    await hass.services.async_call(DOMAIN, "delete_dashboard", {"name": "Week"}, blocking=True)
    assert await stores(portal) == {}


async def test_only_calendars_the_assistant_may_see(hass, portal, setup, family, tools):  # noqa: F811
    await portal.connect("Kitchen")
    manager = (await setup()).runtime_data.manager
    async_expose_entity(hass, "conversation", "calendar.family", True)
    error, result = await tools("make_dashboard", name="Week", entities=["calendar.family"])
    assert not error, result
    assert await summaries(portal) == {"calendar.family": ["Trash"]}
    async_expose_entity(hass, "conversation", "calendar.family", False)
    await push(hass, manager)
    assert await summaries(portal) == {"calendar.family": []}


async def test_key_that_may_not_write_stores(hass, portal, setup, family, caplog):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    manager = (await setup(key["key"])).runtime_data.manager
    await make(hass, viewer, "Week", entities=["calendar.family"])
    await push(hass, manager)
    assert (await portal.data(viewer))["states"]["calendar.family"]
    assert await stores(portal) == {}
    assert caplog.text.count("may not write to stores") == 1
    assert ADMIN not in caplog.text
