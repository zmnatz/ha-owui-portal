"""Show Home Assistant dashboards on Open WebUI Portal screens."""

from __future__ import annotations

from dataclasses import dataclass

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import PortalClient
from .cards import CardViewers, async_remove_all
from .const import DOMAIN
from .coordinator import PortalCoordinator
from .dashboards import DashboardManager
from .describe import async_setup_describe
from .frame import async_setup_cards, async_update_cards
from .mcp import PortalMcpView
from .screen import AdminShortUrlView, AdminView, ScreenView, ShortUrlView
from .services import async_setup_services
from .timers import ScreenTimers

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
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


type PortalConfigEntry = ConfigEntry[PortalData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions, the card, and the addresses for MCP and screens."""
    async_setup_services(hass)
    for view in (
        PortalMcpView(),
        ScreenView(hass),
        ShortUrlView(),
        AdminView(hass),
        AdminShortUrlView(),
    ):
        hass.http.register_view(view)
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
    await coordinator.async_config_entry_first_refresh()
    manager = DashboardManager(hass, coordinator, cards)
    await manager.async_start()
    entry.async_on_unload(manager.async_stop)
    timers = ScreenTimers(hass, entry, coordinator)
    entry.runtime_data = PortalData(coordinator, manager, timers)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    timers.async_start()
    entry.async_on_unload(coordinator.async_add_listener(lambda: async_update_cards(hass)))
    entry.async_on_unload(entry.async_on_state_change(lambda: async_update_cards(hass)))
    return True


async def async_remove_entry(hass: HomeAssistant, entry: PortalConfigEntry) -> None:
    """Delete the viewers behind cards from Portal. The dashboards stay."""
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
    """Let the user delete a viewer that is not connected."""
    viewers = entry.runtime_data.coordinator.data
    ids = {viewer_id for domain, viewer_id in device.identifiers if domain == DOMAIN}
    if any(viewers[i].connected for i in ids if i in viewers):
        return False
    for viewer_id in ids:
        viewers.pop(viewer_id, None)
    return True
