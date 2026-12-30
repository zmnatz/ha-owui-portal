"""Tools that let any LLM agent with "Device control" use Portal screens."""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.llm import (
    LLM_API_ASSIST,
    LLMContext,
    Tool,
    ToolAnnotations,
    ToolInput,
    ToolResult,
)
from homeassistant.util import slugify

from . import pages
from .api import Viewer
from .const import DOMAIN, ENTITIES_LIMIT, MESSAGE_SECONDS
from .dashboards import Dashboard
from .screens import area_name, exposed_entities, find_entities, find_viewer, viewer_place

if TYPE_CHECKING:
    from . import PortalConfigEntry, PortalData

_SCREEN = probatio.Optional(
    "screen",
    description="Screen name or area. Leave out to use the one in the same room.",
)
_NAME = probatio.Required("name", description="Dashboard name")
_TILES = {
    _NAME: cv.string,
    probatio.Required(
        "entities", description="Names or IDs of the entities to show, in order"
    ): probatio.All([cv.string], probatio.Length(min=1, max=24)),
    probatio.Optional("note", description="Text above the tiles"): cv.string,
    probatio.Optional("clock", description="Show the time"): cv.boolean,
}
_PAGE = {
    _NAME: cv.string,
    probatio.Required("html"): cv.string,
    probatio.Required("entities", description="Names or IDs of the entities the page uses"): [
        cv.string
    ],
}
_LIVE_VALUES = (
    "Never write entity values into the HTML. Put "
    '<span data-entity="NAME"></span> where a value belongs, with a NAME from '
    'entities; add data-attribute="temperature" for an attribute. Any element '
    "with data-entity also gets data-state, for CSS such as "
    '[data-state="unlocked"]. For more, call ha.onUpdate(states => ...), where '
    "states[NAME] is {state, text, name, unit, attributes, last_changed} or null. "
    "A calendar also has events: [{start, end, summary, location}], in order, from "
    "this month to the end of the month after next. An all-day event has dates "
    "without a time, and ends on the day after its last. "
    "Weather may have forecast: {daily, hourly}, from today or this hour on, each "
    "[{datetime, condition, temperature, templow, precipitation, "
    "precipitation_probability, wind_speed, humidity}]. "
    "daily has up to 8 days, with temperature as the high and templow as the low; "
    "hourly has the next 24 hours. Either list, and any field but datetime, can be missing. "
    "A to-do list (todo) has items: [{uid, summary, status, due}], with status "
    "needs_action or completed, and can_tick. ha.tick(NAME, uid, true or false) ticks an item "
    "off or back on, if can_tick. That is all a page can change: no adding, renaming or deleting. "
    'For a camera, an empty element with data-camera="NAME" and a size of its own plays the live '
    "video while it can be seen, and stops once it or what is around it has display:none. Video "
    "must not be on all the time, unless the user asks for that. For a doorbell, keep it in a "
    "hidden pop-up, and show that for 30 seconds from each ring. An event or button entity rang "
    "when its state, a time, is another one than before; a binary_sensor when it turns on. The "
    "first update is no ring, and neither is a change to or from unavailable."
)
_LIVE = (
    "Use this instead of set_portal for anything from Home Assistant: its values stay live "
    "without you. set_portal shows them once and they go out of date. "
)
_CHANGES = ToolAnnotations(destructive=True, idempotent=True, open_world=False)


