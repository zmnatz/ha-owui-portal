"""Weather forecasts, which travel with the values of a dashboard."""

from datetime import datetime, timedelta

import pytest
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.weather import WeatherEntity, WeatherEntityFeature
from homeassistant.components.weather.const import DATA_COMPONENT
from homeassistant.const import UnitOfTemperature
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.openwebui_portal import forecasts

from .test_assist import tools  # noqa: F401
from .test_setup import make

DAILY = WeatherEntityFeature.FORECAST_DAILY
HOURLY = WeatherEntityFeature.FORECAST_HOURLY
TWICE_DAILY = WeatherEntityFeature.FORECAST_TWICE_DAILY


def at(day, hour=0):
    """Return a local time some days from now, in UTC as integrations give it."""
    local = dt_util.start_of_local_day() + timedelta(days=day)
    return dt_util.as_utc(local.replace(hour=hour)).isoformat()


def date(day):
    return (dt_util.now().date() + timedelta(days=day)).isoformat()


class Home(WeatherEntity):
    _attr_name = "Home"
    _attr_condition = "cloudy"
    _attr_native_temperature = 12
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

    def __init__(self, features, entity_id="weather.home"):
        self.entity_id = entity_id
        self._attr_supported_features = features
        self.daily = [
            {
                "datetime": at(day, 12),
                "condition": "rainy",
                "native_temperature": 14 + day,
                "native_templow": 5,
                "native_dew_point": 3,
            }
            for day in range(-1, 4)
        ]
        self.hourly = self.twice_daily = None
        self.broken = False
        self.reads = 0

    def _read(self, forecast):
        self.reads += 1
        if self.broken:
            raise TimeoutError
        return forecast

    async def async_forecast_daily(self):
        return self._read(self.daily)

    async def async_forecast_hourly(self):
        return self._read(self.hourly)

    async def async_forecast_twice_daily(self):
        return self._read(self.twice_daily)


@pytest.fixture
async def weather(hass):
    """Return a function that adds a weather entity."""
    await hass.config.async_set_time_zone("America/New_York")
    assert await async_setup_component(hass, "weather", {})

    async def add(features=DAILY, **options):
        entity = Home(features, **options)
        await hass.data[DATA_COMPONENT].async_add_entities([entity])
        return entity

    return add


@pytest.fixture
def always(monkeypatch):
    """Read forecasts each time values are sent."""
    monkeypatch.setattr(forecasts, "FORECAST_INTERVAL", timedelta(0))


async def push(hass):
    for seconds in (61, 65):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
        await hass.async_block_till_done(wait_background_tasks=True)


async def shown(portal, viewer, ref="weather.home"):
    return (await portal.data(viewer))["states"][ref]


async def test_daily(hass, portal, setup, weather, always):
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather()
    await make(hass, viewer, "Morning", entities=["weather.home"])
    forecast = (await shown(portal, viewer))["forecast"]
    assert forecast.keys() == {"daily"}
    # Yesterday is left out, and so are fields a page has no use for.
    assert [day["temperature"] for day in forecast["daily"]] == [14, 15, 16, 17]
    today = forecast["daily"][0]
    assert today["datetime"].startswith(f"{date(0)}T12:00")
    assert today.keys() == {"datetime", "condition", "temperature", "templow"}
    assert (today["condition"], today["templow"]) == ("rainy", 5)

    home.daily[1]["native_temperature"] = 20
    await push(hass)
    assert (await shown(portal, viewer))["forecast"]["daily"][0]["temperature"] == 20


@pytest.mark.parametrize(
    "give",
    [
        str,
        "{}T00:00:00+00:00".format,
        "{}T00:00:00-05:00".format,
        lambda day: datetime.fromisoformat(f"{day}T00:00:00+00:00"),
    ],
)
async def test_days_are_at_noon(hass, portal, setup, weather, give):
    """So that a screen in another time zone gives them the same name."""
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather()
    home.daily = [
        {"datetime": give(date(day)), "condition": "sunny", "native_temperature": 9}
        for day in range(2)
    ]
    await make(hass, viewer, "Morning", entities=["weather.home"])
    daily = (await shown(portal, viewer))["forecast"]["daily"]
    assert [day["datetime"][:16] for day in daily] == [f"{date(0)}T12:00", f"{date(1)}T12:00"]


async def test_unsupported(hass, portal, setup, weather):
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather(WeatherEntityFeature(0))
    await make(hass, viewer, "Morning", entities=["weather.home"])
    item = await shown(portal, viewer)
    assert item["state"] == "cloudy" and "forecast" not in item
    assert home.reads == 0


async def test_unavailable_keeps_the_last(hass, portal, setup, weather, always):
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather()
    await make(hass, viewer, "Morning", entities=["weather.home"])
    before = (await shown(portal, viewer))["forecast"]

    # The integration still answers, but its forecast cannot be read.
    home.broken = True
    await push(hass)
    assert (await shown(portal, viewer))["forecast"] == before

    home._attr_available = False
    home.async_write_ha_state()
    await push(hass)
    item = await shown(portal, viewer)
    assert item["state"] == "unavailable" and item["forecast"] == before

    home.broken, home._attr_available = False, True
    home.daily = home.daily[:3]
    home.async_write_ha_state()
    await push(hass)
    assert len((await shown(portal, viewer))["forecast"]["daily"]) == 2


