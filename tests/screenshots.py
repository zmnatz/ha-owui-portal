"""Take the screenshots of docs/use-cases.md, in a browser on a real Portal.

    ./test.sh -q
    python="${XDG_CACHE_HOME:-$HOME/.cache}/portal-ha-integration/bin/python"
    uv pip install --python "$python" playwright
    "$python" -m playwright install chromium
    ./test.sh tests/screenshots.py

The first line makes the environment. A normal test run skips this file, because
of its name. It needs Portal 0.5.0 or later, for the calendar. Every home,
person and event in it is made up.

There is no model here. `tools` makes the calls that a conversation agent would
make for the prompt in the guide, and the HTML is what it would write.
"""

import asyncio
from datetime import datetime, time, timedelta
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
import yaml
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.components.todo.const import DATA_COMPONENT as TODO
from homeassistant.components.weather import WeatherEntity, WeatherEntityFeature
from homeassistant.components.weather.const import DATA_COMPONENT as WEATHER
from homeassistant.const import UnitOfTemperature
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from playwright.async_api import Error, async_playwright

from .conftest import DOMAIN
from .test_app import mcp  # noqa: F401
from .test_assist import add_state, tools  # noqa: F401
from .test_setup import device
from .test_timers import place, running, satellite

IMAGES = Path(__file__).parent.parent / "docs" / "images"

HOUSE = """<!doctype html>
<html><head><style>
  body { margin: 0; height: 100vh; overflow: hidden; background: linear-gradient(#14213d, #3d5a80 75%); font-family: system-ui, sans-serif }
  svg { width: 100vw; height: 100vh; display: block }
  .window { fill: #24304a; stroke: #fff; stroke-width: 6; transition: fill .5s }
  .window[data-state="on"] { fill: #ffd166; filter: drop-shadow(0 0 14px #ffd166) }
  .door { fill: #c0392b; transition: fill .5s }
  .door[data-state="locked"] { fill: #2a9d5c }
  text { fill: #26324a; font-size: 24px; font-weight: 600; text-anchor: middle }
  .on-door { fill: #fff; font-size: 21px }
</style></head><body>
<svg viewBox="0 0 960 600" preserveAspectRatio="xMidYMax slice">
  <circle cx="820" cy="95" r="38" fill="#f1f3f8"/>
  <rect y="520" width="960" height="80" fill="#2f5d3a"/>
  <rect x="640" y="90" width="56" height="120" fill="#7a3b2e"/>
  <rect x="190" y="240" width="580" height="290" fill="#f4ede1"/>
  <path d="M150 245 480 60 810 245Z" fill="#a4442f"/>
  <rect class="window" data-entity="Bedroom Light" x="425" y="150" width="110" height="75"/>
  <rect class="window" data-entity="Living Room Light" x="235" y="300" width="150" height="120"/>
  <rect class="window" data-entity="Kitchen Light" x="575" y="300" width="150" height="120"/>
  <text x="310" y="460">Living room</text><text x="650" y="460">Kitchen</text>
  <text x="480" y="275">Bedroom</text>
  <rect class="door" data-entity="Front Door" x="420" y="330" width="120" height="200" rx="6"/>
  <circle cx="522" cy="435" r="6" fill="#ffe8a3"/>
  <text class="on-door" x="480" y="385" data-entity="Front Door"></text>
</svg></body></html>"""

PACKING = """<!doctype html>
<html><head><title>Beach weekend</title><style>
  body { margin: 0; height: 100vh; box-sizing: border-box; padding: 6vmin; background: #fdf3dc; color: #17405c; font: 5.4vmin/2 system-ui, sans-serif }
  h1 { margin: 0 0 3vmin; font-size: 9vmin; line-height: 1.1 }
  main { display: grid; grid-template-columns: repeat(3, 1fr); gap: 3vmin }
  section { padding: 3vmin 4vmin; border-radius: 3vmin; background: #fff }
  h2 { margin: 0; font-size: 6vmin; color: #d1603d }
  ul { margin: 0; padding: 0; list-style: none }
</style></head><body><h1>🏖️ Beach weekend</h1><main>
<section><h2>Wear</h2><ul><li>Swimsuits</li><li>Sun hats</li><li>Sandals</li><li>Warm layer</li></ul></section>
<section><h2>Beach</h2><ul><li>Towels</li><li>Sunscreen</li><li>Umbrella</li><li>Buckets</li></ul></section>
<section><h2>Bring</h2><ul><li>Chargers</li><li>Snacks</li><li>Water bottles</li><li>First aid kit</li></ul></section>
</main></body></html>"""