class PortalTool(Tool):
    """A tool that reports problems to the model instead of failing."""

    integration = DOMAIN
    annotations = _CHANGES

    def __init__(self, data: PortalData) -> None:
        """Initialize the tool."""
        self.coordinator = data.coordinator
        self.manager = data.manager

    async def async_call(
        self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext
    ) -> ToolResult:
        """Check the arguments and run the tool."""
        try:
            # Models send null for what they mean to leave out.
            args = self.parameters(
                {k: v for k, v in tool_input.tool_args.items() if v not in (None, "")}
            )
            return ToolResult(data=await self._async_run(hass, args, llm_context))
        except (HomeAssistantError, probatio.Invalid) as err:
            return ToolResult(data={"error": str(err)}, error=True)

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _dashboard(self, name: str) -> Dashboard:
        if dashboard := self.manager.find(name):
            return dashboard
        names = ", ".join(d.name for d in self.manager.dashboards.values()) or "none"
        raise HomeAssistantError(f"No dashboard '{name}'. Saved dashboards: {names}")

    async def _async_save_and_show(
        self,
        hass: HomeAssistant,
        dashboard: Dashboard,
        args: dict[str, Any],
        context: LLMContext,
    ) -> dict[str, Any]:
        if not args.get("screen") and (
            not self.coordinator.data or self.manager.is_on_card(dashboard.name)
        ):
            # Do not guess a screen for what is on a card.
            replaced = await self.manager.async_save(dashboard)
            return {
                "dashboard": dashboard.name,
                "replaced_existing": replaced,
                "note": "Saved. It changes wherever it is showing, also on cards in Home "
                "Assistant. It was not put on another screen.",
            }
        # Find the screen first, so that a wrong name saves nothing.
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        replaced = await self.manager.async_save(dashboard, [viewer.id])
        return await self._async_shown(dashboard, viewer) | {"replaced_existing": replaced}

    async def _async_responds(self, viewer: Viewer) -> bool:
        """Check that a screen is really there, and update its sensor if not."""
        if await self.manager.client.async_responds(viewer.id):
            return True
        await self.coordinator.async_request_refresh()
        return False

    async def _async_shown(self, dashboard: Dashboard, viewer: Viewer) -> dict[str, Any]:
        """Describe what happened, without claiming more than the screen confirmed."""
        result: dict[str, Any] = {
            "dashboard": dashboard.name,
            "screen": viewer_place(self.coordinator, viewer)[0],
            "shown": await self._async_responds(viewer),
        }
        if not result["shown"]:
            result["problem"] = (
                "The screen did not respond, so it is probably off or offline. Tell the "
                "user. The dashboard is saved, and appears when the screen is back. "
                "Trying again now does not help."
            )
        return result


class ListScreensTool(PortalTool):
    """List screens and dashboards."""

    name = f"{DOMAIN}__list_screens"
    title = "List screens"
    description = "Lists the Portal screens, what they show, and the saved dashboards."
    annotations = ToolAnnotations(
        read_only=True, destructive=False, idempotent=True, open_world=False
    )

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        screens = []
        for viewer in self.coordinator.data.values():
            name, area = viewer_place(self.coordinator, viewer)
            showing = self.manager.showing(viewer.id)
            screens.append(
                {
                    "name": name,
                    "area": area_name(hass, area),
                    "connected": viewer.connected,
                    "width": viewer.width,
                    "height": viewer.height,
                    "dashboard": showing.name if showing else None,
                }
            )
        return {
            "screens": screens,
            "saved_dashboards": [d.name for d in self.manager.dashboards.values()],
        }


class MakeDashboardTool(PortalTool):
    """Make a dashboard in the built-in layout."""

    name = f"{DOMAIN}__make_dashboard"
    title = "Make dashboard"
    description = (
        "Makes a dashboard with a large live tile for each entity, saves it and shows "
        "it on a screen. Use this unless the user wants a particular design. The same "
        "name replaces a dashboard, so to change one, send all of its entities again."
    )
    parameters = probatio.Schema({**_TILES, _SCREEN: cv.string})

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = Dashboard(
            name=args["name"],
            entities=find_entities(hass, args["entities"], context.assistant),
            note=args.get("note"),
            clock=args.get("clock", True),
            assistant=context.assistant,
        )
        return await self._async_save_and_show(hass, dashboard, args, context)


class MakePageTool(PortalTool):
    """Make a dashboard from HTML."""

    name = f"{DOMAIN}__make_custom_page"
    title = "Make custom page"
    description = (
        "Makes a dashboard from your own HTML, for a design the tiles cannot do. "
        "Write one complete page with inline CSS, sized in vw, vh and vmin to fill the "
        "screen without scrolling, with text readable from across a room. The same page can "
        "also be on a phone or a small card, so make the layout fit any size and shape. "
        + _LIVE_VALUES
    )
    parameters = probatio.Schema({**_PAGE, _SCREEN: cv.string})

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = Dashboard(
            name=args["name"],
            entities=find_entities(hass, args["entities"], context.assistant),
            html=args["html"],
            assistant=context.assistant,
        )
        return await self._async_save_and_show(hass, dashboard, args, context)


class GetDashboardTool(PortalTool):
    """Read a dashboard."""

    name = f"{DOMAIN}__get_dashboard"
    title = "Get dashboard"
    description = "Reads a saved dashboard. Do this before you change it."
    parameters = probatio.Schema({_NAME: cv.string})
    annotations = ListScreensTool.annotations

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = self._dashboard(args["name"])
        result: dict[str, Any] = {
            "name": dashboard.name,
            "entities": list(dashboard.entities),
        }
        if dashboard.html is not None:
            return result | {"html": dashboard.html}
        return result | {"note": dashboard.note, "clock": dashboard.clock}


