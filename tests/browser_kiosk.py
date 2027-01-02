"""What the Kiosk Satellite plugin reads from Portal's viewer, in a browser with a real Portal.

    ./test.sh --browser
"""

import asyncio
from pathlib import Path

from playwright.async_api import expect

from custom_components.openwebui_portal import pages

from .browser_admin import home, login, unconnected_home  # noqa: F401
from .test_admin import no_ban  # noqa: F401

SCRIPT = (Path(__file__).parents[1] / "kiosk-satellite/assets/state.js").read_text()


async def read(page, kind, popups=0):
    """Wait until the plugin would see this. Return the connection, the element and the hash."""
    for _ in range(150):
        seen, *rest, count = (await page.evaluate(SCRIPT)).split("|")
        if (seen, int(count)) == (kind, popups):
            return rest
        await asyncio.sleep(0.1)
    raise AssertionError(f"expected {kind} with {popups} pop-ups, got {seen} with {count}")


async def test_the_kiosk_plugin_sees_what_portal_shows(portal, home):  # noqa: F811
    """It finds things by Portal's own labels, which Portal can change."""
    context = await home.context()
    page = await context.new_page()
    await page.goto(f"{home.url}/portal")
    await read(page, "code")
    [viewer] = (await portal.call("GET", "/admin/devices"))["pending"]
    await portal.call("POST", "/admin/devices", {"id": viewer["id"], "name": "Kiosk"})
    await read(page, "empty")

    async def show(content, **options):
        await portal.call("POST", "/portal", {"content": content, **options}, device=viewer["id"])

    await show("<p>Morning")
    connection, element, content = await read(page, "page")
    assert [connection, element, content] == await read(page, "page")

    for html in (
        pages.message_overlay("Dinner"),
        pages.timer_overlay([]),
        pages.camera_overlay("Door", {}),
    ):
        await show(html, overlay=True, overlay_id="test", duration=60)
        await read(page, "page", popups=1)
        await show(None, overlay=True, overlay_id="test")
        await read(page, "page")
    # As the checks for a frozen screen and announcements are.
    await show("<script>portal.onstate = () => {}</script>", overlay=True, overlay_id="test")
    await expect(page.locator('iframe[title="Agent overlay"]')).to_have_count(1)
    await read(page, "page")
    await show(None, overlay=True, overlay_id="test")

    # The same page, sent again, is another element in the same connection.
    await show("<p>Morning")
    await asyncio.sleep(0.5)
    again = await read(page, "page")
    assert again[0] == connection and again[1] != element and again[2] == content

    home.drop_connections()
    await asyncio.sleep(0.5)
    restored = await read(page, "page")
    assert restored[0] != connection and restored[1] != again[1] and restored[2] == content

    await show(None)
    await read(page, "empty")
    # Instead of a clock, the kiosk's dashboard shows through.
    await expect(page.locator("main time")).to_be_hidden()
    await expect(page.locator("body")).to_have_css("background-color", "rgba(0, 0, 0, 0)")
