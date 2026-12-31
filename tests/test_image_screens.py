"""Add screens for devices without a browser, from Configure and with an action."""

from unittest.mock import patch

import pytest
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.core import Context
from probatio import Invalid
from yarl import URL

from .conftest import DOMAIN
from .test_app import choose
from .test_setup import device

CAN_DRAW = "custom_components.openwebui_portal.api.PortalClient.async_why_no_image_screens"
SIZE = {"width": 800, "height": 480}


async def create(hass, context=None, **data):
    return await hass.services.async_call(
        DOMAIN,
        "create_image_screen",
        {"name": "Frame", **SIZE, **data},
        blocking=True,
        return_response=True,
        context=context,
    )


async def submit(hass, form, **data):
    return await hass.config_entries.options.async_configure(form["flow_id"], {**SIZE, **data})


def screen_of(url):
    """Return what follows Home Assistant's address in a picture link."""
    assert url.startswith("http://ha.local:8123/portal/screen/") and url.endswith(".jpg")
    return f"/screen/{URL(url).name}"


@pytest.fixture
async def entry(hass, setup):
    hass.config.internal_url = "http://ha.local:8123"
    return await setup()


async def test_from_configure(hass, portal, entry):
    form = await choose(hass, entry, "image_screen")
    assert form["step_id"] == "image_screen" and not form["errors"]
    assert (await submit(hass, form, name="  "))["errors"] == {"name": "name_needed"}

    result = await submit(hass, form, name=" Frame ")
    assert result["reason"] == "image_screen_created"
    shown = result["description_placeholders"]
    assert shown["name"] == "Frame" and device(hass, shown["viewer_id"]).name == "Frame"
    # Portal knows the link: it only lacks the Chromium to draw it with.
    path = screen_of(shown["url"])
    async with portal.session.get(f"{portal.url}{path}") as response:
        assert response.status == 503

    form = await choose(hass, entry, "image_screen")
    result = await submit(hass, form, name="frame")
    assert result["errors"] == {"base": "refused"}
    assert "name" in result["description_placeholders"]["error"]


async def test_portal_that_cannot_draw(hass, entry):
    with patch(CAN_DRAW, return_value="No Chromium"):
        result = await choose(hass, entry, "image_screen")
    assert result["reason"] == "cannot_draw"
    assert result["description_placeholders"] == {"reason": "No Chromium"}


async def test_action(hass, portal, entry):
    made = await create(hass)
    assert device(hass, made["viewer_id"]).name == "Frame"
    screen_of(made["url"])
    with pytest.raises(Exception, match="Portal refused"):
        await create(hass)
    for wrong in ({"name": " "}, {"width": 63}, {"width": 3841}, {"height": 2161}):
        with pytest.raises(Invalid):
            await create(hass, **{"name": "Other", **wrong})


async def test_it_has_home_assistants_timezone(hass, portal, entry):
    await hass.config.async_set_time_zone("America/New_York")
    await create(hass)
    [screen] = (await portal.call("GET", "/admin/devices"))["paired"]
    assert screen["image"]["timezone"] == "America/New_York"


async def test_action_is_for_administrators(hass, entry, hass_read_only_user):
    with pytest.raises(Unauthorized):
        await create(hass, context=Context(user_id=hass_read_only_user.id))


async def test_a_limited_key_has_no_menu_entry(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    entry = await setup(key["key"])
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["type"] == "form" and form["step_id"] != "init"
