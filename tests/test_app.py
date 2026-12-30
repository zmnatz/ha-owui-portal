"""The Portal app, adding screens from Home Assistant, and MCP."""

import json
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import aiohttp
import pytest
from aiohasupervisor import SupervisorError
from homeassistant.components import persistent_notification
from homeassistant.config_entries import SOURCE_HASSIO, SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service_info.hassio import HassioServiceInfo
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant_custom_component.common import async_get_persistent_notifications
from yarl import URL

from custom_components.openwebui_portal import config_flow

from .conftest import ADMIN, DOMAIN, Portal, serve
from .test_assist import add_state
from .test_setup import state


def test_the_supervisor_takes_the_options():
    """It refuses the whole app over an option without a plain type. The linter does not notice."""
    config = load_yaml_dict(str(Path(__file__).parents[1] / "portal" / "config.yaml"))
    kind = re.compile(
        r"(bool|email|url|port|(str|password|int|float)(\([^)]*\))?|(match|list|device)\(.+\))\??"
    )
    for name, value in config["schema"].items():
        assert isinstance(value, str) and kind.fullmatch(value), name


def app(url, key=ADMIN):
    host, port = url.removeprefix("http://").split(":")
    return HassioServiceInfo(
        config={"host": host, "port": int(port), "api_key": key, "addon": "Portal"},
        name="Portal",
        slug="abc_portal",
        uuid="1",
    )


async def discover(hass, info):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_HASSIO}, data=info
    )


async def connect(hass, info):
    """Confirm the connection to the app that was discovered."""
    form = await discover(hass, info)
    assert form["step_id"] == "hassio_confirm"
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    return result["result"]


@pytest.fixture
def supervisor(hass, monkeypatch):
    """A Supervisor that knows the apps in this list, and has announced none of them."""
    known = []

    class Discovery:
        async def list(self):
            if known == ["down"]:
                raise SupervisorError
            return known

    hass.config.components.add("hassio")
    monkeypatch.setattr(
        config_flow, "get_supervisor_client", lambda _: SimpleNamespace(discovery=Discovery())
    )
    return known


def known_app(url, service=DOMAIN, slug="abc_portal"):
    info = app(url)
    return SimpleNamespace(service=service, addon=slug, uuid=uuid4(), config=dict(info.config))


async def add_integration(hass):
    """Open what the Marketplace opens after it installed the integration."""
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})


def screens(hass):
    return {
        flow["context"]["unique_id"]: flow
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        if flow["step_id"] == "screen"
    }


