"""Describing a dashboard in the card's editor, with a fake agent in place of a model."""

import asyncio

import pytest
from homeassistant.components import conversation
from homeassistant.components.conversation import chat_log
from homeassistant.components.conversation.const import DATA_COMPONENT
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context
from homeassistant.helpers import intent, llm
from homeassistant.setup import async_setup_component

from .conftest import DOMAIN, content
from .test_assist import add_state, tools  # noqa: F401
from .test_calendars import family, stores  # noqa: F401
from .test_cards import card, own_address, paired, save  # noqa: F401

AGENT = "conversation.fake"


class Agent(conversation.ConversationEntity):
    """An agent that does what `script` says, the way the ones in Home Assistant do."""

    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL
    supported_languages = "*"
    apis = ["assist"]
    name = "Fake"

    def __init__(self, entity_id=AGENT):
        self.entity_id = entity_id
        self.heard = []

    async def _async_handle_message(self, user_input, chat_log):
        self.heard.append([item.content for item in chat_log.content if item.role == "user"])
        try:
            await chat_log.async_provide_llm_data(user_input.as_llm_context("fake"), self.apis)
        except conversation.ConverseError as err:
            return err.as_conversation_result()
        self.prompt = chat_log.content[0].content
        self.tools = {tool.name.partition("__")[2]: tool for tool in chat_log.llm_api.tools}

        async def call(tool, **args):
            request = llm.ToolInput(f"{DOMAIN}__{tool}", args)
            message = conversation.AssistantContent(user_input.agent_id, tool_calls=[request])
            [result] = [r async for r in chat_log.async_add_assistant_content(message)]
            return content(result.result)

        answer = await self.script(call) or "Done"
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(user_input.agent_id, answer)
        )
        return conversation.async_get_result_from_chat_log(user_input, chat_log)


@pytest.fixture
async def agent(hass, portal, setup):
    """Set up the integration without any screen, and add the agent."""
    await setup()
    assert await async_setup_component(hass, "conversation", {})
    result = Agent()
    await hass.data[DATA_COMPONENT].async_add_entities([result])
    add_state(hass, "lock.front", "locked", "Front Lock")
    add_state(hass, "lock.safe", "locked", "Safe", exposed=False)
    return result


class Editor:
    """The card's editor."""

    def __init__(self, client):
        self.client = client

    async def send(self, command, **data):
        await self.client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})

    async def receive(self):
        async with asyncio.timeout(5):
            return await self.client.receive_json()

    async def call(self, command, **data):
        await self.send(command, **data)
        return await self.receive()

    async def open(self, **data):
        answer = await self.call("draft", **data)
        assert answer["success"], answer
        self.subscription = answer["id"]
        self.draft = (await self.receive())["event"]["draft"]
        return self

    async def ask(self, text, agent_id=AGENT):
        return await self.call(
            "draft/ask", draft=self.draft, agent_id=agent_id, text=text, width=480, height=376
        )

    async def keep(self, name, **data):
        return await self.call("draft/keep", draft=self.draft, name=name, **data)

    async def discard(self):
        await self.client.send_json_auto_id(
            {"type": "unsubscribe_events", "subscription": self.subscription}
        )
        assert (await self.receive())["success"]


@pytest.fixture
async def editor(hass, agent, hass_ws_client):
    return await Editor(await hass_ws_client(hass)).open()


def manager(hass):
    return hass.config_entries.async_entries(DOMAIN)[0].runtime_data.manager


def makes(name="Doors", **data):
    """Return a script that makes a dashboard."""

    async def script(call):
        result = await call("make_dashboard", name=name, entities=["Front Lock"], **data)
        assert "error" not in result, result

    return script


async def test_describe_preview_and_use(hass, portal, agent, editor, card):  # noqa: F811
    agent.script = makes()
    answer = await editor.ask("The front lock")
    assert answer["result"] == {"name": "Doors", "answer": "Done"}
    assert agent.heard == [["The front lock"]]
    assert "480" in agent.prompt and "376" in agent.prompt

    # The preview is live, in the card's own frame. Nothing is saved yet.
    shown = await card(editor.draft)
    status = await shown()
    assert status["status"] == "ready", status
    [viewer] = (await paired(portal)).values()
    assert (await portal.data(viewer))["states"]["Front Lock"]["state"] == "locked"
    hass.states.async_set("lock.front", "unlocked", {"friendly_name": "Front Lock"})
    await portal.values(viewer, lambda s: s["Front Lock"]["state"] == "unlocked")
    assert not manager(hass).dashboards
    listing = await editor.call("dashboards")
    assert listing["result"]["dashboards"] == []

    answer = await editor.keep("Front door")
    assert answer["result"] == {"dashboard": "Front door"}
    assert await shown() == {"status": "not_found"}
    assert (await (await card("Front door"))())["status"] == "ready"
    assert list(await paired(portal)) == ["Card: Front door"]
    # The assistant it was made with still limits it.
    assert manager(hass).find("Front door").assistant == "conversation"


