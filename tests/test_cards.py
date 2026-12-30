"""Cards that show a dashboard inside Home Assistant."""

import asyncio
import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.openwebui_portal.api import PortalClient, PortalError
from custom_components.openwebui_portal.coordinator import viewer_of

from .conftest import ADMIN, DOMAIN, _addresses
from .test_app import screens
from .test_assist import add_state, tools  # noqa: F401
from .test_calendars import family, push  # noqa: F401
from .test_setup import make

BASE = f"/api/{DOMAIN}/card"


async def save(hass, name="Doors", **data):
    await hass.services.async_call(DOMAIN, "make_dashboard", {"name": name, **data}, blocking=True)


def screen_names(hass, entry):
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return [device.name for device in devices if viewer_of(device)]


async def heartbeat(hass):
    for seconds in (61, 65):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
        await hass.async_block_till_done(wait_background_tasks=True)


async def paired(portal):
    listing = await portal.call("GET", "/admin/devices")
    assert not listing["pending"]
    return {viewer["name"]: viewer["id"] for viewer in listing["paired"]}


@pytest.fixture(autouse=True)
def own_address(monkeypatch):
    """Portal limits how often one address may ask for approval."""
    create = PortalClient.__init__

    def init(self, *args):
        create(self, *args)
        self._headers["X-Forwarded-For"] = f"10.1.{next(_addresses) % 250}.1"

    monkeypatch.setattr(PortalClient, "__init__", init)


@pytest.fixture
async def card(hass, hass_ws_client):
    """Open a card. Returns a function that waits for the next thing it shows."""

    async def start(dashboard="Doors", token=None):
        client = await hass_ws_client(hass, *([token] if token else []))
        await client.send_json_auto_id({"type": f"{DOMAIN}/card", "dashboard": dashboard})
        assert (await client.receive_json())["success"]

        async def shown():
            async with asyncio.timeout(5):
                return (await client.receive_json())["event"]

        shown.close = client.close
        return shown

    return start


class Frame:
    """The viewer inside a card, as a browser runs it."""

    def __init__(self, client, base):
        self.client, self.base, self.cookie = client, base, None

    async def login(self, token):
        response = await self.client.post(BASE, headers={"Authorization": f"Bearer {token}"})
        assert response.status == 204
        self.cookie = response.cookies[f"{DOMAIN}_card"]
        return self.cookie

    async def request(self, method, path, **options):
        headers = {"Cookie": f"{self.cookie.key}={self.cookie.value}"} if self.cookie else {}
        return await self.client.request(method, self.base + path, headers=headers, **options)

    async def connect(self):
        """Open the event stream, and report a size as the viewer does."""
        self.stream = await self.request("GET", "/events")
        assert self.stream.status == 200
        self.id = None
        while not self.id:
            line = (await self.stream.content.readline()).decode()
            self.id = line[3:].strip() if line.startswith("id:") else None
        response = await self.request(
            "POST", f"/viewers/{self.id}", json={"width": 400, "height": 700, "theme": "dark"}
        )
        assert response.status == 204, await response.text()

    async def until(self, text):
        async with asyncio.timeout(5):
            while text not in (line := (await self.stream.content.readline()).decode()):
                assert line, "The stream ended"
            return json.loads(line.removeprefix("data:"))


@pytest.fixture
async def frame(hass_client_no_auth):
    frames = []

    async def start(key="doors", token=None):
        result = Frame(await hass_client_no_auth(), f"{BASE}/{key}")
        frames.append(result)
        if token:
            await result.login(token)
        return result

    yield start
    for opened in frames:
        if stream := getattr(opened, "stream", None):
            stream.close()


