"""Which dashboard a viewer shows, and a picture of image screens."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.network import NoURLAvailableError, get_url

from . import PortalConfigEntry
from .api import Viewer
from .entity import PortalEntity, async_add_per_viewer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_per_viewer(entry, async_add_entities, DashboardSensor)
    async_add_per_viewer(
        entry, async_add_entities, PictureSensor, fits=lambda viewer: viewer.image
    )


class DashboardSensor(PortalEntity, SensorEntity):
    """The dashboard this integration put on screen, unknown when it is not ours."""

    key = "dashboard"

    @property
    def native_value(self) -> str | None:
        """Return the dashboard's name."""
        dashboard = self.manager.showing(self.viewer_id)
        return dashboard.name if dashboard else None


class PictureSensor(PortalEntity, SensorEntity):
    """The address of an image screen's picture, which a device without a browser loads."""

    key = "picture"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_registry_visible_default = False

    @property
    def native_value(self) -> str:
        """Return a JPG, which is smaller than a PNG."""
        return "jpg"

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Return the addresses of the picture, with the secret that is its login."""
        try:
            home = get_url(self.hass, allow_cloud=False)
        except NoURLAvailableError:
            home = ""
        base = f"{home}/portal/screen/{self.viewer_id}"
        return {"picture": f"{base}.jpg", "picture_png": f"{base}.png"}