async def test_change_it_in_the_same_conversation(hass, portal, agent, editor, card):  # noqa: F811
    await save(hass, "Doors", note="Somebody else's")
    agent.script = makes(note="Small")
    await editor.ask("The front lock")
    await (await card(editor.draft))()

    async def change(call):
        # The draft, and not the saved dashboard with the same name.
        assert (await call("get_dashboard", name="Doors"))["note"] == "Small"
        await makes(note="Bigger")(call)

    agent.script = change
    assert "result" in await editor.ask("Make it bigger")
    assert agent.heard[-1] == ["The front lock", "Make it bigger"]
    assert "Doors" in agent.prompt
    [viewer] = (await paired(portal)).values()
    assert "Bigger" in (await portal.screen(viewer))["content"]
    assert manager(hass).find("Doors").note == "Somebody else's"


async def test_turns_that_share_a_log(hass, agent, editor, monkeypatch):
    """Since 2026.12, a conversation keeps its log, with the tools of the last turn."""
    provide = chat_log.ChatLog.async_provide_llm_data

    async def keep_tools(self, *args):
        if self.llm_api is None:
            await provide(self, *args)

    monkeypatch.setattr(chat_log.ChatLog, "async_provide_llm_data", keep_tools)
    monkeypatch.setattr(chat_log, "replace", lambda log, **_: log, raising=False)
    agent.script = makes(note="Small")
    assert "result" in await editor.ask("The front lock")
    agent.script = makes(note="Bigger")
    for text in ("Make it bigger", "Even bigger"):
        answer = await editor.ask(text)
        assert "result" in answer, answer
    assert manager(hass).drafts[editor.draft].note == "Bigger"


async def test_change_a_saved_dashboard(hass, agent, hass_ws_client, card):  # noqa: F811
    await save(hass, "Doors", note="Old")
    editor = await Editor(await hass_ws_client(hass)).open(dashboard="Doors")

    async def change(call):
        assert (await call("get_dashboard", name="Doors"))["note"] == "Old"
        await makes(note="New")(call)

    agent.script = change
    assert (await editor.ask("Another note"))["result"]["name"] == "Doors"
    assert "Doors" in agent.prompt
    assert manager(hass).find("Doors").note == "Old"
    assert (await editor.keep("Doors", replace=True))["success"]
    assert manager(hass).find("Doors").note == "New"

    # Leaving without saving changes nothing.
    again = await Editor(editor.client).open(dashboard="Doors")
    await again.discard()
    await hass.async_block_till_done()
    assert manager(hass).find("Doors").note == "New" and not manager(hass).drafts
    error = (await editor.call("draft", dashboard="Gone"))["error"]
    assert error["code"] == "gone" and "Gone" in error["message"]


async def test_replaces_only_after_a_yes(hass, agent, editor):
    await save(hass, "Doors", note="Old")
    agent.script = makes(note="New")
    await editor.ask("The front lock")
    answer = await editor.keep("doors")
    assert answer["error"]["code"] == "exists" and "Doors" in answer["error"]["message"]
    assert manager(hass).find("Doors").note == "Old"
    assert (await editor.keep("Doors", replace=True))["success"]
    assert manager(hass).find("Doors").note == "New"


async def test_screens_are_left_alone(hass, portal, agent, editor):
    kitchen = await portal.connect("Kitchen")
    await manager(hass).coordinator.async_refresh()
    await save(hass, "Doors")

    async def script(call):
        # Without tools or an argument for screens.
        assert set(agent.tools) >= {"make_dashboard", "make_custom_page", "get_dashboard"}
        assert not {"show_dashboard", "clear_screen", "show_message"} & set(agent.tools)
        result = await call(
            "make_dashboard", name="Doors", entities=["Front Lock"], screen="Kitchen"
        )
        assert "error" in result
        await makes()(call)

    agent.script = script
    assert "result" in await editor.ask("The front lock on the kitchen screen")
    assert (await editor.keep("New one"))["success"]
    assert (await portal.screen(kitchen))["content"] is None


