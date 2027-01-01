"""Connect to a Portal server."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

import probatio
from aiohasupervisor import SupervisorError
from homeassistant.components import persistent_notification
from homeassistant.components.hassio import get_supervisor_client
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_API_KEY, CONF_HOST, CONF_NAME, CONF_PORT, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.hassio import is_hassio
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.selector import (
    AreaSelector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .screen import ADMIN_SHORT_URL as ADMIN_URL
from .api import (
    PendingScreen,
    PortalAuthError,
    PortalClient,
    PortalConflictError,
    PortalError,
    PortalNotFoundError,
    normalize_url,
)
from .const import CONF_APP, CONF_TIMERS, DOMAIN, IMAGE_HEIGHT, IMAGE_WIDTH
from .mcp import PortalMcpView

_URL = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))
_KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_AI_APPS = {
    "chatgpt_url": "https://chatgpt.com/plugins",
    "gemini_url": "https://gemini.google.com/apps",
    "guide_url": "https://github.com/zmnatz/ha-owui-portal#mcp",
}


class PortalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Connect to a server, and add its screens."""

    _app: dict[str, Any]
    _screen: PendingScreen

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PortalOptionsFlow:
        """Show the way into Admin, how to add Portal to AI apps, and the voice timers' switch."""
        return PortalOptionsFlow()

    async def _async_check(self, data: dict[str, Any]) -> dict[str, str]:
        """Normalize the address, try the key, and return any errors."""
        try:
            data[CONF_URL] = normalize_url(data[CONF_URL])
        except ValueError:
            return {CONF_URL: "invalid_url"}
        data[CONF_API_KEY] = data[CONF_API_KEY].strip()
        client = PortalClient(
            async_get_clientsession(self.hass), data[CONF_URL], data[CONF_API_KEY]
        )
        try:
            await client.async_viewers()
        except PortalAuthError:
            return {CONF_API_KEY: "invalid_auth"}
        except (PortalError, KeyError, TypeError):
            return {"base": "cannot_connect"}
        return {}

    async def _async_form(
        self, step: str, user_input: dict[str, Any] | None, defaults: Mapping[str, Any]
    ) -> tuple[ConfigFlowResult | None, dict[str, Any]]:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**defaults, **user_input}
            if not (errors := await self._async_check(data)):
                return None, data
        fields: dict[Any, Any] = {}
        if step != "reauth_confirm":
            suggested = (user_input or defaults).get(CONF_URL)
            fields[probatio.Required(CONF_URL, description={"suggested_value": suggested})] = _URL
        fields[probatio.Required(CONF_API_KEY)] = _KEY
        form = self.async_show_form(
            step_id=step, data_schema=probatio.Schema(fields), errors=errors
        )
        return form, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Set up the server."""
        if self._async_current_entries(include_ignore=False):
            return self.async_abort(reason="single_instance_allowed")
        if user_input is None and await self._async_find_app():
            return await self.async_step_hassio_confirm()
        form, data = await self._async_form("user", user_input, {})
        return form or self.async_create_entry(title="Open WebUI Portal", data=data)

    async def _async_find_app(self, slug: str | None = None) -> bool:
        """Use an app that runs, or the one with this slug, as the Supervisor knows it now.

        Home Assistant only discovers an app again after a restart, but it opens this
        flow as soon as the integration is installed.
        """
        if not is_hassio(self.hass):
            return False
        try:
            found = await get_supervisor_client(self.hass).discovery.list()
        except SupervisorError:
            return False
        for message in found:
            if message.service != DOMAIN or slug not in (None, message.addon):
                continue
            self._set_app(message.addon, message.config)
            if not await self._async_check(self._app):
                # The same app can be offered under Discovered.
                await self.async_set_unique_id(message.addon, raise_on_progress=False)
                return True
        return False

    def _set_app(self, slug: str, config: Mapping[str, Any]) -> None:
        self._app = {
            CONF_URL: f"http://{config[CONF_HOST]}:{config[CONF_PORT]}",
            CONF_API_KEY: config[CONF_API_KEY],
            CONF_APP: slug,
        }

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or key."""
        entry = self._get_reconfigure_entry()
        form, data = await self._async_form("reconfigure", user_input, entry.data)
        if data and data[CONF_URL] != entry.data[CONF_URL]:
            # Another server, so the app must not take its place at the next start.
            data.pop(CONF_APP, None)
        return form or self.async_update_reload_and_abort(entry, data=data)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Handle a key that stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key."""
        entry = self._get_reauth_entry()
        form, data = await self._async_form("reauth_confirm", user_input, entry.data)
        return form or self.async_update_reload_and_abort(entry, data=data)

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """Handle a Portal server that runs as an app."""
        self._set_app(discovery_info.slug, discovery_info.config)
        for entry in self._async_current_entries(include_ignore=False):
            if entry.data.get(CONF_APP) == discovery_info.slug:
                # The app has a new key or name.
                return self.async_update_reload_and_abort(
                    entry,
                    data=self._app,
                    reason="already_configured",
                    reload_even_if_entry_is_unchanged=False,
                )
            return self.async_abort(reason="single_instance_allowed")
        await self.async_set_unique_id(discovery_info.slug)
        self._abort_if_unique_id_configured()
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Connect to the app, which already gave its address and key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if self._async_current_entries(include_ignore=False):
                return self.async_abort(reason="single_instance_allowed")
            errors = await self._async_check(self._app)
            # The app can have a new key since it was offered.
            if not errors or await self._async_find_app(self._app[CONF_APP]):
                # The app asks for the integration in a notification with this ID.
                persistent_notification.async_dismiss(self.hass, DOMAIN)
                return self.async_create_entry(title="Open WebUI Portal", data=self._app)
            errors = {"base": next(iter(errors.values()))}
        self._set_confirm_only()
        return self.async_show_form(step_id="hassio_confirm", errors=errors)

    async def async_step_integration_discovery(
        self, discovery_info: PendingScreen
    ) -> ConfigFlowResult:
        """Handle a screen that waits for approval."""
        await self.async_set_unique_id(discovery_info.id)
        self._abort_if_unique_id_configured()
        self._screen = discovery_info
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_screen()

    async def async_step_screen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add the screen, once the user has compared the code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
            if not entries:
                return self.async_abort(reason="cannot_connect")
            name = user_input[CONF_NAME].strip()
            try:
                await entries[0].runtime_data.coordinator.async_add_screen(
                    self._screen, name, user_input.get("area")
                )
            except PortalNotFoundError:
                return self.async_abort(reason="screen_expired")
            except PortalConflictError:
                errors[CONF_NAME] = "name_in_use"
            except PortalError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_abort(
                    reason="screen_added", description_placeholders={"name": name}
                )
        fields = {
            probatio.Required(CONF_NAME, default=self._screen.name): TextSelector(),
            probatio.Optional("area"): AreaSelector(),
        }
        code = self._screen.code
        return self.async_show_form(
            step_id="screen",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(fields), user_input or {}
            ),
            errors=errors,
            description_placeholders={
                "code": f"{code[:3]} {code[3:]}",
                "browser": self._screen.browser,
            },
        )


class PortalOptionsFlow(OptionsFlowWithReload):
    """Show the way into Admin and AI apps, add image screens, and switch voice timers.

    Home Assistant only opens this for administrators, and does not log or keep
    what it shows, such as the key.
    """

    def _external_address(self, *, standard_port: bool) -> str | None:
        try:
            return get_url(
                self.hass,
                allow_internal=False,
                allow_ip=False,
                require_ssl=True,
                require_standard_port=standard_port,
            )
        except NoURLAvailableError:
            return None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose what to show. Only the app makes a key that the user has not seen.

        Only an admin key can add image screens.
        """
        options = ["admin"] if CONF_APP in self.config_entry.data else []
        options.append("ai_apps")
        if (
            self.config_entry.state is ConfigEntryState.LOADED
            and self.config_entry.runtime_data.coordinator.client.is_admin
        ):
            options.append("image_screen")
        # Only there once Home Assistant has something that keeps timers.
        if "timer_list" in self.hass.config.components:
            options.append("timers")
        if len(options) > 1:
            return self.async_show_menu(step_id="init", menu_options=options)
        return await self.async_step_ai_apps()

    async def async_step_timers(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose whether screens show voice timers."""
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, **user_input})
        shown = self.config_entry.options.get(CONF_TIMERS, True)
        return self.async_show_form(
            step_id="timers",
            data_schema=probatio.Schema({probatio.Required(CONF_TIMERS, default=shown): bool}),
        )

    def _async_close(self) -> ConfigFlowResult:
        return self.async_create_entry(data=dict(self.config_entry.options))

    async def async_step_image_screen(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a screen for a device without a browser, and show its link."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="cannot_connect")
        coordinator = self.config_entry.runtime_data.coordinator
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        try:
            if user_input is None:
                if reason := await coordinator.client.async_why_no_image_screens():
                    return self.async_abort(
                        reason="cannot_draw", description_placeholders={"reason": reason}
                    )
            elif name := user_input[CONF_NAME].strip():
                viewer_id, url = await coordinator.async_add_image_screen(
                    name, user_input["width"], user_input["height"]
                )
                return self.async_abort(
                    reason="image_screen_created",
                    description_placeholders={"name": name, "viewer_id": viewer_id, "url": url},
                )
            else:
                errors[CONF_NAME] = "name_needed"
        except PortalError as err:
            # Portal says what is wrong, such as a name that is in use.
            errors["base"] = "refused"
            placeholders["error"] = str(err)
        size = {
            "width": (IMAGE_WIDTH, 800),
            "height": (IMAGE_HEIGHT, 480),
        }
        fields: dict[Any, Any] = {probatio.Required(CONF_NAME): TextSelector()}
        for key, (limits, default) in size.items():
            fields[probatio.Required(key, default=default)] = probatio.All(
                probatio.Coerce(int), probatio.Range(*limits)
            )
        return self.async_show_form(
            step_id="image_screen",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(fields), user_input or {}
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_admin(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the way into Admin, and the app's admin key."""
        if user_input is not None:
            return self._async_close()
        return self.async_show_form(
            step_id="admin",
            description_placeholders={
                "key": self.config_entry.data[CONF_API_KEY],
                "path": ADMIN_URL,
                # Without a target, Home Assistant looks for a page of its own.
                "link": f'<a href="{ADMIN_URL}" target="_blank">Admin</a>',
            },
        )

    async def async_step_ai_apps(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the MCP address, with a link for Claude, or say what is missing."""
        if user_input is not None:
            return self._async_close()
        placeholders = dict(_AI_APPS)
        # Claude only connects on port 443. The other apps don't say that they do.
        if address := self._external_address(standard_port=True):
            step = "ai_apps"
            query = urlencode(
                {
                    "modal": "add-custom-connector",
                    "connectorName": "Portal",
                    "connectorUrl": f"{address}{PortalMcpView.url}",
                }
            )
            placeholders["claude_url"] = f"https://claude.ai/customize/connectors?{query}"
        elif address := self._external_address(standard_port=False):
            step = "other_port"
        else:
            step = "no_address"
        if address:
            placeholders["server_url"] = f"{address}{PortalMcpView.url}"
        return self.async_show_form(step_id=step, description_placeholders=placeholders)

    async_step_other_port = async_step_ai_apps
    async_step_no_address = async_step_ai_apps
