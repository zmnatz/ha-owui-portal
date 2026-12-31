"""Show Home Assistant dashboards on Open WebUI Portal screens."""

from __future__ import annotations

from dataclasses import dataclass

import aiohttp
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .admin import async_setup_admin
from .api import PortalClient
from .area_tags import async_remove_store
from .cameras import CameraVideoView
from .cards import CardViewers, async_remove_all
from .checks import ScreenChecks
from .const import DOMAIN
from .coordinator import PortalCoordinator, dashboard_of, viewer_of
from .dashboards import DashboardManager
from .describe import async_setup_describe
from .frame import async_setup_cards, async_update_cards
from .mcp import PortalMcpView
from .screen import async_setup_screens
from .services import async_setup_services
from .timers import ScreenTimers

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.NOTIFY,
    Platform.SELECT,
    Platform.SENSOR,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass(slots=True)
class PortalData:
    """What a loaded config entry holds."""

    coordinator: PortalCoordinator
    manager: DashboardManager
    timers: ScreenTimers
    checks: ScreenChecks


type PortalConfigEntry = ConfigEntry[PortalData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register what does not need Portal."""
    async_setup_services(hass)
    for view in (CameraVideoView(), PortalMcpView()):
        hass.http.register_view(view)
    async_setup_screens(hass)
    async_setup_admin(hass)
    await async_setup_cards(hass)
    async_setup_describe(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PortalConfigEntry) -> bool:
    """Connect to Portal."""
    client = PortalClient(
        async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar()),
        entry.data[CONF_URL],
        entry.data[CONF_API_KEY],
    )
    coordinator = PortalCoordinator(hass, entry, client)
    entry.async_on_unload(coordinator.async_withdraw_all)
    cards = CardViewers(hass, coordinator)
    await cards.async_load()
    await coordinator.area_tags.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.async_on_unload(
        hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, coordinator.async_device_updated)
    )
    manager = DashboardManager(hass, coordinator, cards)
    await manager.async_start()
    entry.async_on_unload(manager.async_stop)
    timers = ScreenTimers(hass, entry, coordinator)
    checks = ScreenChecks(hass, coordinator)
    entry.runtime_data = PortalData(coordinator, manager, timers, checks)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    timers.async_start()
    entry.async_on_unload(checks.async_start())
    entry.async_on_unload(coordinator.async_add_listener(lambda: async_update_cards(hass)))
    entry.async_on_unload(entry.async_on_state_change(lambda: async_update_cards(hass)))
    return True


async def async_remove_entry(hass: HomeAssistant, entry: PortalConfigEntry) -> None:
    """Delete the viewers behind cards from Portal. The dashboards stay."""
    await async_remove_store(hass)
    await async_remove_all(
        hass,
        PortalClient(
            async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY]
        ),
    )


async def async_unload_entry(hass: HomeAssistant, entry: PortalConfigEntry) -> bool:
    """Disconnect from Portal."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    # Not in async_on_unload, where the session closes before this is done.
    await entry.runtime_data.timers.async_stop()
    await entry.runtime_data.manager.async_finish()
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: PortalConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Let the user delete a dashboard, or a viewer that is not connected."""
    if entry.state is not ConfigEntryState.LOADED:
        raise HomeAssistantError("Portal is not connected. Try again later.")
    data = entry.runtime_data
    if key := dashboard_of(device):
        if dashboard := data.manager.dashboards.get(key):
            await data.manager.async_delete(dashboard.name)
        return True
    viewers = data.coordinator.data
    viewer_id = viewer_of(device)
    if viewer_id in viewers and viewers[viewer_id].connected:
        return False
    viewers.pop(viewer_id, None)
    return True
