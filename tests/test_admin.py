"""Portal's Admin at Home Assistant's address, for administrators who are signed in."""

import asyncio
import re
from unittest.mock import patch

import pytest
from aiohttp import web
from homeassistant.auth import InvalidAuthError
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from yarl import URL

from .conftest import ADMIN, DOMAIN

BASE = f"/api/{DOMAIN}/admin"
KEY = {"X-API-Key": ADMIN}
# What the page sends for the key that Home Assistant has.
OWN = {"X-API-Key": "home-assistant"}


class Browser:
    """A browser that opens Admin."""

    def __init__(self, client):
        self.client = client
        self.cookie = {}

    async def login(self, access=None, refresh=None, **headers):
        """Ask for the cookie, as the sign-in page does."""
        if access:
            headers["Authorization"] = f"Bearer {access}"
        body = {"refresh_token": refresh} if refresh else None
        response = await self.client.post(BASE, headers=headers, json=body)
        if cookie := response.cookies.get(f"{DOMAIN}_admin"):
            self.cookie = {"Cookie": f"{cookie.key}={cookie.value}"}
        return response

    async def request(self, method, path, headers=None, **options):
        return await self.client.request(
            method, BASE + path, headers={**self.cookie, **(headers or {})}, **options
        )

    async def get(self, path, headers=None):
        return await self.request("GET", path, headers)


@pytest.fixture
async def browser(hass, setup, hass_client_no_auth):
    """Connect Home Assistant, and return a function that opens a new browser."""
    await setup()

    async def start(token=None):
        result = Browser(await hass_client_no_auth())
        if token:
            assert (await result.login(token)).status == 204
        return result

    return start


@pytest.fixture
def no_ban(hass):
    """Fail if Home Assistant counts a failed login."""
    with patch("homeassistant.components.http.ban.process_wrong_login") as wrong:
        yield
    wrong.assert_not_called()


async def test_page(browser, hass_access_token):
    admin = await browser(hass_access_token)
    response = await admin.client.get("/portal/admin", headers=admin.cookie, allow_redirects=False)
    assert response.status == 302 and response.headers["Location"] == f"{BASE}/admin"
    response = await admin.get("/admin")
    assert response.status == 200 and "X-Login-Needed" not in response.headers
    assert response.headers["X-Frame-Options"] in ("DENY", "SAMEORIGIN")
    page = await response.text()
    assert "Sign in to Portal" in page and ADMIN not in page and 'href="/_app' not in page
    script = page.split('import("./')[1].split('"')[0]
    assert (await admin.get(f"/{script}")).status == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [
        *(("GET", "/events"), ("GET", "/portal/history/events"), ("GET", "/admin/viewers")),
        *(("GET", "/_app/version.json"), ("GET", "/files/a.png"), ("GET", "/proxy")),
        *(("GET", "/page-x/files/a.png"), ("POST", "/admin/keys"), ("DELETE", "/portal/history")),
        ("PATCH", "/stores/x"),
    ],
)
@pytest.mark.parametrize("key", [KEY, OWN])
async def test_nothing_reaches_portal_without_a_login(browser, no_ban, method, path, key):
    stranger = await browser()
    with patch(f"custom_components.{DOMAIN}.screen.PortalPageView._fetch") as fetch:
        for cookie in ({}, {"Cookie": f"{DOMAIN}_admin="}, {"Cookie": f"{DOMAIN}_admin=x"}):
            response = await stranger.request(method, path, {**key, **cookie})
            assert response.status == 401 and "/portal/admin" in await response.text()
            assert response.headers["X-Login-Needed"]
    fetch.assert_not_called()


async def test_a_stranger_is_told_to_sign_in(browser, no_ban):
    stranger = await browser()
    with patch(f"custom_components.{DOMAIN}.screen.PortalPageView._fetch") as fetch:
        response = await stranger.client.get("/portal/admin")
    fetch.assert_not_called()
    # The app's page shows whatever answers with a 200.
    assert response.status == 200 and response.headers["X-Login-Needed"]
    assert response.headers["Cache-Control"] == "no-store"
    assert "Sign in as an administrator" in await response.text()


