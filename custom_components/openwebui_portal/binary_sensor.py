"""Whether a viewer is connected, and still answers."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PortalConfigEntry
from .api import Viewer
from .entity import PortalEntity, async_add_per_viewer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_per_viewer(entry, async_add_entities, ConnectedSensor)
    async_add_per_viewer(entry, async_add_entities, FrozenSensor)


class ConnectedSensor(PortalEntity, BinarySensorEntity):
    """On while the browser has Portal open."""

    key = "connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool | None:
        """Return the connection state."""
        return self.viewer.connected if self.viewer else None


class FrozenSensor(PortalEntity, BinarySensorEntity):
    """On while the browser is connected but no longer draws what it is sent."""

    key = "frozen"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: PortalConfigEntry, viewer: Viewer) -> None:
        """Initialize the sensor."""
        super().__init__(entry, viewer)
        self._checks = entry.runtime_data.checks

    @property
    def is_on(self) -> bool | None:
        """Return whether the screen is frozen."""
        return self._checks.frozen(self.viewer_id)