async def test_is_read_on_an_interval(hass, portal, setup, weather):
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather()
    await make(hass, viewer, "Morning", entities=["weather.home"])
    home._attr_native_temperature = 13
    home.async_write_ha_state()
    await push(hass)
    assert (await shown(portal, viewer))["attributes"]["temperature"] == 13
    assert home.reads == 1


async def test_day_and_night_become_days(hass, portal, setup, weather):
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather(TWICE_DAILY)
    half = {"condition": "clear-night", "native_temperature": 2, "is_daytime": False}
    home.twice_daily = [
        {**half, "datetime": at(0, 18)},
        {**half, "datetime": at(1, 6), "condition": "sunny", "native_temperature": 11}
        | {"is_daytime": True, "precipitation_probability": 10},
        {**half, "datetime": at(1, 18), "precipitation_probability": 40},
    ]
    await make(hass, viewer, "Morning", entities=["weather.home"])
    forecast = (await shown(portal, viewer))["forecast"]
    assert forecast.keys() == {"daily"}
    tonight, tomorrow = forecast["daily"]
    assert "temperature" not in tonight
    assert (tonight["condition"], tonight["templow"]) == ("clear-night", 2)
    assert (tomorrow["condition"], tomorrow["temperature"], tomorrow["templow"]) == ("sunny", 11, 2)
    assert tomorrow["precipitation_probability"] == 40


async def test_hours_become_days_too(hass, portal, setup, weather, always):
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather(HOURLY)
    # Today, tomorrow, and a third day that ends in the morning.
    home.hourly = [
        {
            "datetime": at(hour // 24, hour % 24),
            "condition": "sunny" if 6 <= hour % 24 < 18 else "clear-night",
            "native_temperature": hour % 24,
        }
        for hour in range(56)
    ]
    await make(hass, viewer, "Morning", entities=["weather.home"])
    forecast = (await shown(portal, viewer))["forecast"]
    assert len(forecast["hourly"]) == 24
    assert forecast["hourly"][0]["temperature"] == dt_util.now().hour
    expected = [(date(0), "sunny", 23, 0), (date(1), "sunny", 23, 0)]
    assert summary(forecast) == expected

    # Later in the day, the hours that passed still count.
    home.hourly = home.hourly[23:]
    await push(hass)
    assert summary((await shown(portal, viewer))["forecast"]) == expected


async def test_hours_can_be_further_apart(hass, portal, setup, weather):
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather(HOURLY)
    home.hourly = [
        {"datetime": at(hour // 24, hour % 24), "native_temperature": 1} for hour in range(0, 96, 3)
    ]
    await make(hass, viewer, "Morning", entities=["weather.home"])
    assert len((await shown(portal, viewer))["forecast"]["hourly"]) in (7, 8)


@pytest.mark.parametrize(("retry", "arrives"), [(0, True), (60, False)])
async def test_asks_again_soon_when_there_is_none_yet(
    hass, portal, setup, weather, monkeypatch, retry, arrives
):
    monkeypatch.setattr(forecasts, "FORECAST_RETRY", timedelta(seconds=retry))
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather()
    days, home.daily = home.daily, None
    await make(hass, viewer, "Morning", entities=["weather.home"])
    assert "forecast" not in await shown(portal, viewer)
    home.daily = days
    await push(hass)
    assert ("forecast" in await shown(portal, viewer)) == arrives


def summary(forecast):
    return [
        (day["datetime"][:10], day["condition"], day["temperature"], day["templow"])
        for day in forecast["daily"]
    ]


async def test_only_weather_the_assistant_may_see(hass, portal, setup, weather, tools):  # noqa: F811
    viewer = await portal.connect("Kitchen")
    await setup()
    home = await weather()
    async_expose_entity(hass, "conversation", "weather.home", True)
    error, result = await tools("make_dashboard", name="Morning", entities=["weather.home"])
    assert not error, result
    assert (await shown(portal, viewer))["forecast"]["daily"]
    async_expose_entity(hass, "conversation", "weather.home", False)
    await push(hass)
    assert await shown(portal, viewer) is None
    assert home.reads == 1


async def test_forecasts_give_way_when_there_is_too_much(hass, portal, setup, weather):
    """Portal refuses more than 64 KiB, and then no value would arrive."""
    viewer = await portal.connect("Kitchen")
    await setup()
    await weather()
    hass.states.async_set("sensor.big", "1", {"list": ["x" * 100] * 540})
    await make(hass, viewer, "Morning", entities=["weather.home", "sensor.big"])
    assert (await shown(portal, viewer))["forecast"]
    hass.states.async_set("sensor.big", "2", {"list": ["x" * 100] * 575})
    await push(hass)
    assert (await shown(portal, viewer, "sensor.big"))["state"] == "2"
    assert (await shown(portal, viewer))["forecast"] == {}
