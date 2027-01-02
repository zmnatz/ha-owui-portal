"""Signing in to Admin, in a browser with a real Portal and Home Assistant's own frontend.

    ./test.sh --browser

That gets Chromium and the frontend, which this needs. A normal test run skips
this file, because of its name. More arguments go to pytest, and PORTAL_COMMAND
works here too.
"""

import base64
import json
import re
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.setup import async_setup_component
from playwright.async_api import async_playwright, expect
from yarl import URL

from .conftest import ADMIN, DOMAIN, Portal, serve
from .test_admin import BASE, OWN, no_ban  # noqa: F401
from .test_app import app, connect

# Nothing that these browsers do may count as a failed login.
pytestmark = pytest.mark.usefixtures("no_ban")

PASSWORD = "correct horse"
SIGN_IN = "Sign in with Home Assistant"
NEEDS_LOGIN = "Portal's Admin needs a Home Assistant login."
NOT_ADMIN = "this login is not one"
ENDED = "Your Home Assistant login has ended."
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)

expect.set_options(timeout=15_000)


class Tab:
    """A tab for Admin, and the browser that it is in."""

    def __init__(self, url, context, page):
        self.url, self.context, self.page = url, context, page
        self.requests = []
        page.on("request", self.requests.append)
        self.button = page.get_by_role("button", name=SIGN_IN)
        self.key = page.get_by_label("Admin API key", exact=True)

    async def open(self):
        await self.page.goto(f"{self.url}/portal/admin")

    async def shows_admin(self):
        await expect(self.page.get_by_role("navigation", name="Admin navigation")).to_be_visible()

    async def says(self, text):
        """Wait for the sign-in page with a message."""
        await expect(self.page.locator("#text")).to_contain_text(text)
        await expect(self.button).to_be_visible()

    async def opened_by(self, link, **options):
        """Click a link that opens a new tab, and return that tab."""
        async with self.context.expect_page() as opened:
            await link.click(**options)
        return Tab(self.url, self.context, await opened.value)

    async def log_in(self, name):
        """Fill in Home Assistant's own login page."""
        await self.page.get_by_role("textbox", name="Username").fill(name)
        await self.page.get_by_role("textbox", name="Password").fill(PASSWORD)
        await self.page.get_by_role("button", name="Log in").click()

    async def sign_out(self):
        """Sign out, which loads the page again."""
        async with self.page.expect_event("load"):
            await self.page.get_by_role("button", name="Sign out").click()
        await expect(self.key).to_be_visible()

    def sent(self, path):
        """Return the requests to a path of Home Assistant."""
        return [request for request in self.requests if URL(request.url).path == path]

    def keys(self):
        """Return the keys that the page sent."""
        return {request.headers.get("x-api-key") for request in self.requests} - {None}


class Home:
    """Home Assistant, as browsers find it."""

    def __init__(self, client, browser):
        self._server, self._browser = client.server, browser
        self.url = str(client.make_url("/")).rstrip("/")

    async def context(self, **options):
        """Open a new browser."""
        context = await self._browser.new_context(**options)
        context.set_default_timeout(15_000)
        return context

    async def signed_in(self, token):
        """Open a new browser which keeps a login as the frontend does."""
        kept = [{"name": "hassTokens", "value": json.dumps({"refresh_token": token})}]
        state = {"cookies": [], "origins": [{"origin": self.url, "localStorage": kept}]}
        return await self.context(storage_state=state)

    async def tab(self, token=None):
        """Open Admin in a new browser, which may keep a login."""
        context = await (self.signed_in(token) if token else self.context())
        tab = Tab(self.url, context, await context.new_page())
        await tab.open()
        return tab

    def drop_connections(self):
        for connection in self._server.handler.connections:
            connection.transport.abort()


@pytest.fixture
async def unconnected_home(request, hass, local_auth, hass_client_no_auth):
    """Start Home Assistant with its frontend, and a browser to open it in.

    A test can give the components to start as this fixture's parameter.
    """
    components = getattr(request, "param", ("frontend", "config", "media_player", DOMAIN))
    for name in ("admin", "readonly"):
        local_auth.data.add_auth(name, PASSWORD)
    onboarding = "homeassistant.components.onboarding.async_is_onboarded"
    with patch(onboarding, return_value=True):
        # All before the server starts, which takes no more static files after that.
        for component in components:
            assert await async_setup_component(hass, component, {})
        client = await hass_client_no_auth()
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            yield Home(client, browser)
            await browser.close()


