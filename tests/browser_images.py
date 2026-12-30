"""Image screens, which Portal draws with a real Chromium.

    ./test.sh --browser
"""

import asyncio
import base64
import re
import struct
from pathlib import Path

import pytest
from homeassistant.helpers import entity_registry as er
from playwright.async_api import async_playwright, expect
from yarl import URL

from custom_components.openwebui_portal import cameras

from .browser_admin import login, unconnected_home  # noqa: F401
from .conftest import DOMAIN, Portal, serve
from .test_app import app, connect
from .test_cameras import Doorbell, add, overlays, show  # noqa: F401
from .test_setup import make, state

# A green pixel, which fills a camera's place on the page.
GREEN = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNg+M/wHwAEAQH/7yMK/gAAAABJRU5ErkJggg=="
)


class Green(Doorbell):
    """A camera that only sees green."""

    def __init__(self):
        super().__init__()
        self.content_type = "image/png"

    async def async_camera_image(self, width=None, height=None):
        return GREEN


def chromium(playwright, folder):
    """Return a Chromium for Portal: the one that test.sh installs, without its sandbox.

    Playwright also runs it so, because not every system lets it make one.
    """
    [version] = re.findall(r"chromium-(\d+)", playwright.chromium.executable_path)
    installed = Path(playwright.chromium.executable_path.partition("chromium-")[0])
    shells = installed.glob(f"chromium_headless_shell-{version}/*/*")
    [shell] = [path for path in shells if re.fullmatch("(chrome-)?headless[-_]shell", path.name)]
    launcher = folder / "chromium"
    launcher.write_text(f'#!/bin/sh\nexec "{shell}" --no-sandbox "$@"\n')
    launcher.chmod(0o755)
    return str(launcher)


@pytest.fixture
async def drawing(hass, portal, has_devices, tmp_path):
    """Connect Home Assistant to a Portal that can draw. Return it, and a browser to look with."""
    async with async_playwright() as playwright:
        with serve(tmp_path, chromium=chromium(playwright, tmp_path)) as url:
            entry = await connect(hass, app(url))
            browser = await playwright.chromium.launch()
            yield Portal(url, portal.session), await browser.new_page(), entry
            await browser.close()
            await hass.config_entries.async_unload(entry.entry_id)


async def turns_green(page, client, path, wanted=True):
    """Ask for pictures, as a device does, until one is green or no longer is."""
    async with asyncio.timeout(10):
        while await is_green(page, await (await client.get(path)).read()) != wanted:
            await asyncio.sleep(0.5)


async def is_green(page, picture):
    """Tell whether the middle of a picture is green."""
    encoded = base64.b64encode(picture).decode()
    red, green, blue = await page.evaluate(
        """async (url) => {
          const image = new Image(); image.src = url; await image.decode();
          const canvas = document.createElement('canvas');
          canvas.width = image.width; canvas.height = image.height;
          const context = canvas.getContext('2d'); context.drawImage(image, 0, 0);
          return [...context.getImageData(image.width / 2, image.height / 2, 1, 1).data].slice(0, 3);
        }""",
        f"data:image/png;base64,{encoded}",
    )
    return green > 200 and red < 60 and blue < 60


async def test_a_picture_with_a_camera(hass, drawing, add, hass_client_no_auth):  # noqa: F811
    portal, page, entry = drawing
    frame, link = await portal.image_screen("Frame", width=320, height=240)
    path = f"/portal{URL(link).path}".replace(".jpg", ".png")
    client = await hass_client_no_auth()
    await add(Green())
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    response = await client.get(path)
    empty = await response.read()
    assert response.status == 200 and response.content_type == "image/png"
    assert struct.unpack(">II", empty[16:24]) == (320, 240)
    assert not await is_green(page, empty)
    unchanged = await client.get(path, headers={"If-None-Match": response.headers["ETag"]})
    assert unchanged.status == 304
    jpeg = await client.get(path.replace(".png", ".jpg"))
    assert jpeg.content_type == "image/jpeg" and (await jpeg.read())[:2] == b"\xff\xd8"

    # Now that it is drawn it counts as connected, and still has no speaker.
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor", frame, "connected") == "on"
    assert state(hass, "media_player", frame, "speaker") is None

    await show(hass, frame, seconds=60)
    await turns_green(page, client, path)
    await portal.call(
        "POST",
        "/portal",
        {"viewer": frame, "content": None, "overlay": True, "overlay_id": "home_assistant_camera"},
    )
    await turns_green(page, client, path, wanted=False)

    html = '<div data-camera="camera.front_door" style="position: fixed; inset: 0"></div>'
    await make(hass, frame, "Door", entities=["camera.front_door"], html=html)
    await turns_green(page, client, path)