async def test_a_card_starts_a_hidden_viewer(hass, portal, setup, card, tools):  # noqa: F811
    kitchen = await portal.connect("Kitchen")
    entry = await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    await save(hass, entities=["lock.front"])
    shown = await card()
    assert await shown() == {"status": "ready", "path": f"{BASE}/doors/"}
    viewer = (await paired(portal))["Card: Doors"]
    assert (await portal.data(viewer))["states"]["lock.front"]["state"] == "locked"

    # It is not a screen anywhere in Home Assistant, also after a restart.
    for _ in range(2):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()
        assert screen_names(hass, entry) == ["Kitchen"]
        assert not [e for e in er.async_get(hass).entities.values() if viewer in e.unique_id]
        assert not screens(hass)
        _, listing = await tools("list_screens")
        assert [screen["name"] for screen in listing["screens"]] == ["Kitchen"]
        error, result = await tools("show_dashboard", name="Doors", screen="Card: Doors")
        assert error and "Kitchen" in result["error"]
        manager = entry.runtime_data.manager
        assert list(manager.choices(kitchen)) == ["Doors"]
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert (await paired(portal))["Card: Doors"] == viewer


async def test_browsers_share_a_dashboard_away_from_home(
    hass, portal, setup, card, frame, hass_access_token, hass_read_only_access_token
):
    await setup()
    hass.states.async_set("lock.front", "locked")
    await save(hass, entities=["lock.front"])
    await (await card())()
    with (
        patch(f"custom_components.{DOMAIN}.screen.is_local", return_value=False),
        patch(f"custom_components.{DOMAIN}.screen.is_cloud_connection", return_value=True),
    ):
        tablet = await frame(token=hass_access_token)
        phone = await frame(token=hass_read_only_access_token)
        page = await (await tablet.request("GET", "/")).text()
        assert f'const base = "{BASE}/doors"' in page
        script = page.split('import("./')[1].split('"')[0]
        assert (await tablet.request("GET", f"/{script}")).status == 200
        for browser in (tablet, phone):
            await browser.connect()
        shown = [await browser.until("lock.front") for browser in (tablet, phone)]
        assert shown[0]["content"] == shown[1]["content"]

        hass.states.async_set("lock.front", "unlocked")
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
        for browser in (tablet, phone):
            await browser.until("unlocked")
        await save(hass, entities=["lock.front"], note="Hello there")
        for browser in (tablet, phone):
            assert "Hello there" in (await browser.until("Hello there"))["content"]

        # Without a login nothing opens, whatever it is.
        stranger = await frame()
        for method, path in (
            *(("GET", "/"), ("GET", "/events"), ("GET", f"/{script}")),
            ("GET", "/page-x/files/a.png"),
            *(("POST", "/pairings"), ("POST", f"/viewers/{tablet.id}")),
        ):
            assert (await stranger.request(method, path)).status == 401
        assert (await stranger.client.post(BASE)).status == 401


async def test_dashboards_next_to_each_other(hass, portal, setup, card, frame, hass_access_token):
    await setup()
    await save(hass, "One", html="<p>First")
    await save(hass, "Two", html="<p>Second")
    for name, text in (("One", "First"), ("Two", "Second")):
        assert (await (await card(name))())["status"] == "ready"
        browser = await frame(name.lower(), hass_access_token)
        await browser.connect()
        assert text in (await browser.until("content"))["content"] or await browser.until(text)
    assert set(await paired(portal)) == {"Card: One", "Card: Two"}


async def test_cards_opened_together_share_a_viewer(hass, portal, setup, card):
    await setup()
    await save(hass)
    cards = await asyncio.gather(card(), card(), card())
    assert [await shown() for shown in cards] == [{"status": "ready", "path": f"{BASE}/doors/"}] * 3
    assert list(await paired(portal)) == ["Card: Doors"]


