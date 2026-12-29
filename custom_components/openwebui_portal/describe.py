"""Lets the card's editor have an assistant make a dashboard from a description.

The editor opens a draft, which lasts as long as its subscription. Each
description is a turn in one conversation, in which the assistant only gets
tools that read, and tools that change the draft.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import intent, llm
from homeassistant.helpers.chat_session import async_get_chat_session
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration
from homeassistant.util.hass_dict import HassKey

from .api import PortalError, PortalNotFoundError
from .const import DOMAIN, LOGGER
from .dashboards import DashboardExistsError, DashboardManager
from .llm import TURN, Turn

# These need packages that Home Assistant only installs along with conversation.
if TYPE_CHECKING:
    from homeassistant.components.conversation import ChatLog, ConversationEntity

_TEXT = probatio.All(cv.string, probatio.Strip, probatio.Length(min=1, max=10000))
_PIXELS = probatio.All(probatio.Coerce(int), probatio.Range(min=50, max=10000))


@dataclass(slots=True)
class _Draft:
    """A draft that is open in an editor."""

    manager: DashboardManager
    conversation_id: str | None = None
    work: asyncio.Task[str] | None = None

    @callback
    def cancel(self) -> None:
        """Stop the assistant."""
        if self.work:
            self.work.cancel()


_DRAFTS: HassKey[dict[str, _Draft]] = HassKey(f"{DOMAIN}_drafts")


class _DashboardsOnly(llm.API):
    """The Assist API, without anything that acts on the home."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(hass=hass, id=llm.LLM_API_ASSIST, name="Assist")

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        """Return the tools for the draft, and those that only read from the home."""
        assist = await llm.async_get_api(self.hass, llm.LLM_API_ASSIST, llm_context)
        return replace(
            assist,
            api=self,
            tools=[
                tool
                for tool in assist.tools
                if tool.integration == DOMAIN
                or (tool.annotations.read_only and not tool.annotations.open_world)
            ],
        )


@contextmanager
def _limited_tools(chat_log: ChatLog) -> Iterator[None]:
    """Have an agent that takes its tools from this log only get those for dashboards.

    A conversation has no parameter for its tools. But every agent in Home Assistant
    asks the log for them, and this log is ours. All turns of a conversation can share
    one log, so this ends with the turn, and the tools of the turn before are dropped.
    """
    chat_log.llm_api = None
    provide = chat_log.async_provide_llm_data

    async def limited(
        llm_context: llm.LLMContext,
        user_llm_hass_api: str | list[str] | llm.API | None = None,
        user_llm_prompt: str | None = None,
        user_extra_system_prompt: str | None = None,
    ) -> None:
        given = user_llm_hass_api
        if given:
            if llm.LLM_API_ASSIST not in ([given] if isinstance(given, str | llm.API) else given):
                raise HomeAssistantError(
                    'Its settings do not have Assist selected under "Control Home Assistant".'
                )
            given = _DashboardsOnly(chat_log.hass)
        await provide(llm_context, given, user_llm_prompt, user_extra_system_prompt)

    chat_log.async_provide_llm_data = limited
    try:
        yield
    finally:
        del chat_log.async_provide_llm_data


@callback
def _agents(hass: HomeAssistant) -> dict[str, ConversationEntity]:
    if "conversation" not in hass.config.components:
        return {}
    from homeassistant.components.conversation.const import DATA_COMPONENT

    return {entity.entity_id: entity for entity in hass.data[DATA_COMPONENT].entities}


