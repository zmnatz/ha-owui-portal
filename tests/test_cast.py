"""Put screens on Google Cast displays. tests/browser_cast.py has what needs Chromium."""

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .conftest import DOMAIN, serve
from .test_app import app, connect
from .test_setup import device


async def cast(hass, name="Kitchen display", **data):
    await hass.services.async_call(DOMAIN, "cast", {"name": name, **data}, blocking=True)


@pytest.fixture
def display(portal, has_devices, tmp_path, monkeypatch):
    """Use a Portal that finds a display, but cannot draw anything for it."""
    with serve(tmp_path, cast=True) as url, monkeypatch.context() as patch:
        patch.setattr(portal, "url", url)
        yield


async def test_a_display_that_is_not_there(hass, portal, display, setup):
    await setup()
    with pytest.raises(ServiceValidationError, match="named Bedroom.*Kitchen display"):
        await cast(hass, "Bedroom")
    assert not (await portal.call("GET", "/admin/devices"))["paired"]


async def test_a_portal_that_finds_no_displays(hass, portal, has_devices, setup):
    await setup()
    with pytest.raises(ServiceValidationError, match="same network"):
        await cast(hass)


async def test_a_failure_keeps_the_screen(hass, portal, display, setup):
    await setup()
    with pytest.raises(HomeAssistantError, match="Portal could not cast to Kitchen display: "):
        await cast(hass)
    [screen] = (await portal.call("GET", "/admin/devices"))["paired"]
    assert device(hass, screen["id"]).name == "Kitchen display"
    assert (screen["image"]["width"], screen["image"]["height"]) == (1920, 1080)
    assert screen["image"]["timezone"] == hass.config.time_zone

    # The next try is for the same screen.
    with pytest.raises(HomeAssistantError):
        await cast(hass)
    assert len((await portal.call("GET", "/admin/devices"))["paired"]) == 1


async def test_a_dashboard_that_is_not_there(hass, portal, display, setup):
    await setup()
    with pytest.raises(ServiceValidationError, match="No dashboard named Doors"):
        await cast(hass, dashboard="Doors")
    assert not (await portal.call("GET", "/admin/devices"))["paired"]


async def test_the_app_cannot_cast(hass, portal, display):
    """A display cannot load pictures from the app's own network."""
    entry = await connect(hass, app(portal.url))
    with pytest.raises(ServiceValidationError, match="app"):
        await cast(hass)
    assert not (await portal.call("GET", "/admin/devices"))["paired"]
    await hass.config_entries.async_unload(entry.entry_id)