async def turn_clocks_to(hass, hour):
    """Move Home Assistant to a time zone where it is this hour now, and return it."""
    ahead = (hour - dt_util.utcnow().hour + 11) % 24 - 11
    zone = f"Etc/GMT{-ahead:+d}"  # These have the sign the other way around.
    await hass.config.async_set_time_zone(zone)
    return zone


class Tablet:
    """A screen that is a browser."""

    def __init__(self, portal, viewer, page):
        self.portal, self.viewer, self.page = portal, viewer, page

    async def _sees(self, text):
        # Portal shows a page, and what is over it, in frames.
        for frame in self.page.frames[1:]:
            try:
                if await frame.get_by_text(text, exact=True).locator("visible=true").count():
                    return True
            except Error:  # Portal just replaced it.
                continue
        return False

    async def shows(self, *texts):
        """Wait until all of these are on the screen."""
        async with asyncio.timeout(10):
            for text in texts:
                while not await self._sees(text):
                    await asyncio.sleep(0.1)

    async def tap(self, text):
        """Tap the text on the screen."""
        for frame in self.page.frames[1:]:
            found = frame.get_by_text(text, exact=True).locator("visible=true")
            if await found.count():
                await found.click()
                return
        raise AssertionError(f"{text} is not on the screen")

    async def page_count(self):
        """Return how many pages were sent to it."""
        return len(await self.portal.call("GET", "/portal/history", viewer=self.viewer))

    async def shoot(self, name):
        await asyncio.sleep(5)  # Let it finish moving.
        IMAGES.mkdir(parents=True, exist_ok=True)
        await self.page.screenshot(path=IMAGES / f"{name}.png")


@pytest.fixture
async def tablet(hass, portal, setup):
    """Return a function that pairs a browser, where it is a certain hour."""
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()

        async def connect(name, hour):
            zone = await turn_clocks_to(hass, hour)
            viewer, headers = await portal.pair(name)
            context = await browser.new_context(
                viewport={"width": 960, "height": 600},
                timezone_id=zone,
                locale="en-US",
                color_scheme="dark",
            )
            [cookie] = SimpleCookie(headers["Cookie"]).values()
            await context.add_cookies(
                [{"name": cookie.key, "value": cookie.value, "url": portal.url}]
            )
            page = await context.new_page()
            await page.goto(portal.url)
            async with asyncio.timeout(10):
                while not (await portal.screen(viewer))["viewers"]:
                    await asyncio.sleep(0.1)
            await setup()
            return Tablet(portal, viewer, page)

        yield connect
        await browser.close()


async def ask(tools, tool, **args):  # noqa: F811
    error, result = await tools(tool, **args)
    assert not error, result
    return result


class Weather(WeatherEntity):
    _attr_name = "Weather"
    entity_id = "weather.home"
    _attr_condition = "partlycloudy"
    _attr_native_temperature = 54
    _attr_native_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_supported_features = WeatherEntityFeature.FORECAST_DAILY

    async def async_forecast_daily(self):
        noon = dt_util.start_of_local_day() + timedelta(hours=12)
        days = [
            ("partlycloudy", 61, 48),
            ("sunny", 66, 50),
            ("rainy", 57, 46),
            ("cloudy", 55, 43),
            ("sunny", 63, 45),
        ]
        return [
            {
                "datetime": (noon + timedelta(days=day)).isoformat(),
                "condition": condition,
                "native_temperature": high,
                "native_templow": low,
            }
            for day, (condition, high, low) in enumerate(days)
        ]


async def add_weather(hass):
    hass.config.units = US_CUSTOMARY_SYSTEM
    assert await async_setup_component(hass, "weather", {})
    await hass.data[WEATHER].async_add_entities([Weather()])
    async_expose_entity(hass, "conversation", "weather.home", True)


async def test_morning(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 7)
    await add_weather(hass)
    add_state(
        hass, "sensor.commute", "24", "Commute", unit_of_measurement="min", device_class="duration"
    )
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "cover.garage", "closed", "Garage Door", device_class="garage")
    result = await ask(
        tools,
        "make_dashboard",
        name="Morning",
        entities=["Weather", "Commute", "Front Door", "Garage Door"],
        note="Trash goes out today",
        screen="Kitchen tablet",
    )
    assert result["shown"]
    await kitchen.shows("54°F", "24 min", "Locked", "Trash goes out today", "Today", "66°")
    await kitchen.shoot("morning")