async def test_a_screen_from_configure_draws_at_home_assistant(
    hass, drawing, hass_client_no_auth
):
    _, page, entry = drawing
    hass.config.internal_url = "http://ha.local:8123"
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "image_screen"}
    )
    assert form["step_id"] == "image_screen"
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"name": "Frame", "width": 320, "height": 240}
    )
    url = URL(result["description_placeholders"]["url"])
    assert url.host == "ha.local"
    # A device has no login.
    client = await hass_client_no_auth()
    response = await client.get(url.path)
    assert response.status == 200 and response.content_type == "image/jpeg"
    assert (await response.read())[:2] == b"\xff\xd8"


async def test_a_limited_key_learns_that_it_is_an_image_screen(
    hass, drawing, hass_client_no_auth
):
    """Which it only does while the screen is connected."""
    portal, _, entry = drawing
    frame, link = await portal.image_screen("Frame")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [frame]})
    registry = er.async_get(hass)
    registry.async_get_or_create("media_player", DOMAIN, f"{frame}_speaker", config_entry=entry)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "api_key": key["key"]}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    client = await hass_client_no_auth()
    assert (await client.get(f"/portal{URL(link).path}")).status == 200
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor", frame, "connected") == "on"
    assert not registry.async_get_entity_id("media_player", DOMAIN, f"{frame}_speaker")


async def test_a_link_from_admin(
    hass, portal, has_devices, unconnected_home, login, tmp_path, hass_client_no_auth  # noqa: F811
):
    """Copied from its dialog, it works on a device that only reaches Home Assistant."""
    async with async_playwright() as playwright:
        with serve(tmp_path, chromium=chromium(playwright, tmp_path)) as url:
            entry = await connect(hass, app(url))
            try:
                tab = await unconnected_home.tab(login.token)
                await tab.shows_admin()
                await tab.page.get_by_role("button", name="Devices", exact=True).click()
                await tab.page.get_by_role("button", name="Add device").first.click()
                dialog = tab.page.get_by_role("dialog")
                await dialog.get_by_role("button", name="Image link").click()
                await dialog.get_by_label("Device name").fill("Frame")
                await dialog.get_by_role("button", name="Create").click()
                field = dialog.locator("input[readonly]")
                await expect(field).to_have_value(
                    re.compile(rf"^{re.escape(unconnected_home.url)}/portal/screen/[\w-]+\.jpg$")
                )
                client = await hass_client_no_auth()
                response = await client.session.get(await field.input_value())
                assert response.status == 200 and response.content_type == "image/jpeg"
            finally:
                await hass.config_entries.async_unload(entry.entry_id)


async def test_a_page_that_goes_on_with_pictures(drawing):
    """When Home Assistant learns that a screen is an image screen after the page was sent."""
    _, page, _ = drawing
    script = Path(cameras.__file__).with_name("pages") / "camera.js"
    await page.set_content("<div id=box></div>")
    await page.add_script_tag(content=script.read_text())
    # A camera that takes its time to start.
    done = asyncio.Event()

    async def start_slowly(route):
        await done.wait()
        await route.abort()

    await page.route("http://127.0.0.1:1/**", start_slowly)
    picture = f"data:image/png;base64,{base64.b64encode(GREEN).decode()}"
    await page.evaluate("""() => {
      window.source = { home: 'http://127.0.0.1:1', image: '/x', video: [{ type: 'mjpeg', url: '/x?a' }] };
      haCamera(document.getElementById('box'), () => source);
    }""")
    await expect(page.locator("img")).to_have_attribute("src", re.compile("^http://127.0.0.1:1/x"))
    # It leaves a stream time to start, instead of asking for a new one every second.
    asked = await page.locator("img").get_attribute("src")
    await asyncio.sleep(2.5)
    assert await page.locator("img").get_attribute("src") == asked
    await page.evaluate("(image) => { source = { home: null, image, video: [] }; }", picture)
    await expect(page.locator("img")).to_have_attribute("src", picture, timeout=8000)
    # And the pictures after that.
    await page.evaluate("(image) => { source.image = image; }", picture + "#2")
    await expect(page.locator("img")).to_have_attribute("src", picture + "#2")
    assert await page.locator("img").count() == 1
    done.set()
    await page.unroute_all(behavior="wait")
