"""Setup, viewers as devices, actions, and sharing a screen with other agents."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.openwebui_portal import dashboards, pages

from custom_components.openwebui_portal.api import PortalClient
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import ADMIN, DOMAIN


def device(hass, viewer):
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    return dr.async_get(hass).async_get_device_by_identifier((DOMAIN, viewer), entry.entry_id)


def state(hass, platform, viewer, key):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{viewer}_{key}")
    return hass.states.get(entity_id).state if entity_id else None


async def make(hass, viewer, name="Doors", **data):
    await hass.services.async_call(
        DOMAIN,
        "make_dashboard",
        {"name": name, "device_id": device(hass, viewer).id, **data},
        blocking=True,
    )


async def test_flow(hass, portal):
    async def submit(url, key):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        return await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"url": url, "api_key": key}
        )

    assert (await submit("portal", ADMIN))["errors"] == {"url": "invalid_url"}
    assert (await submit("http://127.0.0.1:1", ADMIN))["errors"] == {"base": "cannot_connect"}
    assert (await submit(portal.url, "wrong"))["errors"] == {"api_key": "invalid_auth"}
    result = await submit(f"{portal.url}/admin/", f" {ADMIN} ")
    assert result["type"] == "create_entry"
    assert result["data"] == {"url": portal.url, "api_key": ADMIN}


async def test_dashboards_are_devices_that_can_be_deleted(hass, portal, setup, hass_ws_client):
    kitchen = await portal.connect("Kitchen")
    entry = await setup()
    assert await async_setup_component(hass, "config", {})
    await make(hass, kitchen, "Morning", html="<p>Hi")
    await make(hass, kitchen, "Night", html="<p>Bye")
    # Neither a poll nor a restart takes them for viewers that are gone.
    await entry.runtime_data.coordinator.async_refresh()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    morning, night = device(hass, "dashboard:morning"), device(hass, "dashboard:night")
    assert (morning.name, night.name) == ("Morning", "Night")
    assert list(entry.runtime_data.coordinator.data) == [kitchen]
    with pytest.raises(ServiceValidationError, match="not a Portal viewer"):
        await hass.services.async_call(
            DOMAIN, "show_dashboard", {"name": "Night", "device_id": morning.id}, blocking=True
        )

    client = await hass_ws_client(hass)

    async def remove(device_id):
        await client.send_json_auto_id(
            {"type": "config/device_registry/remove", "device_id": device_id}
        )
        return (await client.receive_json())["success"]

    # This one is on the screen, which is cleared. The screen itself is connected, so it stays.
    assert await remove(night.id)
    assert not await remove(device(hass, kitchen).id)
    assert list(entry.runtime_data.manager.dashboards) == ["morning"]
    assert device(hass, "dashboard:night") is None
    assert (await portal.screen(kitchen))["content"] is None

    # And the other way around.
    await hass.services.async_call(DOMAIN, "delete_dashboard", {"name": "Morning"}, blocking=True)
    assert device(hass, "dashboard:morning") is None

    await make(hass, kitchen, "Late", html="<p>Hi")
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not await remove(device(hass, "dashboard:late").id)


async def test_viewers_follow_portal(hass, portal, setup):
    online = await portal.connect("Kitchen")
    offline, _ = await portal.pair("Office")
    coordinator = (await setup()).runtime_data.coordinator
    assert state(hass, "binary_sensor", online, "connected") == "on"
    assert state(hass, "binary_sensor", offline, "connected") == "off"

    added = await portal.connect("Hall")
    await portal.call("PATCH", f"/admin/devices/{online}", {"name": "Den"})
    await portal.call("DELETE", f"/admin/devices/{offline}")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert device(hass, online).name == "Den"
    assert device(hass, offline) is None
    assert state(hass, "binary_sensor", added, "connected") == "on"


@pytest.mark.parametrize("limited", [False, True])
async def test_devices_without_a_screen_are_not_screens(hass, portal, setup, limited):
    kitchen = await portal.connect("Kitchen")
    button = (await portal.call("POST", "/admin/devices", {"name": "Button"}))["id"]
    key = ADMIN
    if limited:
        body = {"name": "HA", "devices": [kitchen, button]}
        key = (await portal.call("POST", "/admin/keys", body))["key"]
    entry = await setup(key)
    assert list(entry.runtime_data.coordinator.data) == [kitchen]
    assert device(hass, button) is None
    # Nor does it get in the way of what goes to every screen.
    await make(hass, kitchen, html="<p>Hi")
    assert "<p>Hi" in (await portal.screen(kitchen))["content"]


async def test_scoped_key(hass, portal, setup):
    mine, other = await portal.connect("Mine"), await portal.connect("Other")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [mine]})
    entry = await setup(key["key"])
    assert device(hass, mine) and device(hass, other) is None

    # A scoped key no longer lists a viewer that goes offline. Keep its device.
    portal.streams.pop(mine).close()
    await hass.async_add_executor_job(time.sleep, 1)
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor", mine, "connected") == "off"
    await hass.services.async_call(DOMAIN, "make_dashboard", {"name": "Doors"}, blocking=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor", mine, "connected") == "off"
    assert list(entry.runtime_data.coordinator.data) == [mine]

    hass.states.async_set("lock.front", "locked")
    await make(hass, mine, entities=["lock.front"])
    assert (await portal.data(mine))["states"]["lock.front"]["state"] == "locked"
    assert (await portal.screen(other))["content"] is None


async def test_attributes_that_are_gone_leave_the_screen(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    await setup()
    hass.states.async_set("light.lamp", "on", {"brightness": 128})
    await make(hass, viewer, entities=["light.lamp"])
    lamp = (await portal.data(viewer))["states"]["light.lamp"]
    assert lamp["attributes"]["brightness"] == 128

    hass.states.async_set("light.lamp", "off")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    lamp = (await portal.data(viewer))["states"]["light.lamp"]
    assert (lamp["state"], "brightness" in lamp["attributes"]) == ("off", False)


async def test_pages_on_screen_are_renewed_after_an_update(hass, portal, setup, monkeypatch):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await make(hass, viewer, entities=["lock.front"])
    old = (await portal.screen(viewer))["content"]

    render = dashboards.Dashboard.render
    monkeypatch.setattr(dashboards.Dashboard, "render", lambda self: render(self) + "<!-- new -->")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (await portal.screen(viewer))["content"] == old + "<!-- new -->"
    assert (await portal.data(viewer))["states"]["lock.front"]["state"] == "locked"
    assert viewer in entry.runtime_data.manager.active


async def test_dashboard_that_was_let_go_is_found_on_the_screen(hass, portal, setup, monkeypatch):
    viewer = await portal.connect("Kitchen")
    other = await portal.connect("Hall")
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    helper = pages._cache["runtime.js"]
    monkeypatch.setitem(pages._cache, "runtime.js", helper + "/* old */")
    await make(hass, viewer, entities=["lock.front"])
    await portal.show(other, "<p>Theirs")
    entry.runtime_data.manager.active.clear()
    await entry.runtime_data.manager._async_changed()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "sensor", viewer, "dashboard") == "Doors"
    assert list(entry.runtime_data.manager.active) == [viewer]
    hass.states.async_set("lock.front", "unlocked")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (await portal.data(viewer))["states"]["lock.front"]["state"] == "unlocked"
    # The page on screen has the helper of this version again.
    assert "/* old */" not in (await portal.screen(viewer))["content"]
    assert (await portal.screen(other))["content"] == "<p>Theirs"


async def test_other_agents_page_is_left_alone(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await make(hass, viewer, entities=["lock.front"])
    assert state(hass, "sensor", viewer, "dashboard") == "Doors"

    await portal.show(viewer, "<p>Theirs")
    kind = "data" if "data" in await portal.screen(viewer) else "state"
    await portal.call("POST", f"/portal/{kind}", {"theirs": 1}, viewer=viewer)
    hass.states.async_set("lock.front", "unlocked")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert viewer not in entry.runtime_data.manager.active
    # Neither a push, nor changing or deleting the dashboard, may touch it.
    await hass.services.async_call(DOMAIN, "make_dashboard", {"name": "Doors"}, blocking=True)
    await hass.services.async_call(DOMAIN, "delete_dashboard", {"name": "Doors"}, blocking=True)
    screen = await portal.screen(viewer)
    assert (screen["content"], screen[kind]) == ("<p>Theirs", {"theirs": 1})
    assert state(hass, "sensor", viewer, "dashboard") == "unknown"


async def test_resumes_after_restart(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await make(hass, viewer, entities=["lock.front"])
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set("lock.front", "unlocked")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await portal.values(viewer, lambda s: s["lock.front"]["state"] == "unlocked")


async def test_entities(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, html="<p>Hi")
    registry = er.async_get(hass)
    notify = registry.async_get_entity_id("notify", DOMAIN, f"{viewer}_message")
    await hass.services.async_call(
        "notify", "send_message", {"entity_id": notify, "message": "Hi"}, blocking=True
    )
    assert (await portal.screen(viewer))["viewers"][0]["overlays"] == ["home_assistant"]
    button = registry.async_get_entity_id("button", DOMAIN, f"{viewer}_clear")
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    assert (await portal.screen(viewer))["content"] is None


async def test_pick_what_to_show(hass, portal, setup):
    kitchen, hall = await portal.connect("Kitchen"), await portal.connect("Hall")
    await portal.show(hall, "<title>Clock</title>old")
    await portal.show(hall, "<title>Clock</title>new")
    await portal.show(kitchen, "<title>Calendar</title>dates")
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await make(hass, kitchen, entities=["lock.front"])
    await make(hass, kitchen, "Custom", html="<html><head><title>Own title</title></head>Hi</html>")
    await entry.runtime_data.coordinator.async_refresh()
    entity_id = er.async_get(hass).async_get_entity_id("select", DOMAIN, f"{kitchen}_show")

    def shown():
        return hass.states.get(entity_id).state

    async def pick(option):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True
        )
        return (await portal.screen(kitchen))["content"]

    # Its own copies are not listed, and of two with one title only the newest.
    options = hass.states.get(entity_id).attributes["options"]
    assert options == ["Custom", "Doors", "Calendar", "Clock"]
    assert shown() == "Custom"

    assert "dates" in await pick("Calendar")
    assert shown() == "Calendar" and state(hass, "sensor", kitchen, "dashboard") == "unknown"
    # From the other screen, whose own page stays.
    assert "new" in await pick("Clock")
    assert shown() == "Clock"
    await pick("Doors")
    assert shown() == "Doors"
    await portal.values(kitchen, lambda s: s["lock.front"]["state"] == "locked")
    assert "new" in (await portal.screen(hall))["content"]

    button = er.async_get(hass).async_get_entity_id("button", DOMAIN, f"{kitchen}_clear")
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    assert shown() == "unknown"


async def test_revoked_key_asks_for_a_new_one(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    entry = await setup(key["key"])
    await portal.call("DELETE", f"/admin/keys/{key['id']}")
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    flow = hass.config_entries.flow.async_progress()[0]
    assert flow["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"api_key": ADMIN})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data["api_key"] == ADMIN and entry.state.value == "loaded"


async def test_attributes_that_are_not_json(hass, portal, setup):
    """Integrations use sets, dates and numbers that JSON does not have."""
    viewer = await portal.connect("Kitchen")
    await setup()
    odd = {
        "modes": {"heat"},
        "frozen": frozenset({"a"}),
        "at": datetime(2026, 12, 29, tzinfo=UTC),
        "every": timedelta(minutes=5),
        "none": float("nan"),
        "huge": 2**70,
        "fine": {"list": [1, 2.5, None, True]},
    }
    hass.states.async_set("climate.hall", "heat", odd)
    await make(hass, viewer, "House", entities=["climate.hall"])
    shown = (await portal.data(viewer))["states"]["climate.hall"]["attributes"]
    assert shown["modes"] == ["heat"] and shown["fine"] == odd["fine"] and shown["none"] is None
    assert shown["at"].startswith("2026-12-29T00:00") and shown["huge"] == str(2**70)


async def test_an_image_screen_has_no_speaker(hass, portal, setup):
    tablet, _ = await portal.pair("Tablet")
    frame, _ = await portal.image_screen("Frame")
    registry = er.async_get(hass)

    def speaker(viewer):
        return registry.async_get_entity_id("media_player", DOMAIN, f"{viewer}_speaker")

    entry = await setup()
    assert speaker(tablet) and not speaker(frame)
    assert device(hass, frame).name == "Frame"
    assert state(hass, "binary_sensor", frame, "connected") == "off"

    # One that an earlier version made goes away.
    registry.async_get_or_create(
        "media_player", DOMAIN, f"{frame}_speaker", config_entry=entry
    )
    assert speaker(frame)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert speaker(tablet) and not speaker(frame)


async def test_a_limited_key_remembers_image_screens(hass, portal, setup):
    """It does not list screens that are offline, as an image screen often is."""
    frame, _ = await portal.image_screen("Frame")
    entry = await setup()
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [frame]})
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_key": key["key"]})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor", frame, "connected") == "off"
    assert state(hass, "media_player", frame, "speaker") is None


async def test_an_older_portal_is_told_apart(hass, portal, monkeypatch):
    """Such as when the integration is updated before the app."""
    ask = PortalClient._request

    async def older(self, method, path, **options):
        answer = await ask(self, method, path, **options)
        return {k: v for k, v in answer.items() if k != "devices"} if path == "/portal" else answer

    monkeypatch.setattr(PortalClient, "_request", older)
    entry = MockConfigEntry(domain=DOMAIN, data={"url": portal.url, "api_key": ADMIN})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state.value == "setup_retry" and "0.8.0 or later" in entry.reason