async def test_who_gets_the_cookie(
    hass, browser, no_ban, hass_access_token, hass_read_only_access_token
):
    admin = await browser()
    response = await admin.login(hass_access_token)
    cookie = response.cookies[f"{DOMAIN}_admin"]
    assert response.status == 204
    assert cookie["httponly"] and cookie["samesite"] == "Strict" and cookie["path"] == BASE

    # A tab has the refresh token that Home Assistant's frontend keeps.
    token = hass.auth.async_validate_access_token(hass_access_token)
    tab = await browser()
    assert (await tab.login(refresh=token.token)).status == 204
    assert tab.cookie == admin.cookie

    other = await browser()
    reader = hass.auth.async_validate_access_token(hass_read_only_access_token)
    for login in ({"access": hass_read_only_access_token}, {"refresh": reader.token}):
        response = await other.login(**login)
        assert response.status == 403 and "administrator" in await response.text()
    for login in ({}, {"access": "wrong"}, {"refresh": "wrong"}, {"refresh": 5}, {"refresh": ["x"]}):
        assert (await other.login(**login)).status == 401
    for body in ("", "[]", "5", "{", "{}"):
        assert (await other.client.post(BASE, data=body)).status == 401
    response = await other.login(hass_access_token, Origin="https://evil.example")
    assert response.status == 403 and not other.cookie


async def test_a_card_does_not_open_admin(browser, hass_access_token):
    visitor = await browser()
    response = await visitor.client.post(
        f"/api/{DOMAIN}/card", headers={"Authorization": f"Bearer {hass_access_token}"}
    )
    value = response.cookies[f"{DOMAIN}_card"].value
    for name in ("card", "admin"):
        cookie = {"Cookie": f"{DOMAIN}_{name}={value}"}
        assert (await visitor.get("/admin/viewers", {**OWN, **cookie})).status == 401


@pytest.mark.parametrize("key", [KEY, OWN])
async def test_admin_manages_portal(portal, browser, hass_access_token, key):
    admin = await browser(hass_access_token)
    viewer, _ = await portal.pair("Hall")
    path = f"/admin/viewers/{viewer}"
    response = await admin.get("/admin/viewers", key)
    text = await response.text()
    assert (await response.json())["paired"][0]["name"] == "Hall"
    assert ADMIN not in f"{response.headers} {text}"
    response = await admin.request("PATCH", path, key, json={"name": "Den"})
    assert response.status == 200, await response.text()
    async with asyncio.timeout(5):
        # Whatever a request asks for, it is Admin's stream.
        stream = await admin.get("/events?agent=true", key)
        assert stream.status == 200 and await stream.content.readline()
    stream.close()
    assert (await admin.request("DELETE", path, key)).status < 300
    assert not (await portal.call("GET", "/admin/viewers"))["paired"]


async def test_admin_manages_devices(portal, has_devices, browser, hass_access_token):
    """With the names that Portal's own Admin uses from 0.7."""
    admin = await browser(hass_access_token)

    async def ask(method, path, body=None):
        response = await admin.request(method, path, OWN, json=body)
        assert response.status < 300, f"{method} {path}: {await response.text()}"
        return await response.json()

    pairing, _ = await portal.ask("Hall")
    await ask("POST", "/admin/devices", {"id": pairing["id"], "name": "Hall"})
    path = f"/admin/devices/{pairing['id']}"
    await ask("PATCH", path, {"name": "Den", "tags": ["downstairs"]})
    [device] = (await ask("GET", "/admin/devices"))["paired"]
    assert (device["name"], device["tags"]) == ("Den", ["downstairs"])
    assert (await ask("POST", f"{path}/key"))["key"]
    await ask("DELETE", f"{path}/key")
    await ask("DELETE", path)
    button = await ask("POST", "/admin/devices", {"name": "Button"})
    assert button["key"]


async def test_admin_adds_a_store(portal, browser, hass_access_token):
    if "data" in await portal.call("GET", "/portal"):
        pytest.skip("Portal 0.4 has no stores")
    admin = await browser(hass_access_token)
    response = await admin.request("POST", "/stores", OWN, json={"name": "Shopping"})
    assert response.status == 201, await response.text()
    await portal.call("DELETE", f"/admin/stores/{(await response.json())['id']}")


async def test_add_device_shows_home_assistants_address(
    has_devices, browser, hass_access_token
):
    """Portal only knows its own address, which screens may not reach."""
    admin = await browser(hass_access_token)
    response = await admin.request("GET", "/admin/screens", {**OWN, "Host": "ha.example:8123"})
    assert response.status == 200, await response.text()
    info = await response.json()
    assert info["url"] == "http://ha.example:8123/portal"
    assert info["qr"].startswith("data:image/svg+xml") and "available" in info
    other = await admin.request("GET", "/admin/screens", {**OWN, "Host": "other.example"})
    assert (await other.json())["qr"] != info["qr"]
    assert (await admin.get("/admin/screens", {"X-API-Key": "wrong"})).status == 401