@pytest.fixture
async def home(unconnected_home, setup):
    """Connect Home Assistant to Portal too."""
    await setup()
    return unconnected_home


@pytest.fixture
def login(hass, hass_access_token):
    """The refresh token of an administrator's login."""
    return hass.auth.async_validate_access_token(hass_access_token)


@pytest.fixture
def reader_login(hass, hass_read_only_access_token):
    """The refresh token of a login that is not an administrator's."""
    return hass.auth.async_validate_access_token(hass_read_only_access_token)


@pytest.fixture
async def admin(home, login):
    """A browser where Admin is open, with an administrator's login."""
    tab = await home.tab(login.token)
    await tab.shows_admin()
    return tab


# Signing in


async def test_a_login_that_the_browser_keeps(admin):
    assert not admin.sent("/auth/authorize")


async def test_the_button(home, login):
    tab = await home.tab()
    await tab.says(NEEDS_LOGIN)
    await tab.button.click()
    await tab.log_in("admin")
    await tab.shows_admin()
    assert tab.page.url == f"{home.url}{BASE}/admin"
    assert len(login.user.refresh_tokens) == 2


async def test_a_code_with_the_wrong_state(home, login):
    tab = await home.tab()
    await tab.button.click()
    await tab.page.wait_for_url("**/auth/authorize?*")
    # Another site sends the browser here with a code that is good.
    await tab.page.goto(str(URL(tab.page.url).update_query(state="wrong")))
    await tab.log_in("admin")
    await tab.says(NEEDS_LOGIN)
    [answer] = [request for request in tab.requests if "code=" in request.url and BASE in request.url]
    assert URL(answer.url).query["state"] == "wrong"
    assert not tab.sent("/auth/token") and "code=" not in tab.page.url


async def test_a_kept_login_that_is_not_an_administrators(hass, home, reader_login):
    tab = await home.tab(reader_login.token)
    await tab.says(NOT_ADMIN)
    # It is the frontend's.
    assert hass.auth.async_get_refresh_token(reader_login.id)


async def test_the_button_with_a_login_that_is_not_an_administrators(home, reader_login):
    tab = await home.tab()
    await tab.button.click()
    await tab.log_in("readonly")
    await tab.says(NOT_ADMIN)
    assert len(tab.sent("/auth/token")) == 1
    assert list(reader_login.user.refresh_tokens) == [reader_login.id]


async def test_a_login_that_has_ended(hass, home, login):
    hass.auth.async_remove_refresh_token(login)
    tab = await home.tab(login.token)
    await tab.says(ENDED)


# Staying signed in


async def test_portal_restarts(hass, unconnected_home, portal, login, tmp_path):
    with serve(tmp_path) as url:
        entry = await connect(hass, app(url))
        tab = await unconnected_home.tab(login.token)
        await tab.shows_admin()
    try:
        # Without Portal, Admin goes back to its form.
        await expect(tab.key).to_be_visible()
        with serve(tmp_path, port=URL(url).port) as url:
            await Portal(url, portal.session).pair("After the restart")
            await expect(tab.page.get_by_text("After the restart").first).to_be_attached()
            await tab.shows_admin()
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


async def test_home_assistant_forgets_its_cookies(home, admin):
    [cookie] = await admin.context.cookies(f"{home.url}{BASE}")
    # After a restart, the browser has a cookie that Home Assistant does not know.
    await admin.context.add_cookies([{**cookie, "value": "forgotten"}])
    async with admin.page.expect_response(
        lambda response: response.request.method == "POST" and response.url == home.url + BASE
    ) as answer:
        home.drop_connections()
    assert (await answer.value).status == 204
    await admin.shows_admin()
    assert [cookie] == await admin.context.cookies(f"{home.url}{BASE}")


async def test_the_login_is_revoked(hass, portal, login, admin):
    hass.auth.async_remove_refresh_token(login)
    # Something for Portal to tell Admin, which ends its event stream.
    await portal.pair("Hall")
    await admin.says(ENDED)