async def test_the_login_ends_the_card(hass, portal, setup, card, frame, hass_access_token):
    await setup()
    await save(hass)
    shown = await card()
    await shown()
    await shown.close()
    browser = await frame()
    cookie = await browser.login(hass_access_token)
    assert cookie["httponly"] and cookie["samesite"] == "Strict" and cookie["path"] == BASE
    assert (await browser.login(hass_access_token)).value == cookie.value
    await browser.connect()

    token = hass.auth.async_validate_access_token(hass_access_token)
    with patch("homeassistant.components.http.auth_util.is_local", return_value=False):
        token.user.local_only = True
        assert (await browser.request("GET", "/")).status == 401
        token.user.local_only = False
        assert (await browser.request("GET", "/")).status == 200

    hass.auth.async_remove_refresh_token(token)
    assert (await browser.request("GET", "/")).status == 401
    # What is open gets nothing more.
    await save(hass, note="After signing out")
    async with asyncio.timeout(5):
        assert b"After signing out" not in await browser.stream.content.read()


async def test_only_administrators_start_a_viewer(
    hass, portal, setup, card, frame, hass_ws_client, hass_access_token, hass_read_only_access_token
):
    await setup()
    await save(hass)
    shown = await card(token=hass_read_only_access_token)
    assert await shown() == {"status": "not_started"}
    browser = await frame(token=hass_read_only_access_token)
    for method, path in (("GET", "/"), ("POST", "/pairings"), ("GET", "/events")):
        assert (await browser.request(method, path)).status == 404
    assert await paired(portal) == {}
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": f"{DOMAIN}/dashboards"})
    assert (await client.receive_json())["error"]["code"] == "unauthorized"

    # Once an administrator opens the card, it works for everybody.
    assert (await (await card(token=hass_access_token))())["status"] == "ready"
    await heartbeat(hass)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=90))
    assert (await shown())["status"] == "ready"
    assert (await browser.request("GET", "/")).status == 200


async def test_a_frame_only_reaches_what_a_viewer_needs(
    hass, portal, setup, card, frame, hass_access_token
):
    entry = await setup()
    await save(hass)
    await (await card())()
    viewer = entry.runtime_data.manager.cards.viewers["doors"]
    browser = await frame(token=hass_access_token)
    await browser.connect()
    for path in ("/admin", "/portal", "/mcp", "/files/a.png", "/proxy", f"/pairings/{viewer.id}"):
        assert (await browser.request("GET", path)).status == 404
    for path in ("/portal", "/admin/devices", f"/viewers/{browser.id}/media", "/_app/%2e%2e/admin"):
        assert (await browser.request("POST", path)).status == 404
    rename = {"action": "rename", "name": "Mine"}
    response = await browser.request("POST", f"/viewers/{browser.id}", json=rename)
    assert response.status == 403 and "Card: Doors" in await paired(portal)
    cookie = {"Cookie": f"{browser.cookie.key}={browser.cookie.value}", "Origin": "https://evil.example"}
    response = await browser.client.post(f"{BASE}/doors/pairings", headers=cookie)
    assert response.status == 403

    # Portal's answers show neither the token nor the key.
    for method, path in (("GET", "/"), ("POST", "/pairings")):
        response = await browser.request(method, path)
        text = f"{response.headers} {await response.text()}"
        assert response.status == 200 and viewer.token not in text and ADMIN not in text
    # The frame's files need the login's own address, and then Portal's permission.
    page = await (await browser.request("GET", "/")).text()
    address = page.split('pageBase = "')[1].split('"')[0].removeprefix(browser.base)
    assert browser.cookie.value not in address
    browser.cookie = None
    response = await browser.request("GET", f"{address}/files/a.png")
    assert response.status == 401 and "API key" in await response.text()
    assert (await browser.request("GET", f"{address}/events")).status == 404