async def test_app_needs_no_key_but_a_confirmation(hass, portal):
    form = await discover(hass, app(portal.url))
    assert form["type"] == "form" and form["step_id"] == "hassio_confirm"
    assert not hass.config_entries.async_entries(DOMAIN)
    # The app's notification asks for what is now done.
    persistent_notification.async_create(hass, "Add the integration", "Portal", DOMAIN)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert DOMAIN not in async_get_persistent_notifications(hass)
    entry = result["result"]
    assert entry.state.value == "loaded" and entry.data["api_key"] == ADMIN

    # A second server is refused, however it arrives.
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["reason"] == "single_instance_allowed"

    # A changed key arrives on its own.
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_key": "old"})
    assert (await discover(hass, app(portal.url)))["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert entry.data["api_key"] == ADMIN and entry.state.value == "loaded"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_new_key_keeps_the_connection_and_the_screens(hass, tmp_path, socket_enabled):
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
        with serve(tmp_path) as url:
            viewer, headers = await Portal(url, session).pair("Kitchen")
            entry = await connect(hass, app(url))
        # The app restarts Portal with the key from its options, and announces it.
        with serve(tmp_path, "my-own-key", URL(url).port) as url:
            await discover(hass, app(url, "my-own-key"))
            await hass.async_block_till_done()
            assert entry.state.value == "loaded" and entry.data["api_key"] == "my-own-key"
            assert viewer in entry.runtime_data.coordinator.data
            stream = await session.get(f"{url}/events?viewer=true&register=true", headers=headers)
            assert stream.status == 200
            stream.close()
            await hass.config_entries.async_unload(entry.entry_id)


@pytest.fixture
async def configure_dialog(hass, hass_client):
    """Open an entry's Configure dialog, as the frontend does."""
    assert await async_setup_component(hass, "config", {})

    async def open_dialog(entry, token=None):
        client = await (hass_client(token) if token else hass_client())
        response = await client.post(
            "/api/config/config_entries/options/flow", json={"handler": entry.entry_id}
        )
        if response.status == 200:
            flow = (await response.json())["flow_id"]
            response = await client.post(
                f"/api/config/config_entries/options/flow/{flow}", json={"next_step_id": "admin"}
            )
        return client, response.status, await response.text()

    return open_dialog


async def test_administrator_sees_the_way_into_admin(hass, portal, configure_dialog, caplog):
    entry = await connect(hass, app(portal.url))
    client, status, text = await configure_dialog(entry)
    form = json.loads(text)
    assert status == 200 and form["step_id"] == "admin"
    shown = form["description_placeholders"]
    assert shown["key"] == ADMIN and shown["path"] == "/portal/admin"
    assert 'href="/portal/admin"' in shown["link"] and ADMIN not in shown["link"]

    before = dict(entry.data)
    response = await client.post(
        f"/api/config/config_entries/options/flow/{form['flow_id']}", json={}
    )
    result = await response.json()
    assert result["type"] == "create_entry" and ADMIN not in json.dumps(result)
    assert dict(entry.data) == before and not entry.options
    assert ADMIN not in caplog.text
    assert not any(ADMIN in str(item.as_dict()) for item in hass.states.async_all())
    await hass.config_entries.async_unload(entry.entry_id)


async def test_others_do_not_see_the_key(
    hass, portal, configure_dialog, hass_client, hass_read_only_access_token
):
    entry = await connect(hass, app(portal.url))
    _, status, text = await configure_dialog(entry, hass_read_only_access_token)
    assert status == 401 and ADMIN not in text

    # Nor in a dialog that an administrator has open.
    form = json.loads((await configure_dialog(entry))[2])
    client = await hass_client(hass_read_only_access_token)
    path = f"/api/config/config_entries/options/flow/{form['flow_id']}"
    for response in (await client.get(path), await client.post(path, json={})):
        assert response.status == 401 and ADMIN not in await response.text()
    await hass.config_entries.async_unload(entry.entry_id)


async def choose(hass, entry, step):
    """Open Configure, and choose from its menu."""
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    return await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": step}
    )


async def test_key_that_the_user_entered_is_not_shown(hass, setup):
    entry = await setup()
    form = await choose(hass, entry, "ai_apps")
    assert form["type"] == "form" and ADMIN not in str(form)


async def test_deleted_app_is_only_offered(hass, portal):
    entry = await connect(hass, app(portal.url))
    await hass.config_entries.async_remove(entry.entry_id)
    flow = await discover(hass, app(portal.url))
    assert flow["step_id"] == "hassio_confirm"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_adding_the_integration_finds_the_app(hass, portal, supervisor):
    """Home Assistant only discovers the app again after a restart."""
    supervisor += [
        known_app(portal.url, "mqtt"),
        known_app("http://127.0.0.1:1", slug="stopped"),
        known_app(portal.url),
    ]
    form = await add_integration(hass)
    assert form["step_id"] == "hassio_confirm"
    # Also when it was discovered in the meantime. Only one of the two is left.
    assert (await discover(hass, app(portal.url)))["reason"] == "already_in_progress"
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.data["app"] == entry.unique_id == "abc_portal"
    # The app's next announcement is of the same entry.
    assert (await discover(hass, app(portal.url)))["reason"] == "already_configured"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_adding_the_integration_while_the_app_is_offered(hass, portal, supervisor):
    await discover(hass, app(portal.url))
    supervisor.append(known_app(portal.url))
    form = await add_integration(hass)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_new_key_while_the_app_is_offered(hass, portal, supervisor):
    form = await discover(hass, app(portal.url, "old-key"))
    configure = hass.config_entries.flow.async_configure
    supervisor.append(known_app(portal.url, slug="other"))
    result = await configure(form["flow_id"], {})
    assert result["errors"] == {"base": "invalid_auth"}
    supervisor.append(known_app(portal.url))
    result = await configure(form["flow_id"], {})
    assert result["type"] == "create_entry" and result["data"]["api_key"] == ADMIN
    assert result["data"]["app"] == "abc_portal"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_app_does_not_replace_a_server_chosen_later(hass, portal, tmp_path):
    entry = await connect(hass, app(portal.url))
    (tmp_path / "other").mkdir()
    with serve(tmp_path / "other") as other:
        form = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
        )
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], {"url": other, "api_key": ADMIN}
        )
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        result = await discover(hass, app(portal.url))
        assert result["reason"] == "single_instance_allowed" and entry.data["url"] == other
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("known", [[], ["down"], [known_app("http://127.0.0.1:1")]])
async def test_without_a_running_app_it_asks_for_a_server(hass, supervisor, known, socket_enabled):
    supervisor += known
    assert (await add_integration(hass))["step_id"] == "user"