class Calendar(CalendarEntity):
    def __init__(self, name, events):
        self._attr_name = name
        self.entity_id = f"calendar.{name.lower()}"
        self.events = events

    @property
    def event(self):
        return None

    async def async_get_events(self, hass, start_date, end_date):
        return self.events


def event(day, clock, summary):
    """Return an event some days from now, for an hour or for all day."""
    date = dt_util.now().date() + timedelta(days=day)
    if clock is None:
        return CalendarEvent(date, date + timedelta(days=1), summary)
    start = datetime.combine(date, time.fromisoformat(clock), dt_util.get_default_time_zone())
    return CalendarEvent(start, start + timedelta(hours=1), summary)


async def add_family_calendar(hass):
    assert await async_setup_component(hass, "calendar", {})
    events = [
        event(0, "16:00", "Swimming lesson"),
        event(0, "18:30", "Dinner with Robin"),
        event(1, None, "Library books due"),
        event(1, "09:15", "Dentist, Alex"),
        event(2, "17:00", "Football practice"),
        event(4, "11:00", "Birthday party, Sam"),
    ]
    await hass.data[DATA_COMPONENT].async_add_entities([Calendar("Family", events)])
    async_expose_entity(hass, "conversation", "calendar.family", True)


async def test_family_calendar(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 8)
    await add_family_calendar(hass)
    await ask(
        tools,
        "make_dashboard",
        name="Family calendar",
        entities=["Family"],
        screen="Kitchen tablet",
    )
    await kitchen.shows("Today", "4:00 PM Swimming lesson", "Tomorrow", "Library books due")
    await kitchen.shoot("family-calendar")


async def test_doors(hass, tablet, tools):  # noqa: F811
    hall = await tablet("Hall tablet", 17)
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "lock.back_door", "locked", "Back Door")
    add_state(hass, "cover.garage", "closed", "Garage Door", device_class="garage")
    add_state(hass, "binary_sensor.patio", "off", "Patio Door", device_class="door")
    add_state(hass, "binary_sensor.window", "off", "Hall Window", device_class="window")
    add_state(hass, "light.porch", "on", "Porch Light")
    await ask(
        tools,
        "make_dashboard",
        name="Doors",
        entities=[
            *("Front Door", "Back Door", "Garage Door"),
            *("Patio Door", "Hall Window", "Porch Light"),
        ],
        screen="Hall tablet",
    )
    await hall.shows("Garage Door")
    count = await hall.page_count()
    add_state(hass, "lock.back_door", "unlocked", "Back Door")
    # It changes by itself, on the same page.
    await hall.shows("Unlocked")
    assert await hall.page_count() == count
    await hall.shoot("doors")


async def test_house(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 20)
    add_state(hass, "lock.front_door", "unlocked", "Front Door")
    add_state(hass, "light.living_room", "on", "Living Room Light")
    add_state(hass, "light.kitchen", "on", "Kitchen Light")
    add_state(hass, "light.bedroom", "off", "Bedroom Light")
    names = ["Front Door", "Living Room Light", "Kitchen Light", "Bedroom Light"]
    await ask(
        tools,
        "make_custom_page",
        name="House",
        html=HOUSE,
        entities=names,
        screen="Kitchen tablet",
    )
    await kitchen.shows("Unlocked")
    add_state(hass, "lock.front_door", "locked", "Front Door")
    await kitchen.shows("Locked")
    await kitchen.shoot("house")


class ShoppingList(TodoListEntity):
    _attr_name = "Shopping List"
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM
    entity_id = "todo.shopping_list"

    def __init__(self):
        self._attr_todo_items = [
            TodoItem(uid=summary, summary=summary, status=TodoItemStatus.NEEDS_ACTION)
            for summary in ("Milk", "Eggs", "Bread", "Coffee")
        ]

    async def async_update_todo_item(self, item):
        self._attr_todo_items = [item if old.uid == item.uid else old for old in self.todo_items]
        self.__dict__.pop("todo_items", None)
        self.async_write_ha_state()


async def test_shopping_list(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 12)
    assert await async_setup_component(hass, "todo", {})
    shopping = ShoppingList()
    await hass.data[TODO].async_add_entities([shopping])
    async_expose_entity(hass, "conversation", shopping.entity_id, True)
    await ask(
        tools,
        "make_dashboard",
        name="Shopping",
        entities=["Shopping List"],
        screen="Kitchen tablet",
    )
    await kitchen.shows("Milk", "Coffee")
    # A tap on the screen ticks the item in Home Assistant.
    await kitchen.tap("Eggs")
    async with asyncio.timeout(10):
        while {item.uid: item.status for item in shopping.todo_items}["Eggs"] != "completed":
            await asyncio.sleep(0.1)
    await kitchen.shoot("shopping-list")


