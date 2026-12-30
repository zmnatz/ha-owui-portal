"""Which dashboard a viewer shows, and a picture of image screens."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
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
        entry, async_add_entities, PictureImage, fits=lambda viewer: viewer.image
    )


class DashboardSensor(PortalEntity, SensorEntity):
    """The dashboard this integration put on screen, unknown when it is not ours."""

    key = "dashboard"

    @property
    def native_value(self) -> str | None:
        """Return the dashboard's name."""
        dashboard = self.manager.showing(self.viewer_id)
        return dashboard.name if dashboard else None


class PictureImage(PortalEntity, ImageEntity):
    """The picture of an image screen, for a device without a browser."""

    key = "picture"
    _attr_content_type = "image/jpeg"

    def __init__(self, entry: PortalConfigEntry, viewer: Viewer) -> None:
        """Initialize the picture image."""
        super().__init__(entry, viewer)
        ImageEntity.__init__(self, self.hass)
        self._attr_unique_id = f"{viewer.id}_picture"
        self._attr_image_last_updated = None

    @property
    def image_url(self) -> str | None:
        """Return the URL of the picture."""
        try:
            home = get_url(self.hass, allow_cloud=False)
        except NoURLAvailableError:
            return None
        return f"{home}/portal/screen/{self.viewer_id}.jpg"

    async def async_image(self) -> bytes | None:
        """Return the image bytes."""
        url = self.image_url
        if not url:
            return None
        session = self.hass.helpers.aiohttp_client.async_get_clientsession()
        try:
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.read()
        except Exception:
            return None
        return None
