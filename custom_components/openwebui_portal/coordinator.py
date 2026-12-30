"""Keep the list of viewers up to date."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import replace

from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY, ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import discovery_flow
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    CastDisplay,
    PendingScreen,
    PortalAuthError,
    PortalClient,
    PortalError,
    PortalNotFoundError,
    SavedPage,
    Viewer,
)
from .area_tags import AreaTags
from .const import CONF_APP, DOMAIN, LOGGER, POLL_INTERVAL
from .screen import picture_link

# Starts the identifier of a dashboard's device. Portal's viewer IDs have no colon.
_DASHBOARD = "dashboard:"
_IMAGE_MODEL = "Portal image screen"


def model_of(viewer: Viewer) -> str:
    """Return the model of a screen's device, which also tells what it was while offline."""
    return _IMAGE_MODEL if viewer.image else "Portal viewer"


@callback
def viewer_of(device: dr.DeviceEntry) -> str | None:
    """Return the viewer ID of a screen's device."""
    ids = (i for domain, i in device.identifiers if domain == DOMAIN)
    return next((i for i in ids if not i.startswith(_DASHBOARD)), None)


@callback
def dashboard_of(device: dr.DeviceEntry) -> str | None:
    """Return the key of a dashboard's device."""
    ids = (i for domain, i in device.identifiers if domain == DOMAIN)
    return next((i.removeprefix(_DASHBOARD) for i in ids if i.startswith(_DASHBOARD)), None)


