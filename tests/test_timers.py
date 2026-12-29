"""Voice timers over the screen in the same room.

The test harness has Home Assistant 2026.10, without `timer_list`, so most of
these use a stand-in with the same names as `TimerListEntity` and `TimerItem` in
2026.12. The last test uses the real one, and is skipped until the harness has it.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.openwebui_portal import timers
from custom_components.openwebui_portal.api import PortalError

from .conftest import DOMAIN
from .test_setup import make


@dataclass
class Timer:
    timer_id: str
    name: str | None
    status: str
    created_duration: timedelta
    finishes_at: datetime | None = None
    paused_remaining: timedelta | None = None
    ended_at: datetime | None = None


class TimerList:
    """A `timer_list` entity, and the component that holds it."""

    entity_id = "timer_list.kitchen"

    def __init__(self, hass):
        self.hass = hass
        self.timers = []
        self.listeners = []

    def get_entity(self, entity_id):
        return self if entity_id == self.entity_id else None

    def async_subscribe_updates(self, listener):
        self.listeners.append(listener)
        return lambda: self.listeners.remove(listener)

    def change(self, *items):
        self.timers = list(items)
        count = sum(item.status == "active" for item in items)
        self.hass.states.async_set(self.entity_id, str(count))
        for listener in list(self.listeners):
            listener(None)


def running(name="Pasta", minutes=5, timer_id="1"):
    length = timedelta(minutes=minutes)
    return Timer(timer_id, name, "active", length, finishes_at=dt_util.utcnow() + length)


def area_of(hass, name):
    registry = ar.async_get(hass)
    return (registry.async_get_area_by_name(name) or registry.async_create(name)).id


def add_device(hass, entry, area):
    """Add a voice satellite in an area."""
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("satellite", "kitchen")}
    )
    if area:
        dr.async_get(hass).async_update_device(device.id, area_id=area_of(hass, area))
    return device


def satellite(hass, entry, area):
    """Add the timer list of a voice satellite in an area."""
    device = add_device(hass, entry, area)
    er.async_get(hass).async_get_or_create(
        "timer_list", "satellite", "kitchen", device_id=device.id, suggested_object_id="kitchen"
    )
    hass.data["timer_list"] = component = TimerList(hass)
    component.change()
    return component


def place(hass, entry, viewer, area):
    device = entry.runtime_data.coordinator.device(viewer)
    dr.async_get(hass).async_update_device(device.id, area_id=area_of(hass, area))


async def overlays(portal, viewer):
    screen = await portal.screen(viewer)
    return {name for item in screen["viewers"] for name in item["overlays"]}


@pytest.fixture
def shown(monkeypatch):
    """Record what is put over screens."""
    seen = []
    render = timers.pages.timer_overlay

    def record(items):
        seen.append(items)
        return render(items)

    monkeypatch.setattr(timers.pages, "timer_overlay", record)
    return seen


async def settle(hass, check):
    async with asyncio.timeout(10):
        while not await check():
            async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
            await asyncio.sleep(0.05)


async def on(hass, portal, viewer, present=True):
    async def check():
        return (timers.OVERLAY in await overlays(portal, viewer)) == present

    await settle(hass, check)


async def quiet(hass):
    for _ in range(5):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=16))
        await hass.async_block_till_done(wait_background_tasks=True)
        await asyncio.sleep(0.1)


@pytest.fixture
async def kitchen(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    place(hass, entry, viewer, "Kitchen")
    await make(hass, viewer, "House", entities=[])
    return viewer, entry


async def test_a_timer_counts_down_over_the_dashboard(hass, portal, kitchen, shown):
    viewer, entry = kitchen
    component = satellite(hass, entry, "Kitchen")
    before = (await portal.screen(viewer))["content"]
    pasta = running()

    async def showing(*expected):
        async def check():
            last = shown[-1] if shown else []
            return [(t["name"], t["status"]) for t in last] == list(expected)

        await settle(hass, check)

    component.change(pasta)
    await showing(("Pasta", "active"))
    await on(hass, portal, viewer)
    assert shown[-1][0]["finishes_at"] == pasta.finishes_at.isoformat()
    assert (await portal.screen(viewer))["content"] == before

    pasta.status, pasta.paused_remaining, pasta.finishes_at = "paused", timedelta(minutes=4), None
    component.change(pasta)
    await showing(("Pasta", "paused"))
    assert shown[-1][0]["remaining"] == 240

    more = running("Pasta", 9)  # Unpaused, with time added.
    component.change(more, running("Eggs", 3, "2"))
    # The next one to finish comes first.
    await showing(("Eggs", "active"), ("Pasta", "active"))
    assert shown[-1][1]["finishes_at"] == more.finishes_at.isoformat()

    more.status, more.finishes_at, more.ended_at = "finished", None, dt_util.utcnow()
    component.change(more)
    await showing(("Pasta", "finished"))
    await on(hass, portal, viewer)


async def test_a_finished_timer_goes_by_itself(hass, portal, kitchen, monkeypatch):
    monkeypatch.setattr(timers, "TIMER_FINISHED_SECONDS", 1)
    viewer, entry = kitchen
    done = Timer("1", "Pasta", "finished", timedelta(minutes=5), ended_at=dt_util.utcnow())
    satellite(hass, entry, "Kitchen").change(done)
    await on(hass, portal, viewer)
    await on(hass, portal, viewer, present=False)


async def test_cancel_takes_it_away(hass, portal, kitchen):
    viewer, entry = kitchen
    component = satellite(hass, entry, "Kitchen")
    timer = running()
    component.change(timer)
    await on(hass, portal, viewer)
    # It stays in the list.
    timer.status, timer.finishes_at, timer.ended_at = "cancelled", None, dt_util.utcnow()
    component.change(timer)
    await on(hass, portal, viewer, present=False)


async def test_a_timer_left_by_an_earlier_run_goes(hass, portal, kitchen, monkeypatch):
    viewer, entry = kitchen
    client = entry.runtime_data.manager.client
    await client.async_overlay(viewer, "Old", 600, timers.OVERLAY)
    look, failed = client.async_screen, []

    async def fail_once(*args):
        if not failed:
            failed.append(True)
            raise PortalError("Timeout")
        return await look(*args)

    monkeypatch.setattr(client, "async_screen", fail_once)
    satellite(hass, entry, "Kitchen")
    await quiet(hass)
    assert failed
    await on(hass, portal, viewer, present=False)


async def test_it_comes_back_after_a_screen_loses_it(hass, portal, kitchen):
    viewer, entry = kitchen
    satellite(hass, entry, "Kitchen").change(running())
    await on(hass, portal, viewer)
    await entry.runtime_data.manager.client.async_dismiss(viewer, timers.OVERLAY)
    await entry.runtime_data.coordinator.async_refresh()  # The next poll.
    await on(hass, portal, viewer)


async def test_an_empty_screen_shows_it(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    place(hass, entry, viewer, "Kitchen")
    satellite(hass, entry, "Kitchen").change(running())
    await on(hass, portal, viewer)


@pytest.mark.parametrize("area", [None, "Office"])
async def test_only_the_screen_in_the_same_room(hass, portal, kitchen, shown, area):
    viewer, entry = kitchen
    satellite(hass, entry, area).change(running())
    await quiet(hass)
    assert not shown


async def test_another_agents_screen_is_left_alone(hass, portal, kitchen, shown):
    viewer, entry = kitchen
    component = satellite(hass, entry, "Kitchen")
    await portal.show(viewer, "<h1>Recipe</h1>")
    component.change(running())
    await quiet(hass)
    assert not shown and await overlays(portal, viewer) == set()


async def test_it_leaves_when_another_agent_takes_the_screen(hass, portal, kitchen):
    viewer, entry = kitchen
    satellite(hass, entry, "Kitchen").change(running())
    await on(hass, portal, viewer)
    await portal.show(viewer, "<h1>Recipe</h1>")
    await entry.runtime_data.coordinator.async_refresh()
    await on(hass, portal, viewer, present=False)


async def test_turned_off(hass, portal, kitchen):
    viewer, entry = kitchen
    component = satellite(hass, entry, "Kitchen")
    component.change(running())
    await on(hass, portal, viewer)
    hass.config.components.add("timer_list")
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["menu_options"] == ["ai_apps", "timers"]
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "timers"}
    )
    await hass.config_entries.options.async_configure(flow["flow_id"], {"timers": False})
    await on(hass, portal, viewer, present=False)
    await quiet(hass)
    assert timers.OVERLAY not in await overlays(portal, viewer)


async def test_a_limited_key_can_show_it(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    entry = await setup(key["key"])
    place(hass, entry, viewer, "Kitchen")
    component = satellite(hass, entry, "Kitchen")
    component.change(running())
    await on(hass, portal, viewer)
    component.change()
    await on(hass, portal, viewer, present=False)


async def test_unload_takes_it_away(hass, portal, kitchen, monkeypatch):
    viewer, entry = kitchen
    satellite(hass, entry, "Kitchen").change(running())
    await on(hass, portal, viewer)
    client = entry.runtime_data.manager.client
    dismiss = client.async_dismiss

    async def dismiss_later(*args):
        await asyncio.sleep(0.05)  # Home Assistant must not close the session before this.
        await dismiss(*args)

    monkeypatch.setattr(client, "async_dismiss", dismiss_later)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert timers.OVERLAY not in await overlays(portal, viewer)


async def test_a_change_while_portal_is_slow_is_not_lost(hass, portal, kitchen, monkeypatch):
    viewer, entry = kitchen
    client = entry.runtime_data.manager.client
    look, sent, answer = client.async_screen, asyncio.Event(), asyncio.Event()

    async def look_slowly(*args):
        sent.set()
        await answer.wait()
        return await look(*args)

    component = satellite(hass, entry, "Kitchen")
    component.change(running())
    await on(hass, portal, viewer)
    monkeypatch.setattr(client, "async_screen", look_slowly)
    component.change(running(minutes=6))
    await sent.wait()
    component.change()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await asyncio.sleep(0.05)
    answer.set()
    await on(hass, portal, viewer, present=False)


async def test_an_overlay_without_an_answer_is_taken_away(hass, portal, kitchen, monkeypatch):
    viewer, entry = kitchen
    client = entry.runtime_data.manager.client
    send = client.async_overlay

    async def lose_answer(*args):
        await send(*args)
        raise PortalError("Timeout")

    monkeypatch.setattr(client, "async_overlay", lose_answer)
    component = satellite(hass, entry, "Kitchen")
    component.change(running())
    await on(hass, portal, viewer)
    component.change()
    await on(hass, portal, viewer, present=False)


async def test_nothing_without_timer_lists(hass, portal, kitchen, shown):
    viewer, entry = kitchen
    await quiet(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["type"] == "form" and flow["step_id"] != "timers"
    assert not shown and DOMAIN in hass.config.components


async def test_home_assistants_own_timer_list(hass, portal, kitchen, shown):
    timer_list = pytest.importorskip("homeassistant.components.timer_list")
    viewer, entry = kitchen
    assert await async_setup_component(hass, "timer_list", {})
    entity = timer_list.InMemoryTimerListEntity()
    entity._attr_unique_id = "kitchen"
    entity.entity_id = "timer_list.kitchen"
    await hass.data["timer_list"].async_add_entities([entity])
    device = add_device(hass, entry, "Kitchen")
    er.async_get(hass).async_update_entity(entity.entity_id, device_id=device.id)

    async def showing(**expected):
        async def check():
            return bool(shown) and expected.items() <= shown[-1][0].items()

        await settle(hass, check)

    first = await entity.async_create_timer(name="Pasta", duration=timedelta(minutes=5))
    await showing(name="Pasta", status="active", length=300)
    await entity.async_pause_timer(first)
    await showing(status="paused")
    await entity.async_unpause_timer(first)
    await showing(status="active")
    # This leaves the state, the number of active timers, as it was.
    await entity.async_add_time(first, timedelta(minutes=5))
    [timer] = entity.timers
    await showing(status="active", length=300, finishes_at=timer.finishes_at.isoformat())
    await entity.async_finish_timer(first)
    await showing(status="finished")
    await on(hass, portal, viewer)
    await entity.async_remove_timer(first)
    await on(hass, portal, viewer, present=False)
    second = await entity.async_create_timer(name=None, duration=timedelta(minutes=1))
    await on(hass, portal, viewer)
    await entity.async_cancel_timer(second)
    await on(hass, portal, viewer, present=False)