async def test_app_that_does_not_answer_is_offered(hass, portal):
    flow = await discover(hass, app("http://127.0.0.1:1"))
    assert flow["step_id"] == "hassio_confirm"


async def test_app_leaves_another_server_alone(hass, portal, setup):
    entry = await setup()
    before = dict(entry.data)
    result = await discover(hass, app("http://127.0.0.1:1", "other"))
    assert result["reason"] == "single_instance_allowed" and entry.data == before


async def test_new_screen_is_offered_and_added(hass, portal, setup):
    entry = await setup()
    coordinator = entry.runtime_data.coordinator
    await portal.pair("Kitchen")
    request, _ = await portal.ask("Hall tablet")
    for _ in range(2):  # Offered once, however often it is polled.
        await coordinator.async_refresh()
        await hass.async_block_till_done()
    assert list(screens(hass)) == [request["id"]]
    flow = screens(hass)[request["id"]]
    assert flow["context"]["title_placeholders"] == {"name": "Hall tablet"}

    configure = hass.config_entries.flow.async_configure
    form = await configure(flow["flow_id"])
    assert form["description_placeholders"]["code"].replace(" ", "") == request["code"]
    form = await configure(flow["flow_id"], {"name": "Kitchen"})
    assert form["errors"] == {"name": "name_in_use"}

    area = ar.async_get(hass).async_create("Hall").id
    result = await configure(flow["flow_id"], {"name": "Hall", "area": area})
    assert result["reason"] == "screen_added"
    await hass.async_block_till_done()
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, request["id"]), entry.entry_id
    )
    assert device.name == "Hall" and device.area_id == area and device.manufacturer
    assert state(hass, "binary_sensor", request["id"], "connected") == "off"
    assert not screens(hass)


async def test_offer_ends_with_the_request(hass, portal, setup):
    entry = await setup()
    coordinator = entry.runtime_data.coordinator
    (first, _), (second, _) = await portal.ask("One"), await portal.ask("Two")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert set(screens(hass)) == {first["id"], second["id"]}

    # Declined in Portal, just before the user adds it here.
    flow = screens(hass)[first["id"]]["flow_id"]
    await portal.call("DELETE", f"/admin/pairings/{first['id']}")
    result = await hass.config_entries.flow.async_configure(flow, {"name": "One"})
    assert result["reason"] == "screen_expired"

    await hass.config_entries.async_unload(entry.entry_id)
    assert not screens(hass)
    await portal.call("DELETE", f"/admin/pairings/{second['id']}")


