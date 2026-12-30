"""A card's frame, in a browser with a real Portal.

    ./test.sh --browser
"""

from playwright.async_api import expect

from .browser_admin import home, login, unconnected_home  # noqa: F401
from .conftest import DOMAIN
from .test_admin import no_ban  # noqa: F401
from .test_cards import own_address  # noqa: F401


async def test_a_card_hides_portals_settings_button(hass, home, login, hass_access_token):  # noqa: F811
    """The integration finds it by its label, which Portal can change."""
    await hass.services.async_call(
        DOMAIN, "make_dashboard", {"name": "Doors", "html": "<p>Hello"}, blocking=True
    )
    [entry] = hass.config_entries.async_entries(DOMAIN)
    await entry.runtime_data.manager.async_start_card("Doors")
    context = await home.context()
    page = await context.new_page()
    answer = await context.request.post(
        f"{home.url}/api/{DOMAIN}/card", headers={"Authorization": f"Bearer {hass_access_token}"}
    )
    assert answer.status == 204
    await page.goto(f"{home.url}/api/{DOMAIN}/card/doors/")
    await expect(page.frame_locator('iframe[title="Agent content"]').get_by_text("Hello")).to_be_visible()
    buttons = page.locator("button")
    assert await buttons.count()
    for button in await buttons.all():
        await expect(button).to_be_hidden()