async def test_a_calendar_shows_its_events(
    hass, portal, setup, card, frame, family, hass_access_token  # noqa: F811
):
    manager = (await setup()).runtime_data.manager
    await save(hass, "Week", entities=["calendar.family"])
    await (await card("Week"))()
    browser = await frame("week", hass_access_token)
    await browser.connect()
    layer = await browser.until('"stores"')

    async def read():
        body = {"token": layer["token"], "action": "store"}
        body["value"] = {"method": "get", "store": "home_assistant"}
        response = await browser.request("POST", f"/viewers/{browser.id}", json=body)
        assert response.status == 200, await response.text()
        [calendar] = (await response.json())["data"]["calendars"]
        return [event["summary"] for event in calendar["events"]]

    assert await read() == ["Trash"]
    family.add("Gymnastics")
    await push(hass, manager)
    await browser.until('"stores"')
    assert await read() == ["Trash", "Gymnastics"]


async def test_the_dashboard_is_put_back(hass, portal, setup, card, frame, hass_access_token):
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await save(hass, entities=["lock.front"])
    await (await card())()
    viewer = (await paired(portal))["Card: Doors"]
    before = (await portal.screen(viewer))["content"]
    browser = await frame(token=hass_access_token)
    await browser.connect()

    await portal.show(viewer, "<p>Theirs")
    overlay = {"viewer": viewer, "content": "<p>Over", "overlay": True, "duration": 0}
    await portal.call("POST", "/portal", overlay)
    await portal.call("POST", "/portal", {**overlay, "overlay_id": "named"})
    await heartbeat(hass)
    screen = await portal.screen(viewer)
    assert screen["content"] == before and screen["viewers"][0]["overlays"] == []
    assert (await portal.data(viewer))["states"]["lock.front"]["state"] == "locked"

    # Also when it was gone from Portal altogether.
    await portal.call("DELETE", f"/admin/devices/{viewer}")
    await heartbeat(hass)
    renewed = (await paired(portal))["Card: Doors"]
    assert renewed != viewer and (await portal.screen(renewed))["content"] == before
    assert viewer not in entry.runtime_data.manager.active
    await browser.connect()
    await browser.until("lock.front")


async def test_says_when_the_dashboard_or_portal_is_gone(hass, portal, setup, card):
    entry = await setup()
    await save(hass)
    shown = await card()
    ready = await shown()
    assert ready["status"] == "ready"
    await hass.config_entries.async_unload(entry.entry_id)
    assert await shown() == {"status": "not_connected"}
    await hass.config_entries.async_setup(entry.entry_id)
    assert await shown() == ready
    with patch.object(entry.runtime_data.coordinator.client, "_url", "http://127.0.0.1:1"):
        await entry.runtime_data.coordinator.async_refresh()
        assert await shown() == {"status": "not_connected"}
    await entry.runtime_data.coordinator.async_refresh()
    assert await shown() == ready

    await hass.services.async_call(DOMAIN, "delete_dashboard", {"name": "Doors"}, blocking=True)
    assert await shown() == {"status": "not_found"}
    assert await paired(portal) == {}
    # Made again, an open card of an administrator shows it again.
    await save(hass)
    assert await shown() == ready


async def test_limited_key(hass, portal, setup, card, hass_ws_client):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    await setup(key["key"])
    await make(hass, viewer, html="<p>Hi")
    assert await (await card())() == {"status": "limited_key"}
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/dashboards"})
    assert (await client.receive_json())["result"] == {
        "connected": True,
        "limited_key": True,
        "dashboards": ["Doors"],
    }


async def test_unused_viewers_are_removed(
    hass, portal, setup, card, frame, freezer, hass_access_token
):
    entry = await setup()
    await save(hass)
    await save(hass, "Other")
    await (await card())()
    await (await card("Other"))()
    browser = await frame(token=hass_access_token)
    await browser.connect()
    for note in ("One", "Two"):
        freezer.tick(timedelta(days=16))
        await save(hass, note=note)
        await browser.until("content")
        await heartbeat(hass)
    assert list(await paired(portal)) == ["Card: Doors"]
    assert set(entry.runtime_data.manager.dashboards) == {"doors", "other"}


