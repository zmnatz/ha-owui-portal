"""The Portal app, adding screens from Home Assistant, and MCP."""

import pytest
from homeassistant.config_entries import SOURCE_HASSIO, SOURCE_USER
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service_info.hassio import HassioServiceInfo
from homeassistant.setup import async_setup_component

from .conftest import ADMIN, DOMAIN
from .test_setup import state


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


def screens(hass):
    return {
        flow["context"]["unique_id"]: flow
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        if flow["step_id"] == "screen"
    }


async def test_app_needs_no_key(hass, portal):
    result = await discover(hass, app(portal.url))
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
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


async def test_deleted_app_is_only_offered(hass, portal):
    entry = (await discover(hass, app(portal.url)))["result"]
    await hass.async_block_till_done()
    await hass.config_entries.async_remove(entry.entry_id)
    flow = await discover(hass, app(portal.url))
    assert flow["step_id"] == "hassio_confirm"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(result["result"].entry_id)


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


async def test_mcp_is_for_administrators(hass, portal, setup, mcp, hass_admin_user):
    await setup()
    hass_admin_user.groups = []
    assert (await mcp("tools/list"))[0] == 401


async def test_configure_links_to_claude(hass, portal, setup):
    entry = await setup()
    hass.config.internal_url = "https://inside.example.com"
    hass.config.external_url = "https://home.example.com"
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["step_id"] == "init"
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
    form = await hass.config_entries.options.async_init(entry.entry_id)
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
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["step_id"] == "no_address"
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry"
