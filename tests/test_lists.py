"""To-do lists, which screens show and tick."""

import asyncio
import re
from datetime import timedelta

import aiohttp
import pytest
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.components.todo.const import DATA_COMPONENT
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.openwebui_portal.api import PortalError
from custom_components.openwebui_portal.calendars import store_name

from .conftest import serve
from .test_assist import tools  # noqa: F401
from .test_cards import card, own_address  # noqa: F401
from .test_setup import make

DONE, OPEN = TodoItemStatus.COMPLETED, TodoItemStatus.NEEDS_ACTION


class Shopping(TodoListEntity):
    _attr_name = "Shopping"
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, name="shopping"):
        self.entity_id = f"todo.{name}"
        self._attr_todo_items = [
            TodoItem(uid="1", summary="Milk", status=OPEN, description="private"),
            TodoItem(uid="2", summary="Eggs", status=DONE),
        ]
        self.updates = []

    async def async_update_todo_item(self, item):
        self.updates.append((item.uid, item.summary, item.status))
        self.change([item if old.uid == item.uid else old for old in self.todo_items])

    def change(self, items):
        self._attr_todo_items = items
        self.__dict__.pop("todo_items", None)
        self.async_write_ha_state()

    def statuses(self):
        return {item.uid: item.status for item in self.todo_items}


@pytest.fixture
async def lists(hass, portal):
    for store in await portal.call("GET", "/stores") if await has_stores(portal) else []:
        await portal.call("DELETE", f"/admin/stores/{store['id']}")
    assert await async_setup_component(hass, "todo", {})
    entities = [Shopping(), Shopping("other")]
    await hass.data[DATA_COMPONENT].async_add_entities(entities)
    return entities


async def has_stores(portal):
    return "data" not in await portal.call("GET", "/portal")


@pytest.fixture
async def stores(portal):
    if not await has_stores(portal):
        pytest.skip("Portal 0.4 has no stores")


EVENTS, TICKS = "Home Assistant: House", "Home Assistant: House (ticks)"


async def names(portal):
    """Return the store IDs by name, without what tells Home Assistants apart."""
    stores = await portal.call("GET", "/stores")
    return {re.sub(r" [0-9a-f]{8}(?= \(ticks\)$|$)", "", item["name"]): item["id"] for item in stores}


async def store(portal, name=EVENTS):
    return await portal.call("GET", f"/stores/{(await names(portal))[name]}")


async def tick(portal, data):
    """Write to the store for ticks, as a page can."""
    await portal.call("PATCH", f"/stores/{(await names(portal))[TICKS]}", data)
    async with asyncio.timeout(5):
        while await store(portal, "Home Assistant: House (ticks)"):
            await asyncio.sleep(0.05)
    await asyncio.sleep(0.3)


async def push(hass):
    for seconds in (61, 65):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
        await hass.async_block_till_done(wait_background_tasks=True)


def statuses(data):
    return {c["id"]: {i["uid"]: i["status"] for i in c["items"]} for c in data["lists"]}


async def test_changes_go_both_ways(hass, portal, setup, lists, stores):
    shopping = lists[0]
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    [shown] = (await store(portal))["lists"]
    assert shown["tick"] and shown["items"] == [
        {"uid": "1", "summary": "Milk", "status": "needs_action"},
        {"uid": "2", "summary": "Eggs", "status": "completed"},
    ]

    await tick(portal, {"todo.shopping": {"1": "completed"}})
    assert shopping.statuses() == {"1": DONE, "2": DONE}
    await push(hass)
    assert statuses(await store(portal)) == {"todo.shopping": {"1": "completed", "2": "completed"}}

    await tick(portal, {"todo.shopping": {"2": "needs_action"}})
    assert shopping.statuses() == {"1": DONE, "2": OPEN}

    # A rename does not change the state of the list, and still reaches the screen.
    shopping.change([TodoItem(uid="1", summary="Oat milk", status=DONE)])
    await push(hass)
    assert (await store(portal))["lists"][0]["items"][0]["summary"] == "Oat milk"