class ShowDashboardTool(PortalTool):
    """Show a saved dashboard."""

    name = f"{DOMAIN}__show_dashboard"
    title = "Show dashboard"
    description = "Shows a saved dashboard on a screen."
    parameters = probatio.Schema({_NAME: cv.string, _SCREEN: cv.string})

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = self._dashboard(args["name"])
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        await self.manager.async_show(viewer.id, dashboard.name)
        return await self._async_shown(dashboard, viewer)


class ListEntitiesTool(PortalTool):
    """List entities, for apps that do not know the home."""

    name = f"{DOMAIN}__list_entities"
    title = "List Home Assistant entities"
    description = (
        "Lists the entities in Home Assistant that a dashboard can show, with their state now. "
        "Use it to find what to put in entities. Never write these states into a page."
    )
    parameters = probatio.Schema(
        {
            probatio.Optional("search", description="Part of a name, ID or area"): cv.string,
            probatio.Optional("domain", description="Such as light, sensor or weather"): cv.string,
        }
    )
    annotations = ListScreensTool.annotations

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        entities = exposed_entities(hass, context.assistant, args.get("search"), args.get("domain"))
        result: dict[str, Any] = {"entities": entities[:ENTITIES_LIMIT]}
        if len(entities) > ENTITIES_LIMIT:
            result["note"] = f"These are {ENTITIES_LIMIT} of {len(entities)}. Search for the rest."
        elif not entities:
            result["note"] = "Nothing found. The user chooses what is exposed to Assist."
        return result


class ClearScreenTool(PortalTool):
    """Clear a screen."""

    name = f"{DOMAIN}__clear_screen"
    title = "Clear screen"
    description = "Clears a screen. Saved dashboards are kept."
    parameters = probatio.Schema({_SCREEN: cv.string})

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        await self.manager.async_clear(viewer.id)
        return {"cleared": viewer_place(self.coordinator, viewer)[0]}


class ShowMessageTool(PortalTool):
    """Show a message for a while."""

    name = f"{DOMAIN}__show_message"
    title = "Show message"
    description = "Shows a short message on top of a screen for some seconds."
    parameters = probatio.Schema(
        {
            probatio.Required("message"): cv.string,
            probatio.Optional("seconds"): probatio.All(
                probatio.Coerce(int), probatio.Range(min=1, max=3600)
            ),
            _SCREEN: cv.string,
        }
    )
    annotations = ToolAnnotations(destructive=False, open_world=False)

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        screen = viewer_place(self.coordinator, viewer)[0]
        if not await self._async_responds(viewer):
            raise HomeAssistantError(
                f"{screen} did not respond, so it is probably off or offline. "
                "The message was not shown."
            )
        await self.manager.client.async_overlay(
            viewer.id,
            pages.message_overlay(args["message"]),
            args.get("seconds", MESSAGE_SECONDS),
        )
        return {"shown_on": screen}


TOOLS: tuple[type[PortalTool], ...] = (
    ListScreensTool,
    MakeDashboardTool,
    MakePageTool,
    GetDashboardTool,
    ShowDashboardTool,
    ClearScreenTool,
    ShowMessageTool,
)
CARD_TOOLS = (ListScreensTool, MakeDashboardTool, MakePageTool, GetDashboardTool)


@dataclass(slots=True)
class Turn:
    """One description from the card's editor, while the assistant works on it."""

    draft: str
    width: int
    height: int
    made: str | None = None
    saving: asyncio.Task[None] | None = None
    over: bool = False


# Set while an agent works for the editor. Not every agent hands on the request's
# context to its tools, and the normal tools would change saved dashboards and screens.
TURN: ContextVar[Turn | None] = ContextVar(f"{DOMAIN}_turn", default=None)


