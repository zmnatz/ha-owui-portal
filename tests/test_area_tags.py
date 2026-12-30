"""Tags in Portal for the areas of screens."""

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr

from custom_components.openwebui_portal.api import PortalClient
from custom_components.openwebui_portal.area_tags import tag_for

from .conftest import DOMAIN


@pytest.fixture
def writes(monkeypatch):
    """Note each time that tags are sent."""
    sent = []
    send = PortalClient.async_set_tags

    async def note(self, viewer, tags):
        sent.append(sorted(tags))
        await send(self, viewer, tags)

    monkeypatch.setattr(PortalClient, "async_set_tags", note)
    return sent


@pytest.fixture
async def kitchen(hass, portal, has_devices, setup, writes):
    """A screen, and functions to move it and to read and set its tags."""
    viewer, _ = await portal.pair("Tablet")
    entry = await setup()

    class Screen:
        id = viewer

        async def refresh(self):
            await entry.runtime_data.coordinator.async_refresh()
            await hass.async_block_till_done()

        async def move(self, area):
            registry = dr.async_get(hass)
            device = registry.async_get_device_by_identifier((DOMAIN, viewer), entry.entry_id)
            registry.async_update_device(device.id, area_id=area and area.id)
            await hass.async_block_till_done()

        async def tags(self):
            [device] = (await portal.call("GET", "/admin/devices"))["paired"]
            return device["tags"]

        async def set_tags(self, *tags):
            await portal.call("PATCH", f"/admin/devices/{viewer}", {"tags": list(tags)})

    screen = Screen()
    screen.entry = entry
    return screen


async def test_the_tag_follows_the_area(hass, portal, kitchen):
    areas = ar.async_get(hass)
    await kitchen.set_tags("downstairs")
    await kitchen.move(areas.async_create("Kitchen"))
    assert await kitchen.tags() == ["downstairs", "kitchen"]
    # What it is for: Portal's own tools reach the room.
    await portal.call("POST", "/portal", {"tag": "Kitchen", "content": "<p>Dinner</p>"})
    assert (await portal.screen(kitchen.id))["content"] == "<p>Dinner</p>"

    living = areas.async_create("Living Room")
    await kitchen.move(living)
    assert await kitchen.tags() == ["downstairs", "living room"]
    areas.async_update(living.id, name="Lounge")
    await kitchen.refresh()
    assert await kitchen.tags() == ["downstairs", "lounge"]
    await kitchen.move(None)
    assert await kitchen.tags() == ["downstairs"]


async def test_it_only_writes_changes(hass, kitchen, writes):
    await kitchen.refresh()
    assert not writes
    await kitchen.move(ar.async_get(hass).async_create("Kitchen"))
    for _ in range(3):
        await kitchen.refresh()
    assert writes == [["kitchen"]]


async def test_a_tag_from_admin_stays(hass, kitchen, writes):
    """Also when it is the same as the area's."""
    await kitchen.set_tags("kitchen")
    await kitchen.move(ar.async_get(hass).async_create("Kitchen"))
    assert not writes
    await kitchen.move(None)
    assert await kitchen.tags() == ["kitchen"]


async def test_it_remembers_its_tag(hass, kitchen):
    """After a restart, with a move in the meantime."""
    areas = ar.async_get(hass)
    await kitchen.move(areas.async_create("Kitchen"))
    await hass.config_entries.async_unload(kitchen.entry.entry_id)
    await kitchen.move(areas.async_create("Hall"))
    assert await kitchen.tags() == ["kitchen"]
    await hass.config_entries.async_setup(kitchen.entry.entry_id)
    await hass.async_block_till_done()
    assert await kitchen.tags() == ["hall"]


async def test_no_room_for_a_tag(hass, kitchen, writes):
    full = sorted(f"tag {number:02}" for number in range(16))
    await kitchen.set_tags(*full)
    await kitchen.move(ar.async_get(hass).async_create("Kitchen"))
    assert not writes and await kitchen.tags() == full


async def test_a_limited_key_sets_no_tags(hass, portal, has_devices, setup, writes):
    viewer = await portal.connect("Tablet")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    entry = await setup(key["key"])
    registry = dr.async_get(hass)
    device = registry.async_get_device_by_identifier((DOMAIN, viewer), entry.entry_id)
    registry.async_update_device(device.id, area_id=ar.async_get(hass).async_create("Kitchen").id)
    await hass.async_block_till_done()
    assert not writes


@pytest.mark.parametrize(
    ("area", "tag"),
    [
        ("Kitchen", "kitchen"),
        ("Hall,  upstairs", "hall upstairs"),
        ("Second floor guest bathroom, at the back", "second floor guest bathroom at th"[:32]),
        (",", ""),
    ],
)
def test_names_that_portal_takes(area, tag):
    assert tag_for(area) == tag