@pytest.mark.parametrize(
    "written",
    [
        {"todo.shopping": {"1": "deleted"}},
        {"todo.shopping": {"1": {"status": "completed", "rename": "Beer"}}},
        {"todo.shopping": {"1": ["completed"]}},
        {"todo.shopping": {"3": "completed", "Milk": "completed"}},
        {"todo.shopping": "completed"},
        {"todo.other": {"1": "completed"}},  # Not on this dashboard.
        {"lock.front": {"1": "completed"}},
        {"rename": "Beer"},
    ],
)
async def test_other_writes_change_nothing(hass, portal, setup, lists, stores, written):
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    await tick(portal, written)
    for entity in lists:
        assert entity.updates == []
        assert entity.statuses() == {"1": OPEN, "2": DONE}
        assert [item.summary for item in entity.todo_items] == ["Milk", "Eggs"]


async def test_only_lists_the_assistant_may_see(hass, portal, setup, lists, stores, tools):  # noqa: F811
    await portal.connect("Kitchen")
    await setup()
    async_expose_entity(hass, "conversation", "todo.shopping", True)
    error, result = await tools("make_dashboard", name="House", entities=["todo.shopping"])
    assert not error, result
    async_expose_entity(hass, "conversation", "todo.shopping", False)
    await tick(portal, {"todo.shopping": {"1": "completed"}})
    assert lists[0].updates == []
    await push(hass)
    assert (await store(portal))["lists"] == [{"id": "todo.shopping", "tick": False, "items": []}]


async def test_a_list_that_cannot_be_changed(hass, portal, setup, lists, stores):
    lists[0]._attr_supported_features = TodoListEntityFeature(0)
    lists[0].async_write_ha_state()
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    assert not (await store(portal))["lists"][0]["tick"]
    assert list(await names(portal)) == [EVENTS]