async def test_it_only_gets_tools_for_dashboards(hass, agent, editor):
    assert await async_setup_component(hass, "intent", {})
    add_state(hass, "light.kitchen", "on", "Kitchen")
    agent.script = makes()
    await editor.ask("Unlock the front door")
    assert not [name for name in agent.tools if name.startswith("Hass") and "Turn" in name]
    assert "GetLiveContext" in agent.tools
    # Others still have them, also right after.
    context = llm.LLMContext("test", None, "en", "conversation", None)
    api = await llm.async_get_api(hass, "assist", context)
    names = {tool.name for tool in api.tools}
    assert "intent__HassTurnOn" in names and f"{DOMAIN}__list_screens" in names


@pytest.mark.parametrize("context", ["same", "none", "new"])
async def test_an_agent_that_gets_its_own_tools(hass, portal, agent, editor, context):
    """It may do anything with the home, but our tools still only change the draft."""
    kitchen = await portal.connect("Kitchen")
    await manager(hass).coordinator.async_refresh()

    async def handle(user_input, chat_log):
        llm_context = user_input.as_llm_context("fake")
        if context != "same":
            llm_context.context = Context() if context == "new" else None
        api = await llm.async_get_api(hass, "assist", llm_context)
        assert not [tool for tool in api.tools if "screen" in tool.name]
        html = '<b data-entity="Front Lock"></b>'
        args = {"name": "Mine", "entities": ["Front Lock"], "html": html}
        result = await api.async_call_tool(llm.ToolInput(f"{DOMAIN}__make_custom_page", args))
        assert not result.error, result
        response = intent.IntentResponse(language="en")
        response.async_set_speech("Done")
        return conversation.ConversationResult(response, chat_log.conversation_id)

    agent._async_handle_message = handle
    assert (await editor.ask("The front lock"))["result"]["name"] == "Mine"
    assert (await portal.screen(kitchen))["content"] is None and not manager(hass).dashboards


async def test_only_exposed_entities(hass, agent, editor):
    async def script(call):
        result = await call("make_dashboard", name="Doors", entities=["Safe"])
        assert "exposed" in result["error"]
        return "The safe is not exposed to me."

    agent.script = script
    error = (await editor.ask("The safe"))["error"]
    assert error["code"] == "no_dashboard" and "The safe is not exposed to me." in error["message"]


async def test_nothing_is_left_after_discard(
    hass, portal, family, agent, editor, card  # noqa: F811
):
    await save(hass, "Week", entities=["calendar.family"])
    await (await card("Week"))()
    before = await stores(portal), await paired(portal)
    async_expose_entity(hass, "conversation", "calendar.family", True)

    async def script(call):
        result = await call("make_dashboard", name="Week", entities=["Family"])
        assert "error" not in result, result

    agent.script = script
    await editor.ask("The calendar")
    assert (await (await card(editor.draft))())["status"] == "ready"
    assert len(await stores(portal)) == 2 and len(await paired(portal)) == 2
    await editor.discard()
    await hass.async_block_till_done()
    assert (await stores(portal), await paired(portal)) == before
    assert list(manager(hass).dashboards) == ["week"] and not manager(hass).drafts
    assert (await editor.ask("Again"))["error"]["code"] == "not_found"


async def test_nothing_is_left_after_closing_the_browser(
    hass, portal, agent, editor, card  # noqa: F811
):
    agent.script = makes()
    await editor.ask("The front lock")
    await (await card(editor.draft))()
    await editor.client.close()
    await hass.async_block_till_done()
    assert await paired(portal) == {} and not manager(hass).drafts


async def test_nothing_is_left_after_a_restart(
    hass, portal, agent, editor, card, hass_ws_client  # noqa: F811
):
    agent.script = makes()
    await editor.ask("The front lock")
    await (await card(editor.draft))()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await paired(portal) == {}
    assert (await editor.ask("Again"))["error"]["code"] == "not_found"
    await editor.discard()
    await hass.async_block_till_done()