# The key


async def test_the_key_is_not_in_the_page(admin):
    assert admin.keys() == {OWN["X-API-Key"]}
    kept = await admin.page.evaluate("JSON.stringify([{ ...localStorage }, { ...sessionStorage }])")
    assert ADMIN not in kept and ADMIN not in await admin.page.content()


async def test_signing_out(admin):
    await admin.page.clock.install()
    await admin.sign_out()
    # Long enough to fill in the key many times.
    await admin.page.clock.run_for(10_000)
    await expect(admin.key).to_be_visible()
    await expect(admin.key).to_have_value("")
    await admin.page.reload()
    await admin.shows_admin()


async def test_a_typed_key(admin):
    await admin.sign_out()
    admin.requests.clear()
    await admin.key.press_sequentially(ADMIN)
    await admin.key.press("Enter")
    await admin.shows_admin()
    assert admin.keys() == {ADMIN}


async def test_a_typed_key_is_left_alone(admin):
    """When the form is back without signing out, and is being filled in."""
    await admin.page.clock.install()
    events = "**/portal/history/events?*"
    await admin.page.route(events, lambda route: route.abort())
    await admin.page.reload()
    # The first try is over, and the next one is a few seconds away.
    await expect(admin.page.get_by_text("Could not load saved screens")).to_be_visible()
    await expect(admin.key).to_be_enabled()
    await admin.key.press("ControlOrMeta+a")
    await admin.key.press_sequentially(ADMIN)
    # Long enough to fill in the key again.
    await admin.page.clock.run_for(10_000)
    await expect(admin.key).to_have_value(ADMIN)
    await admin.page.unroute(events)
    admin.requests.clear()
    await admin.key.press("Enter")
    await admin.shows_admin()
    assert admin.keys() == {ADMIN}


async def test_an_old_key_from_a_password_manager(home, login):
    tab = await home.tab()
    await tab.context.add_init_script("""
      new MutationObserver((_, observer) => {
        const input = document.querySelector('form #key');
        if (!input) return;
        observer.disconnect();
        input.value = 'old-key';
        input.dispatchEvent(new Event('input', { bubbles: true }));
        window.filledIn = true;
      }).observe(document, { childList: true, subtree: true });
    """)
    await tab.button.click()
    await tab.log_in("admin")
    await tab.shows_admin()
    assert await tab.page.evaluate("window.filledIn")


# What Admin can do


async def test_adding_devices(home, portal, admin):
    """Portal's own dialogs, which ask for whatever the version at hand needs."""
    page = admin.page
    await page.get_by_role("button", name="Devices", exact=True).click()
    await page.get_by_role("button", name="Add device").first.click()
    dialog = page.get_by_role("dialog")
    await dialog.get_by_role("button", name="Browser").click()
    await expect(dialog.get_by_text(f"{home.url}/portal", exact=True)).to_be_visible()
    await dialog.get_by_role("button", name="Back").click()
    await dialog.get_by_role("button", name="No screen").click()
    await dialog.get_by_label("Device name").fill("Doorbell button")
    await dialog.get_by_role("button", name="Create").click()
    await expect(dialog.get_by_label("Key", exact=True)).to_have_value(re.compile("^od_"))
    [device] = (await portal.call("GET", "/admin/devices"))["paired"]
    assert device["name"] == "Doorbell button"


async def approves_from_the_screen(home, portal, context, sign_in=None):
    """Open a screen in a browser, follow its link to Admin, and approve it there."""
    screen = Tab(home.url, context, await context.new_page())
    await screen.page.goto(f"{home.url}/portal")
    code = screen.page.get_by_text(re.compile(r"^\d{3} \d{3}$"))
    await expect(code).to_be_visible()
    number = await code.inner_text()
    admin = await screen.opened_by(screen.page.get_by_role("link", name="Portal Admin → Devices"))
    if sign_in:
        await sign_in(admin)
    await admin.shows_admin()
    await expect(admin.page.get_by_text(number)).to_be_visible()
    await admin.page.get_by_role("button", name="Approve").click()
    await expect(code).to_be_hidden()
    assert len((await portal.call("GET", "/admin/devices"))["paired"]) == 1


