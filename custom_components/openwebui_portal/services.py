"""Actions, for automations and scripts."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.const import ATTR_DEVICE_ID, ATTR_ENTITY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service import async_register_admin_service

from . import cameras
from .const import CAMERA_LIMIT, CAMERA_SECONDS, DOMAIN, IMAGE_HEIGHT, IMAGE_WIDTH
from .coordinator import viewer_of
from .dashboards import Dashboard, DashboardManager
from .screens import find_entities

_SHOW = {
    probatio.Required("name"): cv.string,
    probatio.Optional(ATTR_DEVICE_ID, default=list): probatio.All(cv.ensure_list, [cv.string]),
}


def _data(hass: HomeAssistant) -> Any:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Open WebUI Portal is not set up")
    return entries[0].runtime_data


def _viewers(hass: HomeAssistant, call: ServiceCall) -> list[str]:
    """Return the viewer IDs of the chosen devices."""
    result = []
    for device_id in call.data[ATTR_DEVICE_ID]:
        device = dr.async_get(hass).async_get(device_id)
        viewer = viewer_of(device) if device else None
        if viewer is None:
            raise ServiceValidationError(f"{device_id} is not a Portal viewer")
        result.append(viewer)
    return result


async def _save(call: ServiceCall) -> None:
    hass = call.hass
    manager = _data(hass).manager
    viewers = _viewers(hass, call)
    await manager.async_save(
        Dashboard(
            name=call.data["name"],
            entities=find_entities(hass, call.data["entities"], None),
            html=call.data.get("html"),
            note=call.data.get("note"),
            clock=call.data.get("clock", True),
        ),
        viewers,
    )


def _require(manager: DashboardManager, name: str) -> None:
    if not manager.find(name):
        raise ServiceValidationError(f"No dashboard named {name}")


async def _show(call: ServiceCall) -> None:
    manager = _data(call.hass).manager
    _require(manager, call.data["name"])
    for viewer in _viewers(call.hass, call):
        await manager.async_show(viewer, call.data["name"])


async def _delete(call: ServiceCall) -> None:
    if not await _data(call.hass).manager.async_delete(call.data["name"]):
        raise ServiceValidationError(f"No dashboard named {call.data['name']}")


async def _show_camera(call: ServiceCall) -> None:
    coordinator = _data(call.hass).coordinator
    viewers = _viewers(call.hass, call)
    await cameras.async_pop_up(
        coordinator, call.data[ATTR_ENTITY_ID], viewers, call.data["seconds"]
    )


async def _create_image_screen(call: ServiceCall) -> ServiceResponse:
    """Add a screen for a device without a browser."""
    viewer_id, url = await _data(call.hass).coordinator.async_add_image_screen(
        call.data["name"], call.data["width"], call.data["height"]
    )
    return {"viewer_id": viewer_id, "url": url}


async def _cast(call: ServiceCall) -> None:
    """Put a screen on a Google Cast display, with a dashboard if one is given."""
    data = _data(call.hass)
    dashboard = call.data.get("dashboard")
    if dashboard:
        _require(data.manager, dashboard)
    viewer = await data.coordinator.async_cast(call.data["name"])
    if dashboard:
        await data.manager.async_show(viewer, dashboard)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN,
        "make_dashboard",
        _save,
        probatio.Schema(
            {
                **_SHOW,
                probatio.Optional("entities", default=list): cv.entity_ids,
                probatio.Optional("html"): cv.string,
                probatio.Optional("note"): cv.string,
                probatio.Optional("clock"): cv.boolean,
            }
        ),
    )
    hass.services.async_register(DOMAIN, "show_dashboard", _show, probatio.Schema(_SHOW))
    hass.services.async_register(
        DOMAIN,
        "delete_dashboard",
        _delete,
        probatio.Schema({probatio.Required("name"): cv.string}),
    )
    hass.services.async_register(
        DOMAIN,
        "show_camera",
        _show_camera,
        probatio.Schema(
            {
                probatio.Required(ATTR_ENTITY_ID): cv.entity_domain("camera"),
                probatio.Required(ATTR_DEVICE_ID): probatio.All(
                    cv.ensure_list, [cv.string], probatio.Length(min=1)
                ),
                probatio.Optional("seconds", default=CAMERA_SECONDS): probatio.All(
                    probatio.Coerce(int), probatio.Range(min=1, max=CAMERA_LIMIT)
                ),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        "cast",
        _cast,
        probatio.Schema(
            {
                probatio.Required("name"): probatio.All(
                    cv.string, str.strip, probatio.Length(min=1)
                ),
                probatio.Optional("dashboard"): cv.string,
            }
        ),
    )
    # Only for administrators: the link is a credential for the screen.
    async_register_admin_service(
        hass,
        DOMAIN,
        "create_image_screen",
        _create_image_screen,
        probatio.Schema(
            {
                probatio.Required("name"): probatio.All(
                    cv.string, str.strip, probatio.Length(min=1)
                ),
                probatio.Required("width"): probatio.All(
                    probatio.Coerce(int), probatio.Range(*IMAGE_WIDTH)
                ),
                probatio.Required("height"): probatio.All(
                    probatio.Coerce(int), probatio.Range(*IMAGE_HEIGHT)
                ),
            }
        ),
        # Required, because nothing shows the link again.
        supports_response=SupportsResponse.ONLY,
    )
