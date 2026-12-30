"""Screens that open Portal at Home Assistant's address."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from yarl import URL

from .conftest import ADMIN, DOMAIN
from .test_app import screens

BASE = f"/api/{DOMAIN}/screen"


@pytest.fixture
async def browser(hass, portal, hass_client_no_auth):
    """Connect Home Assistant, and return a function that opens a new browser."""
    assert await async_setup_component(hass, DOMAIN, {})
    entry = MockConfigEntry(domain=DOMAIN, data={"url": portal.url, "api_key": ADMIN})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    yield hass_client_no_auth
    await hass.config_entries.async_unload(entry.entry_id)


async def ask(client):
    origin = str(client.make_url("/")).rstrip("/")
    response = await client.post(
        f"{BASE}/pairings", json={"name": "Hall"}, headers={"Origin": origin}
    )
    assert response.status == 200, await response.text()
    return await response.json(), response


async def test_page(browser):
    client = await browser()
    response = await client.get("/portal")
    assert response.status == 200 and response.url.path == f"{BASE}/"
    page = await response.text()
    assert page.index("window.fetch") < page.index("_app/immutable")
    assert 'href="/_app' not in page
    script = page.split('import("./')[1].split('"')[0]
    assert (await client.get(f"{BASE}/{script}")).status == 200


async def test_pair_and_show(portal, browser):
    client = await browser()
    pairing, response = await ask(client)
    cookie = response.cookies[f"{DOMAIN}_screen"]
    assert cookie["httponly"] and cookie["samesite"] == "Strict" and cookie["path"] == BASE
    assert (await client.get(f"{BASE}/events")).status == 401

    await portal.call("POST", "/admin/viewers", {"id": pairing["id"], "name": "Hall"})
    assert (await (await client.get(f"{BASE}/pairings/{pairing['id']}")).json())[
        "status"
    ] == "approved"
    stream = await client.get(f"{BASE}/events")
    assert stream.status == 200
    async with asyncio.timeout(5):
        while not (line := (await stream.content.readline()).decode()).startswith("id:"):
            pass
        response = await client.post(
            f"{BASE}/viewers/{line[3:].strip()}",
            json={"width": 960, "height": 600, "theme": "dark"},
        )
        assert response.status == 204, await response.text()
        await portal.show(pairing["id"], "<p>Welcome</p>")
        while "Welcome" not in (await stream.content.readline()).decode():
            pass
    stream.close()

    # Another browser is not approved along with it.
    other = await browser()
    assert (await other.get(f"{BASE}/events")).status == 401
    assert (await ask(other))[0]["status"] == "pending"


async def test_several_screens_in_one_browser(portal, browser):
    client = await browser()
    # A test browser, unlike a real one, keeps no cookies for an IP address.
    ids = {}
    for name in ("", "left", "top"):
        response = await client.get("/portal", params={"screen": name} if name else {})
        base = response.url.path.rstrip("/")
        assert base == (f"{BASE}-{name}" if name else BASE)
        assert f'const base = "{base}"' in await response.text()
        response = await client.post(f"{base}/pairings", json={"name": "Wall"})
        assert response.cookies[f"{DOMAIN}_screen"]["path"] == base
        ids[name] = (await response.json())["id"]
    assert len(set(ids.values())) == 3
    for path in (
        "/portal?screen=a.b",
        "/portal?screen=..%2fx",
        f"/api/{DOMAIN}/screen-/",
        f"{BASE}-A/",
    ):
        url = URL(str(client.make_url("/")).rstrip("/") + path, encoded=True)
        assert (await client.session.get(url)).status in (400, 404)


async def test_adopt_from_home_assistant(hass, portal, browser):
    client = await browser()
    pairing, _ = await ask(client)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    flow = screens(hass)[pairing["id"]]
    form = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert form["description_placeholders"]["code"].replace(" ", "") == pairing["code"]
    await hass.config_entries.flow.async_configure(flow["flow_id"], {"name": "Hall"})
    await hass.async_block_till_done()

    # Portal lets the screen in, and it is a device with entities.
    paired = (await portal.call("GET", "/admin/viewers"))["paired"]
    assert [(v["id"], v["name"]) for v in paired] == [(pairing["id"], "Hall")]
    stream = await client.get(f"{BASE}/events")
    assert stream.status == 200
    stream.close()
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, pairing["id"]), entry.entry_id
    )
    assert device.name == "Hall"
    assert len(er.async_entries_for_device(er.async_get(hass), device.id)) == 7
    assert not screens(hass)


@pytest.mark.parametrize(
    "path",
    [
        *("/admin", "/admin/viewers", "/portal", "/mcp", "/files", "/openapi.json", "/docs"),
        *("/_app/%2e%2e/admin", "/_app/%2e%2e%2fadmin", "//example.com", "/viewers/x"),
    ],
)
async def test_only_what_a_screen_needs(browser, path):
    client = await browser()
    from yarl import URL

    url = URL(f"{client.make_url('/')}".rstrip("/") + BASE + path, encoded=True)
    assert (await client.session.get(url)).status in (400, 404)


async def test_no_key_is_lent(browser):
    client = await browser()
    assert (await client.get(f"{BASE}/events?agent=true&viewer=false")).status == 401
    assert (await client.get(f"{BASE}/files/secret.png")).status == 401
    assert (await client.get(f"{BASE}/proxy?url=https://example.com")).status == 401


async def test_other_sites_and_networks(browser):
    client = await browser()
    for origin in ("https://evil.example", "null"):
        response = await client.post(
            f"{BASE}/pairings", json={"name": "x"}, headers={"Origin": origin}
        )
        assert response.status == 403
    with patch(f"custom_components.{DOMAIN}.screen.is_local", return_value=False):
        assert (await client.get(f"{BASE}/")).status == 403
    with patch(f"custom_components.{DOMAIN}.screen.is_cloud_connection", return_value=True):
        assert (await client.get(f"{BASE}/")).status == 403


async def test_not_connected(hass, hass_client_no_auth):
    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_client_no_auth()
    assert (await client.get(f"{BASE}/")).status == 503