async def test_a_screen_links_to_admin(home, portal):
    async def sign_in(admin):
        await admin.button.click()
        await admin.log_in("admin")

    await approves_from_the_screen(home, portal, await home.context(), sign_in)


async def test_a_screen_links_to_admin_for_who_is_signed_in(home, portal, login):
    await approves_from_the_screen(home, portal, await home.signed_in(login.token))


async def test_a_screen_links_to_admin_when_its_link_stays_as_it_is(home, portal, login):
    """The screen's script did not move the link, such as on a page from before an update."""
    with patch("custom_components.openwebui_portal.screen._MOVE_ADMIN_LINK", ""):
        await approves_from_the_screen(home, portal, await home.signed_in(login.token))


async def opens_the_viewer(tab, link):
    """Click a link to Portal, middle-click it, and check the address that the browser has for it."""
    await expect(link).to_be_visible()
    for options in ({}, {"button": "middle"}):
        page = (await tab.opened_by(link, **options)).page
        await page.wait_for_url(f"{tab.url}/api/{DOMAIN}/screen/")
        await page.close()
    assert await link.evaluate("(link) => link.href") == f"{tab.url}/portal"


async def test_the_logo_opens_the_viewer(admin):
    # Open Portal viewer before 0.7.
    await opens_the_viewer(admin, admin.page.get_by_role("link", name=re.compile("^Open Portal( viewer)?$")))


async def test_the_list_of_devices_opens_the_viewer(hass, unconnected_home, login, tmp_path):
    """Portal has this link while no device is there. In 0.8, only without approval."""
    with serve(tmp_path, approval=False) as url:
        entry = await connect(hass, app(url))
        try:
            tab = await unconnected_home.tab(login.token)
            await tab.shows_admin()
            await tab.page.get_by_role("button", name=re.compile("^(Devices|Viewers)$")).click()
            await opens_the_viewer(tab, tab.page.get_by_role("link", name="Open Portal to connect a"))
        finally:
            await hass.config_entries.async_unload(entry.entry_id)


# Previews


@pytest.fixture
async def preview(home, portal, login):
    """Return a function that saves a page in Portal, and opens it in Admin."""

    async def open_page(body):
        page = f"<!doctype html><html><head><title>Photo</title></head><body>{body}</body></html>"
        await portal.call("POST", "/portal/history", {"content": page})
        tab = await home.tab(login.token)
        await tab.shows_admin()
        await tab.page.get_by_role("button", name=re.compile("^Photo")).first.click()
        return tab, tab.page.frame_locator("iframe")

    yield open_page
    await portal.call("DELETE", "/portal/history")


async def test_a_preview_with_a_shared_file(portal, preview):
    form = aiohttp.FormData()
    form.add_field("file", PIXEL, filename="pixel.png")
    async with portal.session.post(
        f"{portal.url}/files", data=form, headers={"X-API-Key": ADMIN}
    ) as response:
        assert response.status == 201, await response.text()
    try:
        tab, frame = await preview('<img alt="Pixel" src="/files/pixel.png">')
        # Admin gets it with its key, and hands it to the preview.
        await expect(frame.get_by_alt_text("Pixel")).to_have_js_property("naturalWidth", 1)
        assert tab.keys() == {OWN["X-API-Key"]}
    finally:
        await portal.call("DELETE", "/files/pixel.png")


async def test_a_preview_gets_data_at_the_address_of_its_login(home, preview):
    tab, frame = await preview(
        """<p></p><script>
        fetch("/proxy?url=https%3A%2F%2F127.0.0.1%2F").then((response) => response.text())
          .then((text) => { document.querySelector("p").textContent = text; });
        </script>"""
    )
    # Portal lets the preview in, and then refuses this host. That needs no internet.
    await expect(frame.locator("p")).to_contain_text("Public addresses only")
    requests = [request for request in tab.requests if "/proxy?" in request.url]
    assert requests
    [cookie] = await tab.context.cookies(f"{home.url}{BASE}")
    for request in requests:
        assert re.fullmatch(rf"{BASE}/page-[\w-]{{40,}}/proxy", URL(request.url).path)
        assert cookie["value"] not in request.url
        headers = await request.all_headers()
        assert "cookie" not in headers and "x-api-key" not in headers