async def test_image_links_have_home_assistants_address(
    portal, has_devices, browser, hass_access_token
):
    """Made in Admin, a link works on a device that only reaches Home Assistant."""
    admin = await browser(hass_access_token)
    headers = {**OWN, "Host": "ha.example:8123"}

    async def ask(path, status, body=None):
        response = await admin.request("POST", path, headers, json=body)
        assert response.status == status, await response.text()
        return await response.json()

    image = {"width": 800, "height": 480}
    made = await ask("/admin/screens", 201, {"name": "Frame", "image": image})
    assert made["name"] == "Frame"
    renewed = await ask(f"/admin/screens/{made['id']}/link", 200)
    paths = []
    for url in (made["url"], renewed["url"]):
        start, path = url[: len("http://ha.example:8123")], url[len("http://ha.example:8123") :]
        assert start == "http://ha.example:8123"
        assert re.fullmatch(r"/portal/screen/[\w-]{43}\.jpg", path)
        paths.append(path)
    # Portal knows the new link, and cannot draw without Chromium. The old one is gone.
    statuses = [(await admin.client.get(path)).status for path in paths]
    assert statuses == [404, 503]
    # What goes wrong is told as Portal tells it.
    response = await admin.request("POST", "/admin/screens", headers, json={"name": "Frame"})
    assert response.status == 422 and "detail" in await response.json()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        *(("POST", "/admin/screens"), ("GET", "/admin/screens/cast")),
        *(("POST", "/admin/screens/x/link"), ("POST", "/admin/screens/x/show")),
    ],
)
async def test_image_screens_reach_portal(browser, hass_access_token, method, path):
    """What these do depends on Chromium and the network, so this only looks at the way there."""
    admin = await browser(hass_access_token)
    with patch(
        f"custom_components.{DOMAIN}.screen.PortalPageView._fetch", return_value=web.Response()
    ) as fetch:
        assert (await admin.request(method, path, OWN)).status == 200
    assert fetch.call_args.args[2] == path


@pytest.mark.parametrize(
    "path",
    [
        *("/admin/viewers", "/admin/keys", "/admin/stores", "/events", "/portal/history"),
        *("/files/secret.png", "/stores/x"),
    ],
)
async def test_portal_still_wants_its_key(portal, browser, hass_access_token, path):
    if "stores" in path and "data" in await portal.call("GET", "/portal"):
        pytest.skip("Portal 0.4 has no stores")
    admin = await browser(hass_access_token)
    for headers in ({}, {"X-API-Key": "wrong"}):
        response = await admin.get(path, headers)
        assert response.status == 401 and "Set-Cookie" not in response.headers
        # It is Portal that refuses, so signing in again would not help.
        assert "X-Login-Needed" not in response.headers


async def test_a_limited_key_is_not_lent(portal, setup, hass_client_no_auth, hass_access_token):
    viewer, _ = await portal.pair("Hall")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    await setup(key["key"])
    admin = Browser(await hass_client_no_auth())
    await admin.login(hass_access_token)
    assert '"home-assistant"' not in await (await admin.get("/admin")).text()
    assert (await admin.get("/portal/history", OWN)).status == 401
    assert (await admin.get("/admin/viewers", KEY)).status == 200


async def test_previews_only_reach_their_files(browser, hass_access_token):
    admin = await browser(hass_access_token)
    page = await (await admin.get("/admin")).text()
    address = page.split('pageBase = "')[1].split('"')[0].removeprefix(BASE)
    assert address.startswith("/page-") and admin.cookie["Cookie"].split("=")[1] not in address
    # A preview has no cookie, and gets no key either.
    admin.cookie = {}
    for key in ({}, OWN, KEY):
        response = await admin.get(f"{address}/files/a.png", key)
        assert response.status == 401 and "X-Login-Needed" not in response.headers
    for path in ("/admin", "/admin/viewers", "/events", "/portal/history"):
        assert (await admin.get(address + path, OWN)).status == 404


@pytest.mark.parametrize(
    "path",
    [
        *("/", "/mcp", "/portal", "/files", "/openapi.json", "/docs", "//example.com"),
        *("/admin/other", "/_app/%2e%2e/mcp"),
    ],
)
async def test_only_what_its_page_needs(browser, hass_access_token, path):
    admin = await browser(hass_access_token)
    url = URL(f"{admin.client.make_url('/')}".rstrip("/") + BASE + path, encoded=True)
    response = await admin.client.session.get(url, headers={**admin.cookie, **KEY})
    assert response.status in (400, 404)


async def test_other_sites_and_networks(browser, hass_access_token):
    admin = await browser(hass_access_token)
    response = await admin.request(
        "POST", "/admin/keys", {**OWN, "Origin": "https://evil.example"}, json={"name": "x"}
    )
    assert response.status == 403
    for name, value in (("is_local", False), ("is_cloud_connection", True)):
        with patch(f"custom_components.{DOMAIN}.screen.{name}", return_value=value):
            for path in ("/admin", "/admin/viewers"):
                response = await admin.get(path, OWN)
                assert response.status == 403 and "home network" in await response.text()
            assert (await admin.login(hass_access_token)).status == 403