CHECKLIST = """<!doctype html><html><body><ul id="list"></ul><script>
ha.onUpdate(states => {
  const item = states['todo.shopping_list'];
  list.replaceChildren(...(item?.items ?? []).map(({ uid, summary, status }) => {
    const line = document.createElement('li'), done = status === 'completed';
    line.textContent = (done ? '\u2611 ' : '\u2610 ') + summary;
    line.onclick = () => ha.tick('todo.shopping_list', uid, !done);
    return line;
  }));
});
</script></body></html>"""


async def test_a_custom_checklist(hass, tablet, tools):  # noqa: F811
    """The example in the README. Takes no screenshot."""
    kitchen = await tablet("Kitchen tablet", 12)
    assert await async_setup_component(hass, "todo", {})
    shopping = ShoppingList()
    await hass.data[TODO].async_add_entities([shopping])
    async_expose_entity(hass, "conversation", shopping.entity_id, True)
    await ask(
        tools,
        "make_custom_page",
        name="Shopping",
        html=CHECKLIST,
        entities=[shopping.entity_id],
        screen="Kitchen tablet",
    )
    for before, after, status in (("☐", "☑", "completed"), ("☑", "☐", "needs_action")):
        await kitchen.shows(f"{before} Eggs")
        await kitchen.tap(f"{before} Eggs")
        await kitchen.shows(f"{after} Eggs")
        async with asyncio.timeout(10):
            while {item.uid: item.status for item in shopping.todo_items}["Eggs"] != status:
                await asyncio.sleep(0.1)


async def test_timer(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 18)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    place(hass, entry, kitchen.viewer, "Kitchen")
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "light.kitchen", "on", "Kitchen Light")
    await ask(
        tools,
        "make_dashboard",
        name="Kitchen",
        entities=["Front Door", "Kitchen Light"],
        screen="Kitchen tablet",
    )
    await kitchen.shows("Locked")
    # A stand-in: the test harness has no timer lists yet.
    satellite(hass, entry, "Kitchen").change(running("Pasta", 9))
    await kitchen.shows("Pasta")
    await kitchen.shoot("timer")


async def test_message(hass, tablet, tools):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 18)
    await add_family_calendar(hass)
    await ask(tools, "make_dashboard", name="Family calendar", entities=["Family"])
    await kitchen.shows("Library books due")
    await ask(tools, "show_message", message="Dinner is ready", screen="Kitchen tablet")
    await kitchen.shows("Dinner is ready")
    await kitchen.shoot("message")


async def test_bedtime(hass, tablet, tools):  # noqa: F811
    bedroom = await tablet("Bedroom tablet", 21)
    add_state(hass, "lock.front_door", "locked", "Front Door")
    add_state(hass, "cover.garage", "closed", "Garage Door", device_class="garage")
    add_state(hass, "light.living_room", "on", "Living Room Light")
    add_state(hass, "weather.home", "clear-night", "Weather", temperature=46, temperature_unit="°F")
    for name, entities in {
        "Night": ["Front Door", "Garage Door", "Living Room Light"],
        "Morning": ["Weather"],
    }.items():
        await ask(tools, "make_dashboard", name=name, entities=entities, screen="Bedroom tablet")
    await bedroom.shows("Morning")

    # The automation in the guide.
    text = (IMAGES.parent / "use-cases.md").read_text()
    example = text.partition("```yaml\n")[2].partition("```")[0]
    config = yaml.safe_load(
        example.replace("<the bedroom tablet's device>", device(hass, bedroom.viewer).id)
    )
    assert await async_setup_component(hass, "automation", {"automation": config})
    await hass.async_block_till_done()
    [automation] = hass.states.async_entity_ids("automation")
    assert hass.states.get(automation).state == "on"
    await hass.services.async_call(
        "automation", "trigger", {"entity_id": automation}, blocking=True
    )
    await bedroom.shows("Night", "Living Room Light")
    await bedroom.shoot("bedtime")
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": automation}, blocking=True
    )


async def test_page_from_another_app(hass, tablet, mcp):  # noqa: F811
    kitchen = await tablet("Kitchen tablet", 10)
    status, text = await mcp(
        "tools/call",
        name="set_portal",
        arguments={"viewer": kitchen.viewer, "content": PACKING},
    )
    assert status == 200 and '"isError":true' not in text, text
    await kitchen.shows("Swimsuits", "Sunscreen")
    await kitchen.shoot("packing-list")
