"""Portal's MCP server, at a Home Assistant address and behind its login.

Portal's own tools know nothing of Home Assistant, so what they show does not
change with it. This adds the tools that make dashboards with live values.
"""

from __future__ import annotations

import json
from http import HTTPStatus
from typing import Any

import aiohttp
import probatio
from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.json import json_dumps
from homeassistant.helpers.llm import LLMContext, ToolInput

from .const import DOMAIN
from .llm import PortalTool, async_get_mcp_tools

# The assistant whose exposed entities these tools may use.
CONVERSATION = "conversation"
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
        body = await request.read()
        message = _parse(body)
        method, params = message.get("method"), message.get("params") or {}
        tools = async_get_mcp_tools(entries[0].runtime_data)
        if method == "tools/call" and (tool := tools.get(str(params.get("name")))):
            return self.json(
                {
                    "jsonrpc": "2.0",
                    "id": message.get("id"),
                    "result": await _async_call(hass, tool, params, self.context(request)),
                }
            )
        # Only on the first page, if Portal ever has more.
        adds_tools = method == "tools/list" and not params.get("cursor")
        headers = {name: request.headers[name] for name in _REQUEST if name in request.headers}
        headers["Authorization"] = f"Bearer {data[CONF_API_KEY]}"
        response: web.StreamResponse | None = None
        try:
            async with async_get_clientsession(hass).post(
                f"{data[CONF_URL]}/mcp",
                data=body,
                headers=headers,
                timeout=_TIMEOUT,
                allow_redirects=False,
            ) as upstream:
                status = upstream.status
                if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                    # It is Home Assistant's key that failed, not the client's.
                    status = HTTPStatus.BAD_GATEWAY
                if adds_tools and status == HTTPStatus.OK:
                    listing = _add_tools(await upstream.read(), tools)
                    return web.Response(body=listing, content_type=upstream.content_type)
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


def _parse(body: bytes) -> dict[str, Any]:
    """Return a message. Portal answers what is not one."""
    try:
        message = json.loads(body)
    except ValueError:
        return {}
    if not isinstance(message, dict) or not isinstance(message.get("params") or {}, dict):
        return {}
    return message


def _describe(tool: PortalTool) -> dict[str, Any]:
    """Return a tool as MCP lists it."""
    schema = probatio.to_openapi(tool.parameters, openapi_version="3.1.0")
    notes = tool.annotations
    return {
        "name": tool.name,
        "title": tool.title,
        "description": tool.description,
        "inputSchema": {
            "type": "object",
            "properties": schema.get("properties", {}),
            "required": schema.get("required", []),
        },
        "annotations": {
            "readOnlyHint": notes.read_only,
            "destructiveHint": notes.destructive,
            "idempotentHint": notes.idempotent,
            "openWorldHint": notes.open_world,
        },
    }


def _add_tools(body: bytes, tools: dict[str, PortalTool]) -> bytes:
    """Add tools to Portal's list, which is JSON or one server-sent event."""
    lines = body.decode().split("\n")  # Not splitlines, which also splits inside JSON.
    for index, line in enumerate(lines):
        start = "data:" if line.startswith("data:") else ""
        try:
            message = json.loads(line.removeprefix(start))
            message["result"]["tools"] += map(_describe, tools.values())
        except (ValueError, KeyError, TypeError):
            continue
        lines[index] = f"{start} {json_dumps(message)}"
        break
    return "\n".join(lines).encode()


async def _async_call(
    hass: HomeAssistant, tool: PortalTool, params: dict[str, Any], context: Context
) -> dict[str, Any]:
    """Run a tool with what is exposed to Assist, as for an assistant in Home Assistant."""
    arguments = params.get("arguments")
    result = await tool.async_call(
        hass,
        ToolInput(tool.name, arguments if isinstance(arguments, dict) else {}),
        LLMContext(DOMAIN, context, hass.config.language, CONVERSATION, None),
    )
    return {
        "content": [{"type": "text", "text": json_dumps(result.data)}],
        "isError": bool(result.error),
    }