@pytest.mark.parametrize("end", ["revoked", "demoted", "deactivated"])
async def test_the_end_of_a_login(hass, portal, browser, no_ban, hass_access_token, end):
    admin = await browser(hass_access_token)
    token = hass.auth.async_validate_access_token(hass_access_token)
    await hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    stream = await admin.get("/portal/history/events?admin=true", OWN)
    async with asyncio.timeout(5):
        assert stream.status == 200 and await stream.content.readline()
    if end == "revoked":
        hass.auth.async_remove_refresh_token(token)
    elif end == "demoted":
        await hass.auth.async_update_user(token.user, group_ids=[GROUP_ID_READ_ONLY])
    else:
        await hass.auth.async_deactivate_user(token.user)

    assert (await admin.get("/admin/viewers", OWN)).status == 401
    assert (await admin.get("/admin")).headers["X-Login-Needed"]
    assert (await admin.login(refresh=token.token)).status in (401, 403)
    # What is open gets nothing more.
    viewer, _ = await portal.pair("After signing out")
    async with asyncio.timeout(20):
        assert b"After signing out" not in await stream.content.read()


async def test_a_login_that_cannot_be_renewed(hass, browser, no_ban, hass_access_token):
    """As one from a trusted network, on another network."""
    admin = await browser(hass_access_token)
    with patch.object(hass.auth, "async_validate_refresh_token", side_effect=InvalidAuthError):
        assert (await admin.get("/admin/viewers", OWN)).status == 401
    assert (await admin.get("/admin/viewers", OWN)).status == 200


async def test_not_connected(hass, hass_client_no_auth, hass_access_token):
    assert await async_setup_component(hass, DOMAIN, {})
    admin = Browser(await hass_client_no_auth())
    assert (await admin.login(hass_access_token)).status == 204
    assert (await admin.get("/admin")).status == 503


async def test_area_tag_follows_screen(
    hass, portal, setup, has_devices, browser, hass_access_token
):
    """Area changes on a screen device update its tag in Portal, preserving admin tags."""
    admin = await browser(hass_access_token)

    async def ask(method, path, body=None):
        response = await admin.request(method, path, OWN, json=body)
        assert response.status < 300, f"{method} {path}: {await response.text()}"
        return await response.json()

    # Add a screen and put it in an area.
    pairing, _ = await portal.ask("Kitchen")
    await ask("POST", "/admin/devices", {"id": pairing["id"], "name": "Kitchen"})
    path = f"/admin/devices/{pairing['id']}"
    await ask("PATCH", path, {"tags": ["admin-tag"]})
    [device] = (await ask("GET", "/admin/devices"))["paired"]
    assert "admin-tag" in device["tags"]
    portal_device_id = device["id"]

    # Trigger coordinator refresh to create HA device.
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    coordinator = entry.runtime_data.coordinator
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # The integration should sync the area as a tag.
    # Create an area and move the device there.
    area_registry = ar.async_get(hass)
    area = area_registry.async_get_or_create("Living Room")
    device_registry = dr.async_get(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    ha_device = device_registry.async_get_device_by_identifier(
        (DOMAIN, portal_device_id), entry.entry_id
    )
    assert ha_device
    device_registry.async_update_device(ha_device.id, area_id=area.id)

    # Wait for the coordinator to sync the tag.
    await asyncio.sleep(0.5)

    [device] = (await ask("GET", "/admin/devices"))["paired"]
    # Admin tag should still be there.
    assert "admin-tag" in device["tags"]
    # Area tag should be added.
    assert f"ha:area:{area.id}" in device["tags"]

    # Move to another area.
    area2 = area_registry.async_get_or_create("Bedroom")
    device_registry.async_update_device(ha_device.id, area_id=area2.id)
    await asyncio.sleep(0.5)

    [device] = (await ask("GET", "/admin/devices"))["paired"]
    # Old area tag should be gone, new one present.
    assert f"ha:area:{area.id}" not in device["tags"]
    assert f"ha:area:{area2.id}" in device["tags"]
    assert "admin-tag" in device["tags"]

    # Remove area.
    device_registry.async_update_device(ha_device.id, area_id=None)
    await asyncio.sleep(0.5)

    [device] = (await ask("GET", "/admin/devices"))["paired"]
    assert not any(t.startswith("ha:area:") for t in device["tags"])
    assert "admin-tag" in device["tags"]