class PortalCoordinator(DataUpdateCoordinator[dict[str, Viewer]]):
    """Poll Portal for its viewers."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: PortalClient) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=POLL_INTERVAL,
        )
        self.client = client
        self.area_tags = AreaTags(hass, client)
        # The pages that Portal saved, by viewer.
        self.library: dict[str, list[SavedPage]] = {}
        # Viewers behind cards, which are not screens.
        self._hidden: set[str] = set()
        self._offers_paused = False
        # Screens that Home Assistant offers to add.
        self._offered: set[str] = set()

    @callback
    def device(self, viewer_id: str) -> dr.DeviceEntry | None:
        """Return a viewer's device."""
        return dr.async_get(self.hass).async_get_device_by_identifier(
            (DOMAIN, viewer_id), self.config_entry.entry_id
        )

    @callback
    def async_sync_dashboards(self, names: dict[str, str]) -> None:
        """Have a device for each dashboard, by key, so that it can be deleted like one."""
        registry = dr.async_get(self.hass)
        entry_id = self.config_entry.entry_id
        for device in dr.async_entries_for_config_entry(registry, entry_id):
            if (key := dashboard_of(device)) and key not in names:
                registry.async_remove_device(device.id)
        for key, name in names.items():
            registry.async_get_or_create(
                config_entry_id=entry_id,
                identifiers={(DOMAIN, f"{_DASHBOARD}{key}")},
                name=name,
                manufacturer="Open WebUI",
                model="Portal",
                entry_type=dr.DeviceEntryType.SERVICE,
            )

    @callback
    def hide(self, viewer_id: str) -> None:
        """Keep a viewer out of the list from now on."""
        self._hidden.add(viewer_id)
        self._withdraw(viewer_id)

    @contextmanager
    def no_offers(self) -> Iterator[None]:
        """Wait with offering screens, while a new viewer cannot be told from one."""
        self._offers_paused = True
        try:
            yield
        finally:
            self._offers_paused = False

    def _visible[T](self, items: dict[str, T]) -> dict[str, T]:
        return {key: item for key, item in items.items() if key not in self._hidden}

    def _known(self) -> dict[str, Viewer]:
        """Return viewers seen before, which a scoped key cannot list offline."""
        if self.data:
            return self.data
        known = {}
        for device in dr.async_entries_for_config_entry(
            dr.async_get(self.hass), self.config_entry.entry_id
        ):
            if viewer_id := viewer_of(device):
                known[viewer_id] = Viewer(
                    viewer_id,
                    device.name or viewer_id,
                    False,
                    image=device.model == _IMAGE_MODEL,
                )
        return known

    async def _async_update_data(self) -> dict[str, Viewer]:
        """Fetch the viewers."""
        try:
            listing = await self.client.async_viewers()
        except PortalAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PortalError as err:
            raise UpdateFailed(str(err)) from err

        if not self._offers_paused:
            self._offer(self._visible(listing.pending))
        viewers = self._visible(listing.viewers)
        registry = dr.async_get(self.hass)
        known = self._known()
        if listing.complete:
            for viewer_id in known.keys() - viewers.keys():
                if device := self.device(viewer_id):
                    registry.async_remove_device(device.id)
        else:
            viewers = {
                viewer_id: replace(viewer, connected=False) for viewer_id, viewer in known.items()
            } | viewers

        for viewer_id, viewer in viewers.items():
            device = self.device(viewer_id)
            if device and (device.name, device.model) != (viewer.name, model_of(viewer)):
                registry.async_update_device(
                    device.id, name=viewer.name, model=model_of(viewer)
                )
        await self.area_tags.async_sync(listing.tags, self._areas(viewers))
        pages = await asyncio.gather(*(self._async_library(viewer_id) for viewer_id in viewers))
        self.library = dict(zip(viewers, pages, strict=True))
        return viewers

    async def _async_library(self, viewer_id: str) -> list[SavedPage]:
        try:
            return await self.client.async_library(viewer_id)
        except PortalNotFoundError:
            # A viewer that has shown nothing yet, or an offline one with a scoped key.
            return []
        except PortalError as err:
            LOGGER.debug("Could not list saved pages: %s", err)
            return self.library.get(viewer_id, [])

    @callback
    def _offer(self, pending: dict[str, PendingScreen]) -> None:
        """Show screens that wait for approval as discovered, for as long as they wait."""
        for viewer_id in self._offered - pending.keys():
            self._withdraw(viewer_id)
        for viewer_id in pending.keys() - self._offered:
            self._offered.add(viewer_id)
            discovery_flow.async_create_flow(
                self.hass,
                DOMAIN,
                context={"source": SOURCE_INTEGRATION_DISCOVERY},
                data=pending[viewer_id],
            )

    @callback
    def _withdraw(self, viewer_id: str) -> None:
        self._offered.discard(viewer_id)
        flows = self.hass.config_entries.flow
        for flow in flows.async_progress_by_handler(DOMAIN, match_context={"unique_id": viewer_id}):
            flows.async_abort(flow["flow_id"])

    @callback
    def async_withdraw_all(self) -> None:
        """Stop offering screens, because nothing can add them now."""
        for viewer_id in list(self._offered):
            self._withdraw(viewer_id)

    @callback
    def _areas(self, viewers: Iterable[str]) -> dict[str, str | None]:
        """Return the names of the areas that screens are in."""
        registry = ar.async_get(self.hass)
        areas: dict[str, str | None] = {}
        for viewer_id in viewers:
            if device := self.device(viewer_id):
                area = registry.async_get_area(device.area_id) if device.area_id else None
                areas[viewer_id] = area.name if area else None
        return areas

    @callback
    def async_device_updated(self, event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        """Update a screen's tag right after it moved to another area."""
        if event.data["action"] != "update" or "area_id" not in event.data["changes"]:
            return
        device = dr.async_get(self.hass).async_get(event.data["device_id"])
        if device and device.config_entry_id == self.config_entry.entry_id and viewer_of(device):
            self.config_entry.async_create_task(self.hass, self.async_refresh())

    async def async_add_image_screen(self, name: str, width: int, height: int) -> tuple[str, str]:
        """Add a screen for a device without a browser. Return its ID and picture link."""
        viewer_id, link = await self.client.async_create_image_screen(name, width, height)
        # So that its device is there right away.
        await self.async_refresh()
        return viewer_id, picture_link(self.hass, link)

    async def async_cast(self, name: str) -> str:
        """Have Portal show its screen on a Google Cast display. Return the screen's ID.

        Portal stops once another app is on the display, and nothing here starts it
        again. It cannot tell when something else uses the same app, Google's default
        media receiver.
        """
        if CONF_APP in self.config_entry.data:
            # Portal would report success, with an address that the display cannot load.
            raise ServiceValidationError(
                "The Portal app cannot cast, because displays cannot reach its internal "
                "network. This needs a Portal of your own on your home network"
            )
        display = await self._async_find_cast(name)
        if display.screen:
            viewer_id, error = display.screen, None
            try:
                await self.client.async_show_cast(viewer_id)
            except PortalError as err:
                error = str(err)
        else:
            viewer_id, error = await self.client.async_add_cast(
                display, self.hass.config.time_zone
            )
        # So that its device is there right away, also when only casting failed.
        await self.async_refresh()
        if error:
            raise PortalError(f"Portal could not cast to {display.name}: {error}")
        return viewer_id

    async def _async_find_cast(self, name: str) -> CastDisplay:
        """Return the Google Cast display with a name."""
        # Portal knows where those with a screen are, without a search.
        for search in (self.client.async_added_casts, self.client.async_cast_displays):
            found = await search()
            for display in found:
                if display.name.casefold() == name.casefold():
                    return display
        if found:
            names = ", ".join(display.name for display in found)
            raise ServiceValidationError(
                f"Portal found no Google Cast display named {name}, only: {names}"
            )
        raise ServiceValidationError(
            "Portal found no Google Cast displays. It must have Google Cast support, "
            "and be on the same network as the displays"
        )

    async def async_add_screen(self, screen: PendingScreen, name: str, area: str | None) -> None:
        """Approve a screen and make its device."""
        # A poll that finds it approved must not close the dialog that did it.
        self._offered.discard(screen.id)
        try:
            await self.client.async_approve(screen.id, name)
        except PortalError:
            self._offered.add(screen.id)
            raise
        registry = dr.async_get(self.hass)
        device = registry.async_get_or_create(
            config_entry_id=self.config_entry.entry_id,
            identifiers={(DOMAIN, screen.id)},
            name=name,
        )
        if area:
            registry.async_update_device(device.id, area_id=area)
        await self.async_refresh()
