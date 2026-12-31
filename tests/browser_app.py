"""The ways into Admin that start in Home Assistant's own frontend, with a real Portal.

    ./test.sh --browser

There is no Supervisor here. For "Open Web UI", this stands in for it: it registers
the app's panel, answers what that panel asks about the app, and serves the page of
portal/ingress.py at an address of Home Assistant, where the Supervisor would pass it
on from the app. The panel that frames the page is the frontend's own.
"""

from unittest.mock import patch

import probatio
import pytest
from aiohttp import web
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.setup import async_setup_component
from playwright.async_api import expect

from portal.ingress import PAGE

from .browser_admin import Tab, login, unconnected_home  # noqa: F401
from .conftest import ADMIN, DOMAIN
from .test_admin import no_ban  # noqa: F401
from .test_app import app, connect

# The user "admin" is there once it has a login.
pytestmark = pytest.mark.usefixtures("no_ban", "login")

SLUG = "abc_portal"
NAME = "Open WebUI Portal"
INGRESS = "/api/hassio_ingress/a-token/"
SESSION = "a-session"


class IngressView(HomeAssistantView):
    """The app's page, at an address like the one that the Supervisor gives it."""

    name = "test:ingress"
    url = INGRESS
    requires_auth = False

    async def get(self, request):
        return web.Response(body=PAGE, content_type="text/html", charset="utf-8")


@websocket_api.websocket_command(
    {probatio.Required("type"): "supervisor/ingress/info", probatio.Required("slug"): SLUG}
)
@websocket_api.callback
def ingress_info(hass, connection, msg):
    """Tell the frontend about the app, before it frames the app's page."""
    app_info = {
        "name": NAME,
        "slug": SLUG,
        "version": "1.0.0",
        "state": "started",
        "ingress_url": INGRESS,
    }
    connection.send_result(msg["id"], app_info)


@websocket_api.websocket_command(
    {probatio.Required("type"): "supervisor/ingress/session", probatio.Required("slug"): SLUG}
)
@websocket_api.callback
def ingress_session(hass, connection, msg):
    connection.send_result(msg["id"], {"session": SESSION})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "supervisor/ingress/validate_session",
        probatio.Required("session"): SESSION,
    }
)
@websocket_api.callback
def ingress_validate_session(hass, connection, msg):
    connection.send_result(msg["id"])


async def sign_in(home, path, *, keep):
    """Open a page of Home Assistant in a new browser, and sign in as an administrator."""
    context = await home.context()
    tab = Tab(home.url, context, await context.new_page())
    await tab.page.goto(home.url + path)
    keep_login = tab.page.get_by_role("checkbox", name="Keep me logged in")
    await expect(keep_login).to_be_checked()
    if not keep:
        # An icon covers the checkbox itself.
        await tab.page.get_by_text("Keep me logged in").click()
        await expect(keep_login).not_to_be_checked()
    await tab.log_in("admin")
    await tab.page.wait_for_url(f"{home.url}{path}*")
    return tab


@pytest.fixture(autouse=True)
async def ingress(hass):
    """Serve the app's page. Before the server starts, which takes no more addresses after that."""
    assert await async_setup_component(hass, "http", {})
    hass.http.register_view(IngressView())


@pytest.fixture
async def entry(hass, portal, unconnected_home):  # noqa: F811
    """The entry of a Portal that runs as the app."""
    entry = await connect(hass, app(portal.url))
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.fixture
def open_web_ui(hass, unconnected_home):  # noqa: F811
    """Return a function that opens the app's page, with a login that is only in memory."""
    for command in (ingress_info, ingress_session, ingress_validate_session):
        websocket_api.async_register_command(hass, command)
    # As Home Assistant does for the panel of an app.
    frontend.async_register_built_in_panel(
        hass, "app", NAME, "mdi:monitor-dashboard", frontend_url_path=SLUG, config={"addon": SLUG}
    )

    async def open_page():
        tab = await sign_in(unconnected_home, f"/{SLUG}", keep=False)
        page = tab.page.frame_locator(f'iframe[title="{NAME}"]')
        await expect(page.get_by_role("link", name="Open Admin in a new tab")).to_be_visible()
        assert not await tab.page.evaluate("localStorage.getItem('hassTokens')")
        return tab, page

    return open_page


def admin_in(page):
    return page.frame_locator("""iframe[title="Portal's Admin"]""")


async def test_open_web_ui(entry, open_web_ui):
    tab, page = await open_web_ui()
    navigation = admin_in(page).get_by_role("navigation", name="Admin navigation")
    await expect(navigation).to_be_visible()

    new = await tab.opened_by(page.get_by_role("link", name="Open Admin in a new tab"))
    await new.shows_admin()


@pytest.mark.parametrize("unconnected_home", [("frontend",)], indirect=True)
async def test_open_web_ui_without_the_integration(open_web_ui):
    _, page = await open_web_ui()
    await expect(page.locator("#text")).to_contain_text("Add the Open WebUI Portal integration")


async def test_open_web_ui_while_portal_is_not_connected(open_web_ui):
    _, page = await open_web_ui()
    # The first time, Admin's own page signs in, and then says it.
    await expect(admin_in(page).get_by_text("Portal is not connected.")).to_be_visible()
    # From then on, the app's page gets the answer itself.
    await page.locator("body").evaluate("() => { setTimeout(() => location.reload()); }")
    await expect(page.locator("#text")).to_contain_text("Portal is not connected.")


async def test_open_web_ui_away_from_home(entry, open_web_ui):
    with patch(f"custom_components.{DOMAIN}.screen.is_local", return_value=False):
        _, page = await open_web_ui()
        await expect(page.locator("#text")).to_contain_text("only opens on your home network")


async def test_configure_links_to_admin(entry, unconnected_home):  # noqa: F811
    path = f"/config/integrations/integration/{DOMAIN}"
    # A new tab only has a login that the browser keeps.
    tab = await sign_in(unconnected_home, path, keep=True)
    await tab.page.get_by_role("button", name="Configure", exact=True).click()
    await tab.page.get_by_text("Open Portal's Admin page").click()
    await expect(tab.page.get_by_text(ADMIN, exact=True)).to_be_visible()
    new = await tab.opened_by(tab.page.get_by_role("link", name="Admin", exact=True))
    await new.shows_admin()