async def test_cancel(hass, agent, editor):
    started, stopped = asyncio.Event(), asyncio.Event()

    async def script(call):
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            stopped.set()

    agent.script = script
    await editor.send(
        "draft/ask", draft=editor.draft, agent_id=AGENT, text="Slow", width=480, height=376
    )
    async with asyncio.timeout(5):
        await started.wait()
    await editor.send("draft/cancel", draft=editor.draft)
    answers = [await editor.receive(), await editor.receive()]
    assert sorted(a["success"] for a in answers) == [False, True]
    assert next(a for a in answers if not a["success"])["error"]["code"] == "cancelled"
    assert stopped.is_set()

    # It can go on after that.
    agent.script = makes()
    assert "result" in await editor.ask("The front lock")


async def test_what_was_made_is_shown_whatever_happens_next(hass, agent, editor):
    made = asyncio.Event()

    async def fails(call):
        await makes()(call)
        raise ValueError("While it says what it did")

    agent.script = fails
    assert (await editor.ask("The front lock"))["result"] == {"name": "Doors", "answer": ""}

    async def talks(call):
        await makes(note="New")(call)
        made.set()
        await asyncio.sleep(60)

    agent.script = talks
    await editor.send(
        "draft/ask", draft=editor.draft, agent_id=AGENT, text="Slow", width=480, height=376
    )
    async with asyncio.timeout(5):
        await made.wait()
    await editor.send("draft/cancel", draft=editor.draft)
    answers = [await editor.receive(), await editor.receive()]
    assert {"name": "Doors", "answer": ""} in [answer["result"] for answer in answers]


async def test_a_late_tool_call_brings_nothing_back(hass, agent, editor):
    started, results = asyncio.Event(), []

    async def script(call):
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            results.append(await call("make_dashboard", name="Doors", entities=["Front Lock"]))

    agent.script = script
    await editor.send(
        "draft/ask", draft=editor.draft, agent_id=AGENT, text="Slow", width=480, height=376
    )
    async with asyncio.timeout(5):
        await started.wait()
    await editor.client.close()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "error" in results[0] and not manager(hass).drafts


async def test_the_agent_fails(hass, agent, editor, caplog):
    async def script(call):
        raise ValueError("secret detail")

    agent.script = script
    error = (await editor.ask("The front lock"))["error"]
    assert error["code"] == "failed" and "secret detail" not in error["message"]
    assert "secret detail" in caplog.text
    caplog.clear()

    async def no_credit(call):
        raise intent.IntentError("No credit left")

    agent.script = no_credit
    error = (await editor.ask("The front lock"))["error"]
    assert error["code"] == "failed" and "No credit left" in error["message"]


async def test_says_which_assistants_can_do_it(hass, agent, editor):
    lame = Agent("conversation.lame")
    lame.name = "Lame"
    lame._attr_supported_features = conversation.ConversationEntityFeature(0)
    await hass.data[DATA_COMPONENT].async_add_entities([lame])
    agent.platform.platform_data.platform_name = "fake"
    result = (await editor.call("assistants"))["result"]
    assert result["default"] == AGENT
    listed = {item["id"]: item for item in result["assistants"]}
    assert listed[AGENT]["problem"] is None and listed[AGENT]["name"] == "Fake"
    # This one is not part of Home Assistant, so it may ignore the limit.
    assert listed[AGENT]["limited"] is False
    assert "Control Home Assistant" in listed["conversation.lame"]["problem"]
    assert "does not use AI" in listed["conversation.home_assistant"]["problem"]

    for agent_id in ("conversation.lame", "conversation.home_assistant", "conversation.gone"):
        error = (await editor.ask("Unlock the front door", agent_id))["error"]
        assert error["code"] == "unsuitable"
    assert not lame.heard

    # It controls Home Assistant, but not through Assist.
    agent.apis = ["other"]
    error = (await editor.ask("The front lock"))["error"]
    assert "Assist" in error["message"]


async def test_only_administrators(hass, agent, hass_ws_client, hass_read_only_access_token):
    client = Editor(await hass_ws_client(hass, hass_read_only_access_token))
    for command, data in {
        "assistants": {},
        "draft": {},
        "draft/ask": {"draft": "x", "agent_id": "x", "text": "x", "width": 99, "height": 99},
        "draft/cancel": {"draft": "x"},
        "draft/keep": {"draft": "x", "name": "x"},
    }.items():
        assert (await client.call(command, **data))["error"]["code"] == "unauthorized"


async def test_limited_key(hass, agent, hass_ws_client):
    manager(hass).client._admin = False
    editor = Editor(await hass_ws_client(hass))
    assert (await editor.call("draft"))["error"]["code"] == "limited_key"
