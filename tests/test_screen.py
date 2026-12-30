"""Screens that open Portal at Home Assistant's address."""

import asyncio
import logging
from unittest.mock import patch

import pytest
from aiohttp import web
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


SECRET = "s3cret_Link-of-an-image-screen"


@pytest.fixture
def passed_on():
    """Record what goes on to Portal, which only draws pictures with Chromium."""
    with patch(
        f"custom_components.{DOMAIN}.screen.PortalPageView._fetch",
        side_effect=lambda *_, **__: web.Response(),
    ) as fetch:
        yield fetch


async def test_pictures_for_a_device_without_a_browser(portal, has_devices, browser):
    client = await browser()
    _, link = await portal.image_screen("Frame", input=True)
    path = f"/portal{URL(link).path}"
    # Portal finds the screen, and has no Chromium to draw it with.
    assert (await client.get(path)).status == 503
    assert (await client.get(path.replace(".jpg", ".png"))).status == 503
    tap = {"type": "pointer", "x": 0.5, "y": 0.5}
    entry = path.removesuffix(".jpg") + "/input"
    assert (await client.post(entry, json=tap)).status == 503
    assert (await client.post(entry, json={"type": "swipe"})).status == 422
    assert (await client.get(f"/portal/screen/{SECRET}.jpg")).status == 404


async def test_pictures_only_on_the_home_network(browser, passed_on):
    client = await browser()
    paths = (("GET", f"{SECRET}.jpg"), ("GET", f"{SECRET}.png"), ("POST", f"{SECRET}/input"))
    for name, value in (("is_local", False), ("is_cloud_connection", True)):
        with patch(f"custom_components.{DOMAIN}.screen.{name}", return_value=value):
            for method, path in paths:
                assert (await client.request(method, f"/portal/screen/{path}")).status == 403
    headers = {"Origin": "https://evil.example"}
    response = await client.post(f"/portal/screen/{SECRET}/input", json={}, headers=headers)
    assert response.status == 403
    passed_on.assert_not_called()
    for method, path in paths:
        assert (await client.request(method, f"/portal/screen/{path}")).status == 200
    assert [call.args[2] for call in passed_on.call_args_list] == [
        f"/screen/{path}" for _, path in paths
    ]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        *(("GET", f"{SECRET}.gif"), ("GET", SECRET), ("GET", f"{SECRET}/input")),
        *(("POST", f"{SECRET}.jpg"), ("GET", "%2e%2e/admin.jpg"), ("GET", "a/b.jpg")),
    ],
)
async def test_only_pictures_and_input(browser, passed_on, method, path):
    client = await browser()
    url = URL(f"{client.make_url('/')}portal/screen/{path}", encoded=True)
    assert (await client.session.request(method, url)).status in (400, 404)
    passed_on.assert_not_called()


async def test_a_links_secret_is_not_in_the_log(browser, passed_on, caplog, hass_access_token):
    for name in ("", "aiohttp.access"):
        caplog.set_level(logging.DEBUG, name)
    client = await browser()
    for query in ("", "?wait=1", "?x=../../etc", "?x=%09"):
        url = URL(f"{client.make_url('/')}portal/screen/{SECRET}.jpg{query}", encoded=True)
        await client.session.get(url, headers={"Referer": str(url)})
    headers = {"Authorization": f"Bearer {hass_access_token}"}
    await client.post(f"/portal/screen/{SECRET}/input", json={}, headers=headers)
    assert "/portal/screen/" in caplog.text
    assert "aiohttp.access" in {record.name for record in caplog.records}
    assert SECRET not in caplog.text