class DraftTool(PortalTool):
    """A tool for the card's editor. It changes the editor's draft and nothing else."""

    def __init__(self, data: PortalData, turn: Turn) -> None:
        """Initialize the tool."""
        super().__init__(data)
        self.turn = turn

    def _dashboard(self, name: str) -> Dashboard:
        draft = self.manager.drafts.get(self.turn.draft)
        if draft and slugify(draft.name) == slugify(name):
            return draft
        return super()._dashboard(name)

    async def _async_save_and_show(
        self,
        hass: HomeAssistant,
        dashboard: Dashboard,
        args: dict[str, Any],
        context: LLMContext,
    ) -> dict[str, Any]:
        if self.turn.over:
            raise HomeAssistantError("The user no longer waits for this")
        self.turn.saving = hass.async_create_task(self._async_save(dashboard))
        # Stopping halfway could leave something in Portal that nobody knows about.
        await asyncio.shield(self.turn.saving)
        return {
            "dashboard": dashboard.name,
            "note": "Made. The user sees a preview, and decides whether to use it.",
        }

    async def _async_save(self, dashboard: Dashboard) -> None:
        await self.manager.async_save_draft(self.turn.draft, dashboard)
        self.turn.made = dashboard.name


class LiveDashboardTool(MakeDashboardTool):
    """Make a dashboard from another AI app."""

    title = "Make live Home Assistant dashboard"
    description = _LIVE + MakeDashboardTool.description


class LivePageTool(MakePageTool):
    """Make a dashboard from HTML from another AI app."""

    title = "Make live Home Assistant page"
    description = _LIVE + MakePageTool.description


class DraftDashboardTool(DraftTool, MakeDashboardTool):
    """Make a dashboard for a card in the built-in layout."""

    description = (
        "Makes a dashboard for the card, with a live tile for each entity. Use this unless "
        "the user wants a particular design. To change it, send all of its entities again."
    )
    parameters = probatio.Schema(_TILES)


class DraftPageTool(DraftTool, MakePageTool):
    """Make a dashboard for a card from HTML."""

    description = (
        "Makes a dashboard for the card from your own HTML, for a design the tiles cannot do. "
        "Write one complete page with inline CSS that fills the card without scrolling. Size "
        "it in vw, vh and vmin, because the card can also be wider, narrower or on a phone. "
        "Nothing on a card can be tapped, so can_tick is always false there. " + _LIVE_VALUES
    )
    parameters = probatio.Schema(_PAGE)


class GetDraftTool(DraftTool, GetDashboardTool):
    """Read the draft, or a saved dashboard."""


def _draft_tools(data: PortalData, turn: Turn) -> LLMTools:
    prompt = (
        "The user is in the editor of a card on a Home Assistant dashboard, and describes what "
        f"the card should show. Make it with the {DOMAIN} tools now, without asking first. You "
        "can do nothing else here, such as control devices. The card is about "
        f"{turn.width} by {turn.height} pixels, and is read from close by, on a phone, a "
        "tablet or a computer. Use a compact layout with text of a normal size. Give it a "
        "short name. Then say in one sentence what you made, and what you had to leave out."
    )
    if draft := data.manager.drafts.get(turn.draft):
        prompt += (
            f' The card already has "{draft.name}". If the user wants to change it, read it '
            "first, then make it again under the same name with everything that stays."
        )
    tools = (DraftDashboardTool, DraftPageTool, GetDraftTool)
    return LLMTools(tools=[tool(data, turn) for tool in tools], prompt=prompt)


@callback
def async_get_mcp_tools(data: PortalData) -> dict[str, PortalTool]:
    """Return the tools that Portal's own MCP server lacks, by name."""
    tools = (
        ListEntitiesTool,
        ListScreensTool,
        LiveDashboardTool,
        LivePageTool,
        GetDashboardTool,
        ShowDashboardTool,
    )
    return {tool.name: tool(data) for tool in tools}


@callback
def async_get_tools(hass: HomeAssistant, llm_context: LLMContext, api_id: str) -> LLMTools | None:
    """Return the tools that can be used now. Cards need no screen."""
    if api_id != LLM_API_ASSIST:
        return None
    entries: list[PortalConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        return None
    data = entries[0].runtime_data
    if turn := TURN.get():
        return _draft_tools(data, turn)
    coordinator = data.coordinator
    if not coordinator.data:
        if not data.manager.client.is_admin:
            return None
        return LLMTools(
            tools=[tool(data) for tool in CARD_TOOLS],
            prompt=(
                "There are no Portal screens, but Portal dashboards can be shown on cards in "
                f"Home Assistant. To make or change one, use the {DOMAIN} tools without a screen."
            ),
        )
    names = sorted(viewer_place(coordinator, v)[0] for v in coordinator.data.values())
    return LLMTools(
        tools=[tool(data) for tool in TOOLS],
        prompt=(
            f"Portal screens in the home: {', '.join(names)}. When the user asks to "
            "put, show or change something on a screen, tablet or display with one of "
            f"these names, use the {DOMAIN} tools. Their values stay live on their own."
        ),
    )
