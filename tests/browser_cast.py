"""A dashboard on a Google Cast display, drawn with a real Chromium.

    ./test.sh --browser

Only the display is not real: tests/fake_cast is in its place.
"""

import asyncio

import pytest
from homeassistant.exceptions import HomeAssistantError
from playwright.async_api import async_playwright

from .browser_images import chromium
from .conftest import serve
from .test_app import app, connect
from .test_cast import cast
from .test_setup import device, make, state


@pytest.fixture
async def display(portal, tmp_path, monkeypatch):
    """Have Portal draw, and find a display. Return the display's folder."""
    async with async_playwright() as playwright:
        with serve(tmp_path, chromium=chromium(playwright, tmp_path), cast=True) as url:
            with monkeypatch.context() as patch:
                patch.setattr(portal, "url", url)
                yield tmp_path


def played(display):
    path = display / "played"
    return path.read_text().split() if path.exists() else []


async def plays_more(display, than):
    async with asyncio.timeout(15):
        while len(pictures := played(display)) <= than:
            await asyncio.sleep(0.2)
    return pictures


async def connected(hass, entry, viewer):
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    return state(hass, "binary_sensor", viewer, "connected")


async def test_a_dashboard_on_a_display(hass, portal, display, setup):
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await hass.services.async_call(
        "openwebui_portal",
        "make_dashboard",
        {"name": "Doors", "entities": ["lock.front"], "clock": False},
        blocking=True,
    )
    await cast(hass, dashboard="doors")
    [screen] = (await portal.call("GET", "/admin/devices"))["paired"]
    viewer = screen["id"]
    assert device(hass, viewer).name == "Kitchen display"
    assert state(hass, "sensor", viewer, "dashboard") == "Doors"
    assert await connected(hass, entry, viewer) == "on"
    await portal.values(viewer, lambda states: states["lock.front"]["state"] == "locked")

    # It updates. The display loads each picture from Portal, not from Home Assistant.
    await asyncio.sleep(5)
    before = len(played(display))
    hass.states.async_set("lock.front", "unlocked")
    pictures = await plays_more(display, before)
    async with portal.session.get(pictures[-1]) as response:
        assert response.status == 200 and response.content_type == "image/jpeg"

    # Someone casts something else. New values and dashboards don't bring it back.
    (display / "taken").touch()
    async with asyncio.timeout(15):
        while await connected(hass, entry, viewer) != "off":
            await asyncio.sleep(0.5)
    before = len(played(display))
    hass.states.async_set("lock.front", "locked")
    await make(hass, viewer, "Other", note="Hello")
    await connected(hass, entry, viewer)
    await asyncio.sleep(5)
    assert len(played(display)) == before

    # Only the action does, on the same screen.
    (display / "taken").unlink()
    await cast(hass, "kitchen DISPLAY")
    assert len(played(display)) > before
    assert await connected(hass, entry, viewer) == "on"
    assert len((await portal.call("GET", "/admin/devices"))["paired"]) == 1


@pytest.mark.parametrize(
    ("addresses", "expected"),
    [
        # The display is at 127.0.0.1.
        ("192.168.1.5/24 127.0.0.9/8", "http://127.0.0.9:8001/screen/"),
        ("192.168.1.5/24 10.1.0.5/24", "http://192.168.1.5:8001/screen/"),
    ],
)
async def test_the_app_sends_displays_to_its_port(hass, portal, tmp_path, addresses, expected):
    """Not to Portal's address on the app's own network, which they cannot reach."""
    settings = {"APP_PORT": "8001", "APP_ADDRESSES": addresses}
    async with async_playwright() as playwright:
        drawn = chromium(playwright, tmp_path)
        with serve(tmp_path, chromium=drawn, cast=True, app=settings) as url:
            entry = await connect(hass, app(url))
            await cast(hass)
            assert played(tmp_path)[0].startswith(expected)
            await hass.config_entries.async_unload(entry.entry_id)


async def test_the_app_with_its_port_closed(hass, portal, tmp_path):
    async with async_playwright() as playwright:
        with serve(tmp_path, chromium=chromium(playwright, tmp_path), cast=True, app={}) as url:
            entry = await connect(hass, app(url))
            with pytest.raises(HomeAssistantError, match="Open port 8000 under Network"):
                await cast(hass)
            assert not played(tmp_path)
            await hass.config_entries.async_unload(entry.entry_id)