async def test_old_ticks_are_not_acted_on(hass, portal, setup, lists, stores):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    assert await hass.config_entries.async_unload(entry.entry_id)
    await portal.call(
        "PATCH", f"/stores/{(await names(portal))[TICKS]}", {"todo.shopping": {"1": "completed"}}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await push(hass)
    assert await store(portal, "Home Assistant: House (ticks)") == {}
    assert lists[0].updates == []


async def test_stores_go_with_the_dashboard(hass, portal, setup, lists, stores):
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    assert len(await portal.call("GET", "/stores")) == 2
    await hass.services.async_call("openwebui_portal", "delete_dashboard", {"name": "House"}, blocking=True)
    assert await portal.call("GET", "/stores") == []


async def test_without_stores_a_list_can_be_read(hass, portal, setup, lists):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    await setup(key["key"])
    await make(hass, viewer, "House", entities=["todo.shopping"])
    item = (await portal.data(viewer))["states"]["todo.shopping"]
    assert [entry["summary"] for entry in item["items"]] == ["Milk", "Eggs"]


async def test_a_portal_without_approval_of_screens(hass, lists, stores, setup, portal, tmp_path):
    with serve(tmp_path, approval=False) as url:
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            portal.url, home = url, portal.url
            try:
                async with session.get(f"{url}/events?viewer=true&register=true") as stream:
                    assert stream.status == 200
                    client = None
                    while not client:
                        line = (await stream.content.readline()).decode()
                        client = line[3:].strip() if line.startswith("id:") else None
                    size = {"width": 960, "height": 600, "theme": "dark", "name": "Kitchen"}
                    async with session.post(f"{url}/viewers/{client}", json=size) as response:
                        assert response.status < 300, await response.text()
                    entry = await setup()
                    [viewer] = [item["id"] for item in (await portal.call("GET", "/portal"))["viewers"]]
                    await make(hass, viewer, "House", entities=["todo.shopping"])
                    for _ in range(2):
                        item = (await portal.data(viewer))["states"]["todo.shopping"]
                        assert [entry["summary"] for entry in item["items"]] == ["Milk", "Eggs"]
                        await push(hass)
                    # Portal does not stop while a request waits for ticks.
                    assert await hass.config_entries.async_unload(entry.entry_id)
            finally:
                portal.url = home


async def test_a_card_cannot_tick(hass, portal, setup, lists, stores, card):  # noqa: F811
    await setup()
    await hass.services.async_call(
        "openwebui_portal", "make_dashboard", {"name": "House", "entities": ["todo.shopping"]}, blocking=True
    )
    shown = await card("House")
    await shown()
    await push(hass)
    assert statuses(await store(portal)) == {"todo.shopping": {"1": "needs_action", "2": "completed"}}
    assert list(await names(portal)) == [EVENTS]


async def test_a_list_that_is_gone_for_a_while(hass, portal, setup, lists, stores):
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    pages = len(await portal.call("GET", "/portal/history", viewer=viewer))
    for available in (False, True):
        lists[0]._attr_available = available
        lists[0].async_write_ha_state()
        await push(hass)
        assert (await store(portal))["lists"][0]["tick"] is available
    assert len(await portal.call("GET", "/portal/history", viewer=viewer)) == pages
    await tick(portal, {"todo.shopping": {"1": "completed"}})
    assert lists[0].statuses() == {"1": DONE, "2": DONE}


async def test_a_change_of_mind_before_the_list_is_refreshed(hass, portal, setup, lists, stores):
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    lists[0].change = lambda items: None  # As a cloud list that has yet to answer.
    await tick(portal, {"todo.shopping": {"1": "completed"}})
    await tick(portal, {"todo.shopping": {"1": "needs_action"}})
    assert [status for _, _, status in lists[0].updates] == [DONE, OPEN]


async def test_an_item_past_the_limit_can_be_unticked(hass, portal, setup, lists, stores):
    done = TodoItem(uid="done", summary="Eggs", status=DONE)
    lists[0].change([TodoItem(uid=str(i), summary=str(i), status=OPEN) for i in range(100)] + [done])
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    assert len((await store(portal))["lists"][0]["items"]) == 100
    await tick(portal, {"todo.shopping": {"done": "needs_action"}})
    assert lists[0].updates == [("done", "Eggs", OPEN)]


async def test_ticks_finish_after_the_screen_shows_something_else(hass, portal, setup, lists, stores):
    update, started, go_on = lists[0].async_update_todo_item, asyncio.Event(), asyncio.Event()

    async def slow(item):
        started.set()
        await go_on.wait()
        await update(item)

    lists[0].async_update_todo_item = slow
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    await tick(portal, {"todo.shopping": {"1": "completed", "2": "needs_action"}})
    await started.wait()
    await make(hass, viewer, "Doors", entities=["todo.other"])
    go_on.set()
    await hass.async_block_till_done()
    assert lists[0].statuses() == {"1": DONE, "2": OPEN}


async def test_long_names_do_not_share_a_store(hass, portal, setup, lists, stores):
    viewers = [await portal.connect(name) for name in ("Kitchen", "Hall")]
    await setup()
    for viewer, end in zip(viewers, ("up", "down"), strict=True):
        await make(hass, viewer, f"Everything that is on the shopping list {end}", entities=["todo.shopping"])
    stores = [s["name"] for s in await portal.call("GET", "/stores")]
    assert len([name for name in stores if name.endswith("(ticks)")]) == 2


async def test_two_home_assistants_do_not_share_a_store(hass, portal, setup, lists, stores):
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    other = [store_name("another", "house", "House", suffix) for suffix in ("", " (ticks)")]
    theirs = [(await portal.call("POST", "/stores", {"name": name, "data": {}}))["id"] for name in other]
    assert len(set(theirs)) == 2 and len(await portal.call("GET", "/stores")) == 4


async def test_a_ticked_item_stays_on_a_long_list(hass, portal, setup, lists, stores):
    shopping = lists[0]
    shopping.change([TodoItem(uid=str(i), summary=str(i), status=OPEN) for i in range(105)])
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    await tick(portal, {"todo.shopping": {"3": "completed"}})
    await push(hass)
    shown = statuses(await store(portal))["todo.shopping"]
    assert len(shown) == 100 and shown["3"] == "completed"
    await tick(portal, {"todo.shopping": {"3": "needs_action"}})
    assert shopping.statuses()["3"] == OPEN


@pytest.mark.parametrize("applied", [True, False])
async def test_ticks_survive_an_unclear_answer(hass, portal, setup, lists, stores, applied):
    """Portal can have emptied the store, or not, when the answer does not arrive."""
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    await make(hass, viewer, "House", entities=["todo.shopping"])
    client, failures = entry.runtime_data.manager.client, []
    update = client.async_update_store
    ticks = (await names(portal))[TICKS]

    async def unclear(store, data, rev=None):
        if store == ticks and not failures:
            failures.append(rev)
            if applied:
                await update(store, data, rev)
            raise PortalError("timeout")
        return await update(store, data, rev)

    client.async_update_store = unclear
    await tick(portal, {"todo.shopping": {"1": "completed"}})
    await asyncio.sleep(0.5)
    assert failures and [item[2] for item in lists[0].updates] == [DONE]