@callback
def _describe_agent(hass: HomeAssistant, agent: ConversationEntity) -> dict[str, Any]:
    """Return what the editor tells about an assistant."""
    from homeassistant.components.conversation import (
        HOME_ASSISTANT_AGENT,
        ConversationEntityFeature,
    )

    state = hass.states.get(agent.entity_id)
    name = state.name if state else agent.entity_id
    platform = agent.platform_data.platform_name
    try:
        integration = async_get_loaded_integration(hass, platform)
    except IntegrationNotLoaded:
        integration = None
    iot_class = integration.iot_class if integration else None
    problem = None
    # Wyoming agents say that they can control the home, but get no tools for it.
    if agent.entity_id == HOME_ASSISTANT_AGENT or platform == "wyoming":
        problem = (
            f"{name} does not use AI, so it cannot make Portals. Pick another assistant. To "
            "add one, such as Google Gemini or Ollama, go to Settings > Devices & services > "
            "Add integration."
        )
    elif not (agent.supported_features or 0) & ConversationEntityFeature.CONTROL:
        problem = (
            f"{name} may not use Home Assistant's tools. In Settings > Voice assistants, "
            'open its settings and select Assist under "Control Home Assistant".'
        )
    return {
        "id": agent.entity_id,
        "name": name,
        "problem": problem,
        # Nothing when it is not known.
        "cloud": iot_class.startswith("cloud") if iot_class else None,
        # Home Assistant's own integrations take their tools from the chat log.
        "limited": bool(integration and integration.is_built_in),
    }


@callback
def _preferred_agent(hass: HomeAssistant) -> str | None:
    """Return the agent of the preferred voice assistant."""
    if "assist_pipeline" not in hass.config.components:
        return None
    from homeassistant.components.assist_pipeline import async_get_pipeline

    try:
        return async_get_pipeline(hass).conversation_engine
    except HomeAssistantError:
        return None


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/assistants"})
@websocket_api.require_admin
@callback
def _ws_assistants(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """List the assistants, with what keeps each from making a dashboard."""
    assistants = [_describe_agent(hass, agent) for agent in _agents(hass).values()]
    assistants.sort(key=lambda item: (item["problem"] is not None, item["name"].casefold()))
    able = [item["id"] for item in assistants if not item["problem"]]
    preferred = _preferred_agent(hass)
    default = preferred if preferred in able else next(iter(able), None)
    connection.send_result(msg["id"], {"assistants": assistants, "default": default})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/draft",
        # The one to change. Without it, the draft starts empty.
        probatio.Optional("dashboard"): cv.string,
    }
)
@websocket_api.require_admin
@callback
def _ws_draft(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Open a draft. It is dropped when this subscription or the connection ends."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_connected", "Portal is not connected.")
        return
    manager: DashboardManager = entries[0].runtime_data.manager
    if not manager.client.is_admin:
        connection.send_error(msg["id"], "limited_key", "Cards need Portal's admin key.")
        return
    try:
        key = manager.async_open_draft(msg.get("dashboard"))
    except PortalNotFoundError as err:
        connection.send_error(msg["id"], "gone", str(err))
        return
    drafts = hass.data.setdefault(_DRAFTS, {})
    draft = drafts[key] = _Draft(manager)

    @callback
    def close() -> None:
        del drafts[key]
        draft.cancel()
        hass.async_create_task(manager.async_drop_draft(key), f"{DOMAIN} drop draft")

    connection.subscriptions[msg["id"]] = close
    connection.send_result(msg["id"])
    connection.send_event(msg["id"], {"draft": key})