async def test_limited_key_sees_no_requests(hass, portal, setup):
    viewer, _ = await portal.pair("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    request, _ = await portal.ask("New")
    await setup(key["key"])
    await hass.async_block_till_done()
    assert not screens(hass)
    await portal.call("DELETE", f"/admin/pairings/{request['id']}")


@pytest.fixture
async def mcp(hass, hass_client, hass_client_no_auth):
    """Send an MCP message, as an administrator or without a login."""
    assert await async_setup_component(hass, DOMAIN, {})

    async def send(method, login=True, **params):
        client = await (hass_client if login else hass_client_no_auth)()
        response = await client.post(
            f"/api/{DOMAIN}/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            headers={"Accept": "application/json, text/event-stream"},
        )
        return response.status, await response.text()

    return send


async def test_mcp(hass, portal, setup, mcp):
    assert (await mcp("tools/list"))[0] == 503
    entry = await setup()
    assert (await mcp("tools/list", login=False))[0] == 401
    status, text = await mcp("tools/list")
    assert status == 200 and "set_portal" in text
    viewer, _ = await portal.pair("Kitchen")
    status, text = await mcp(
        "tools/call", name="set_portal", arguments={"viewer": viewer, "content": "<p>Hi</p>"}
    )
    assert status == 200 and (await portal.screen(viewer))["content"] == "<p>Hi</p>"
    assert ADMIN not in text

    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_key": "revoked"})
    assert (await mcp("tools/list"))[0] == 502


def answer(text):
    """Return the result in an MCP answer, which is JSON or an event."""
    lines = [line.removeprefix("data:") for line in text.splitlines() if line.startswith(("data:", "{"))]
    return json.loads(lines[0])["result"]


async def test_live_dashboards_over_mcp(hass, portal, setup, mcp):
    viewer = await portal.connect("Kitchen")
    await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    add_state(hass, "lock.back", "locked", "Back Lock", exposed=False)

    listed = {tool["name"]: tool for tool in answer((await mcp("tools/list"))[1])["tools"]}
    assert "set_portal" in listed
    tool = listed[f"{DOMAIN}__make_custom_page"]
    assert tool["inputSchema"]["required"] == ["name", "html", "entities"]
    assert "screen" in tool["inputSchema"]["properties"]
    assert listed[f"{DOMAIN}__list_entities"]["annotations"]["readOnlyHint"]

    async def call(tool, **arguments):
        status, text = await mcp("tools/call", name=f"{DOMAIN}__{tool}", arguments=arguments)
        result = answer(text)
        assert status == 200
        return result["isError"], json.loads(result["content"][0]["text"])

    error, found = await call("list_entities", domain="lock")
    assert not error and [item["id"] for item in found["entities"]] == ["lock.front"]
    assert (await call("list_entities", search="nothing"))[1]["entities"] == []

    page = {"name": "Doors", "html": '<b data-entity="lock.front"></b>', "screen": "Kitchen"}
    error, result = await call("make_custom_page", entities=["lock.front"], **page)
    assert not error and result["shown"], result
    assert (await portal.data(viewer))["states"]["lock.front"]["state"] == "locked"
    hass.states.async_set("lock.front", "unlocked", {"friendly_name": "Front Lock"})
    await portal.values(viewer, lambda states: states["lock.front"]["state"] == "unlocked")

    error, result = await call("make_custom_page", entities=["lock.back"], **page)
    assert error and "lock.back" in result["error"]
    assert (await call("make_custom_page"))[0]
    for params in ({"name": f"{DOMAIN}__list_entities", "arguments": "x"}, {"name": ["x"]}, {}):
        assert (await mcp("tools/call", **params))[0] < 500


async def test_mcp_is_for_administrators(hass, portal, setup, mcp, hass_admin_user):
    await setup()
    hass_admin_user.groups = []
    assert (await mcp("tools/list"))[0] == 401
    assert (await mcp("tools/call", name=f"{DOMAIN}__list_entities", arguments={}))[0] == 401


async def test_configure_links_to_claude(hass, portal, setup):
    entry = await setup()
    hass.config.internal_url = "https://inside.example.com"
    hass.config.external_url = "https://home.example.com"
    form = await choose(hass, entry, "ai_apps")
    assert form["step_id"] == "ai_apps"
    shown = form["description_placeholders"]
    assert shown["server_url"] == "https://home.example.com/api/openwebui_portal/mcp"
    assert shown["claude_url"] == (
        "https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Portal"
        "&connectorUrl=https%3A%2F%2Fhome.example.com%2Fapi%2Fopenwebui_portal%2Fmcp"
    )
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry"


async def test_configure_has_no_claude_link_for_another_port(hass, portal, setup):
    entry = await setup()
    hass.config.external_url = "https://home.example.com:8123"
    form = await choose(hass, entry, "ai_apps")
    assert form["step_id"] == "other_port"
    shown = form["description_placeholders"]
    assert shown["server_url"] == "https://home.example.com:8123/api/openwebui_portal/mcp"
    assert "claude_url" not in shown
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry"


@pytest.mark.parametrize("address", [None, "http://home.example.com", "https://203.0.113.5"])
async def test_configure_needs_an_address_apps_can_reach(hass, portal, setup, address):
    entry = await setup()
    hass.config.internal_url = "https://inside.example.com"
    hass.config.external_url = address
    form = await choose(hass, entry, "ai_apps")
    assert form["step_id"] == "no_address"
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry"
