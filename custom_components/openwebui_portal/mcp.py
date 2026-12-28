"""Portal's MCP server, at a Home Assistant address and behind its login."""

from __future__ import annotations

from http import HTTPStatus

import aiohttp
from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN

# Portal lets a tool wait up to two minutes for an answer from a screen.
_TIMEOUT = aiohttp.ClientTimeout(total=150, connect=10)
_REQUEST = ("Accept", "Content-Type", "Mcp-Protocol-Version", "Mcp-Session-Id")
_RESPONSE = ("Cache-Control", "Content-Type", "Mcp-Session-Id")


class PortalMcpView(HomeAssistantView):
    """Pass MCP requests on to Portal, with the key Home Assistant has.

    That key may manage all of Portal, so this is for administrators only.
    Portal's MCP server is stateless, so there is no stream to open with GET.
    """

    name = f"api:{DOMAIN}:mcp"
    url = f"/api/{DOMAIN}/mcp"

    async def post(self, request: web.Request) -> web.StreamResponse:
        """Pass on one message, and stream the answer."""
        if not request["hass_user"].is_admin:
            raise Unauthorized
        hass = request.app[KEY_HASS]
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return self.json_message("Portal is not connected", HTTPStatus.SERVICE_UNAVAILABLE)
        data = entries[0].data
        headers = {name: request.headers[name] for name in _REQUEST if name in request.headers}
        headers["Authorization"] = f"Bearer {data[CONF_API_KEY]}"
        response: web.StreamResponse | None = None
        try:
            async with async_get_clientsession(hass).post(
                f"{data[CONF_URL]}/mcp",
                data=await request.read(),
                headers=headers,
                timeout=_TIMEOUT,
                allow_redirects=False,
            ) as upstream:
                status = upstream.status
                if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                    # It is Home Assistant's key that failed, not the client's.
                    status = HTTPStatus.BAD_GATEWAY
                response = web.StreamResponse(status=status)
                for name in _RESPONSE:
                    if name in upstream.headers:
                        response.headers[name] = upstream.headers[name]
                await response.prepare(request)
                async for chunk in upstream.content.iter_any():
                    await response.write(chunk)
                await response.write_eof()
                return response
        except (aiohttp.ClientError, TimeoutError):
            if response is not None and response.prepared:
                raise
            return self.json_message("Cannot reach Portal", HTTPStatus.BAD_GATEWAY)
