"""Choose what a viewer shows."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PortalConfigEntry
from .entity import PortalEntity, async_add_per_viewer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects."""
    async_add_per_viewer(entry, async_add_entities, ShowSelect)


class ShowSelect(PortalEntity, SelectEntity):
    """Dashboards, and the pages that Portal saved. Unknown when it shows neither."""

    key = "show"

    @property
    def options(self) -> list[str]:
        """Return what the viewer can show."""
        return list(self.manager.choices(self.viewer_id))

    @property
    def current_option(self) -> str | None:
        """Return what the viewer shows."""
        return self.manager.chosen(self.viewer_id)

    async def async_select_option(self, option: str) -> None:
        """Show it."""
        await self.manager.async_choose(self.viewer_id, option)