async def test_removing_the_integration_removes_the_viewers(hass, portal, setup, card):
    entry = await setup()
    kitchen, _ = await portal.pair("Kitchen")
    await save(hass)
    await (await card())()
    await hass.config_entries.async_remove(entry.entry_id)
    assert await paired(portal) == {"Kitchen": kitchen}


async def test_a_name_that_portal_has_already(hass, portal, setup, card):
    await portal.pair("Card: Doors")
    await setup()
    await save(hass)
    assert (await (await card())())["status"] == "ready"
    assert len(await paired(portal)) == 2


async def test_the_frontend_loads_the_card(hass, portal, hass_client_no_auth):
    from homeassistant.components import frontend

    hass.config.components.add("frontend")
    with patch.object(frontend, "add_extra_js_url") as add:
        assert await async_setup_component(hass, DOMAIN, {})
    url = add.call_args.args[1]
    response = await (await hass_client_no_auth()).get(url)
    assert response.status == 200 and "openwebui-portal-card" in await response.text()


async def test_an_assistant_makes_a_card_without_screens(hass, portal, setup, card, tools):  # noqa: F811
    await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    add_state(hass, "cover.garage", "closed", "Garage")
    error, result = await tools("make_dashboard", name="Doors", entities=["Front Lock"])
    assert not error, result
    await (await card())()
    names = ["Front Lock", "Garage"]
    error, result = await tools("make_dashboard", name="Doors", entities=names)
    assert not error and result["replaced_existing"], result
    viewer = (await paired(portal))["Card: Doors"]
    assert set((await portal.data(viewer))["states"]) == set(names)


async def test_no_viewer_is_left_behind(hass, portal, setup, card):
    """Portal approved it, but the answer was lost, and Home Assistant restarts."""
    entry = await setup()
    await save(hass)
    approve, unpair = PortalClient.async_approve, PortalClient.async_unpair

    async def lose_answer(self, *args):
        await approve(self, *args)
        raise PortalError("Lost")

    with (
        patch.object(PortalClient, "async_approve", lose_answer),
        patch.object(PortalClient, "async_unpair", side_effect=PortalError("Offline")),
    ):
        shown = await card()
        assert (await shown())["status"] == "failed"
        await shown.close()
        await hass.async_block_till_done()
        left = await paired(portal)
        assert left
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert not screen_names(hass, entry)
    assert PortalClient.async_unpair is unpair
    await heartbeat(hass)
    assert await paired(portal) == {}
    assert (await (await card())())["status"] == "ready"


async def test_a_reload_waits_for_a_viewer_that_is_being_made(hass, portal, setup, card):
    entry = await setup()
    await save(hass)
    started, go_on = asyncio.Event(), asyncio.Event()
    approve = PortalClient.async_approve

    async def slow(self, *args):
        started.set()
        await go_on.wait()
        await approve(self, *args)

    with patch.object(PortalClient, "async_approve", slow):
        start = hass.async_create_task(entry.runtime_data.manager.async_start_card("Doors"))
        await started.wait()
        reload = hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
        await asyncio.sleep(0.2)
        go_on.set()
        await asyncio.gather(start, reload)
    await hass.async_block_till_done()
    assert not screen_names(hass, entry)
    viewer = entry.runtime_data.manager.cards.viewers["doors"].id
    assert await paired(portal) == {"Card: Doors": viewer}


async def test_changing_a_card_leaves_screens_alone(hass, portal, setup, card, tools):  # noqa: F811
    kitchen = await portal.connect("Kitchen")
    await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    await save(hass, entities=["lock.front"])
    await (await card())()
    error, _ = await tools("make_dashboard", name="Doors", entities=["Front Lock"], note="New")
    assert not error and (await portal.screen(kitchen))["content"] is None
    assert "New" in (await portal.screen((await paired(portal))["Card: Doors"]))["content"]
    await tools("make_dashboard", name="Doors", entities=["Front Lock"], screen="Kitchen")
    assert (await portal.data(kitchen))["states"]["Front Lock"]["state"] == "locked"
