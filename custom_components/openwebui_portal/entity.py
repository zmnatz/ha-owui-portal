from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import PortalConfigEntry
from .api import Viewer
from .const import DOMAIN
from .coordinator import PortalCoordinator, model_of


class PortalEntity(CoordinatorEntity[PortalCoordinator]):
    """An entity of one viewer."""

    _attr_has_entity_name = True
    key: str

    def __init__(self, entry: PortalConfigEntry, viewer: Viewer) -> None:
        """Initialize the entity."""
        super().__init__(entry.runtime_data.coordinator)
        self.manager = entry.runtime_data.manager
        self.viewer_id = viewer.id
        self._attr_unique_id = f"{viewer.id}_{self.key}"
        self._attr_translation_key = self.key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, viewer.id)},
            name=viewer.name,
            manufacturer="Open WebUI",
            model=model_of(viewer),
        )

    @property
    def viewer(self) -> Viewer | None:
        """Return the viewer's latest status."""
        return self.coordinator.data.get(self.viewer_id)

    @property
    def available(self) -> bool:
        """Return whether Portal still knows the viewer."""
        return super().available and self.viewer is not None



class ImageScreenEntity(PortalEntity):
    """Image screen picture entity, shows the current picture URL."""

    key = "picture"
    _attr_entity_registry_visible_default = False

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        viewer = self.viewer
        if viewer is None or not viewer.image:
            return {}
        return {
            "picture": f"/portal/screen/{viewer.id}.jpg",
            "picture_png": f"/portal/screen/{viewer.id}.png",
        }


@callback
def async_add_per_viewer(
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[PortalConfigEntry, Viewer], Entity],
    fits: Callable[[Viewer], bool] = lambda _: True,
) -> None:
    """Add an entity for each viewer that it fits, now and as more are paired."""
    coordinator = entry.runtime_data.coordinator
    added: set[str] = set()

    @callback
    def add_new() -> None:
        wanted = {i for i, viewer in coordinator.data.items() if fits(viewer)}
        new: Iterable[str] = wanted - added
        added.intersection_update(wanted)
        added.update(new)
        async_add_entities(create(entry, coordinator.data[i]) for i in new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