def _find_draft(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> _Draft | None:
    draft = hass.data.get(_DRAFTS, {}).get(msg["draft"])
    # After a reload, another manager is in charge.
    if draft and any(
        entry.runtime_data.manager is draft.manager
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
    ):
        return draft
    connection.send_error(
        msg["id"], websocket_api.ERR_NOT_FOUND, "The connection to Portal was restarted."
    )
    return None


async def _async_converse(
    hass: HomeAssistant, draft: _Draft, turn: Turn, agent_id: str, text: str, context: Context
) -> intent.IntentResponse:
    """Have an agent work on a draft. Return its answer."""
    from homeassistant.components import conversation

    # This is a task of its own, so nothing else sees it.
    TURN.set(turn)
    try:
        with (
            async_get_chat_session(hass, draft.conversation_id) as session,
            conversation.async_get_chat_log(hass, session) as chat_log,
            _limited_tools(chat_log),
        ):
            # The agent finds this log by the ID of the conversation.
            result = await conversation.async_converse(
                hass, text, session.conversation_id, context, agent_id=agent_id
            )
        draft.conversation_id = session.conversation_id
        return result.response
    finally:
        turn.over = True


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/draft/ask",
        probatio.Required("draft"): cv.string,
        probatio.Required("agent_id"): cv.string,
        probatio.Required("text"): _TEXT,
        probatio.Required("width"): _PIXELS,
        probatio.Required("height"): _PIXELS,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _ws_ask(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Have an assistant make or change a draft. Answers when it is done."""

    def fail(code: str, message: str) -> None:
        connection.send_error(msg["id"], code, message)

    if (draft := _find_draft(hass, connection, msg)) is None:
        return
    if (agent := _agents(hass).get(msg["agent_id"])) is None:
        return fail("unsuitable", "This assistant is no longer there. Pick another.")
    about = _describe_agent(hass, agent)
    if about["problem"]:
        return fail("unsuitable", about["problem"])
    if draft.work and not draft.work.done():
        return fail("busy", "The assistant is still working on this.")

    turn = Turn(msg["draft"], msg["width"], msg["height"])
    draft.work = hass.async_create_background_task(
        _async_converse(
            hass, draft, turn, msg["agent_id"], msg["text"], connection.context(msg)
        ),
        f"{DOMAIN} describe",
    )
    await asyncio.wait([draft.work])
    if turn.saving:
        await asyncio.wait([turn.saving])
    if turn.made and (draft.work.cancelled() or draft.work.exception()):
        # It was only still talking about it.
        connection.send_result(msg["id"], {"name": turn.made, "answer": ""})
        return None
    if draft.work.cancelled():
        return fail("cancelled", "Cancelled")
    if err := draft.work.exception():
        LOGGER.error("%s failed to make a dashboard", msg["agent_id"], exc_info=err)
        return fail("failed", f"{about['name']} failed. Home Assistant's log says more.")
    response = draft.work.result()
    answer = response.speech.get("plain", {}).get("speech") or ""
    if turn.made:
        connection.send_result(msg["id"], {"name": turn.made, "answer": answer})
    elif response.response_type is intent.IntentResponseType.ERROR:
        fail("failed", f"{about['name']} could not do this. {answer}")
    else:
        said = f" It says: {answer}" if answer else ""
        fail("no_dashboard", f"{about['name']} did not make a Portal.{said}")


@websocket_api.websocket_command(
    {probatio.Required("type"): f"{DOMAIN}/draft/cancel", probatio.Required("draft"): cv.string}
)
@websocket_api.require_admin
@callback
def _ws_cancel(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stop the assistant. What it already made stays in the draft."""
    if draft := _find_draft(hass, connection, msg):
        draft.cancel()
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/draft/keep",
        probatio.Required("draft"): cv.string,
        probatio.Required("name"): _TEXT,
        probatio.Optional("replace", default=False): cv.boolean,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _ws_keep(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save a draft as a dashboard."""
    if (draft := _find_draft(hass, connection, msg)) is None:
        return
    try:
        await draft.manager.async_keep_draft(msg["draft"], msg["name"], msg["replace"])
    except DashboardExistsError as err:
        connection.send_error(msg["id"], "exists", str(err))
    except PortalError as err:
        connection.send_error(msg["id"], "failed", str(err))
    else:
        connection.send_result(msg["id"], {"dashboard": msg["name"]})


@callback
def async_setup_describe(hass: HomeAssistant) -> None:
    """Register what the card's editor talks to."""
    commands: tuple[Callable[..., Any], ...] = (
        _ws_assistants,
        _ws_draft,
        _ws_ask,
        _ws_cancel,
        _ws_keep,
    )
    for command in commands:
        websocket_api.async_register_command(hass, command)
