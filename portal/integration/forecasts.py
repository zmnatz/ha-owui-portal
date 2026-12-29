"""Weather forecasts, which a state does not have.

They travel with the values of a dashboard and not in a store, as calendar
events do. A forecast is small, and this way it also works with a Portal without
stores, and with a key that may not write to them.
"""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta
from itertools import groupby
from typing import Any

from homeassistant.components.weather.const import WeatherEntityFeature
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.util import dt as dt_util

from .const import (
    FORECAST_DAYS,
    FORECAST_HOURS,
    FORECAST_INTERVAL,
    FORECAST_RETRY,
    FORECAST_SECONDS,
    LOGGER,
)

_FIELDS = (
    "condition",
    "temperature",
    "templow",
    "precipitation",
    "precipitation_probability",
    "wind_speed",
    "humidity",
)

type _Entry = dict[str, Any]


class Forecasts:
    """Keeps the last forecast of each weather entity."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize without forecasts."""
        self.hass = hass
        self._kept: dict[str, dict[str, list[_Entry]]] = {}
        # What days were made from, for entities without a daily forecast.
        self._parts: dict[str, list[_Entry]] = {}
        self._next_read: dict[str, float] = {}

    @callback
    def get(self, entity_id: str) -> dict[str, list[_Entry]] | None:
        """Return what is still to come of the last forecast, by type.

        The types are daily and hourly. The days are made from another type for
        an entity without a daily forecast.
        """
        today = dt_util.start_of_local_day()
        hour = dt_util.now().replace(minute=0, second=0, microsecond=0)
        periods = {
            "daily": (today, today + timedelta(days=FORECAST_DAYS)),
            "hourly": (hour, hour + timedelta(hours=FORECAST_HOURS)),
        }
        result = {}
        for kind, entries in self._kept.get(entity_id, {}).items():
            first, end = periods[kind]
            if coming := [_plain(entry) for entry in entries if first <= entry["datetime"] < end]:
                result[kind] = coming
        return result or None

    async def async_refresh(self, entity_ids: Iterable[str]) -> None:
        """Read the forecasts that are due."""
        await asyncio.gather(*(self._async_refresh(entity_id) for entity_id in set(entity_ids)))

    async def _async_refresh(self, entity_id: str) -> None:
        state = self.hass.states.get(entity_id)
        if state is None or state.state == STATE_UNAVAILABLE:
            return  # Keeps the last one, and reads again as soon as it is back.
        if time.monotonic() < self._next_read.get(entity_id, 0):
            return
        kinds = _kinds(state)
        answers = await asyncio.gather(*(self._async_read(entity_id, kind) for kind in kinds))
        read = dict(zip(kinds, answers, strict=True))
        kept = self._kept.setdefault(entity_id, {})
        if not kinds:
            kept.clear()
        elif entries := read[kinds[0]]:
            kept["daily"] = self._days(entity_id, kinds[0], entries)
        if hours := read.get("hourly"):
            kept["hourly"] = hours
        wait = FORECAST_RETRY if [] in answers else FORECAST_INTERVAL
        self._next_read[entity_id] = time.monotonic() + wait.total_seconds()

    def _days(self, entity_id: str, kind: str, entries: list[_Entry]) -> list[_Entry]:
        if kind != "daily":
            # A forecast starts now, but the high of today can be behind us.
            today, start = dt_util.start_of_local_day(), entries[0]["datetime"]
            passed = [
                entry
                for entry in self._parts.get(entity_id, ())
                if today <= entry["datetime"] < start
            ]
            self._parts[entity_id] = entries = passed + entries
            entries = _make_days(kind, entries)
        # At noon, a day has the same name on a screen in another time zone.
        return [entry | {"datetime": entry["datetime"].replace(hour=12)} for entry in entries]

    async def _async_read(self, entity_id: str, kind: str) -> list[_Entry] | None:
        """Return a forecast, which is empty if there is none now.

        Returns None if the answer took too long, as the next one probably will.
        """
        try:
            async with asyncio.timeout(FORECAST_SECONDS):
                response = await self.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"type": kind},
                    target={"entity_id": entity_id},
                    blocking=True,
                    return_response=True,
                )
            return [
                {name: entry[name] for name in _FIELDS if entry.get(name) is not None}
                | {"datetime": moment, "is_daytime": entry.get("is_daytime")}
                for entry in response[entity_id]["forecast"]
                if (moment := _moment(entry.get("datetime"), kind))
            ]
        except TimeoutError:
            LOGGER.debug("The %s forecast of %s took too long", kind, entity_id)
            return None
        except Exception as err:  # noqa: BLE001
            # Whatever a weather integration raises, the values must still be sent.
            LOGGER.debug("Could not read the %s forecast of %s: %r", kind, entity_id, err)
            return []


def _kinds(state: State) -> list[str]:
    """Return the types to read. The first is the one that days are made from."""
    supported = state.attributes.get("supported_features") or 0
    kinds = []
    if supported & WeatherEntityFeature.FORECAST_DAILY:
        kinds.append("daily")
    elif supported & WeatherEntityFeature.FORECAST_TWICE_DAILY:
        kinds.append("twice_daily")
    if supported & WeatherEntityFeature.FORECAST_HOURLY:
        kinds.append("hourly")
    return kinds


def _moment(value: str | datetime, kind: str) -> datetime | None:
    """Return the local time of an entry."""
    # Some integrations do not make it text.
    moment = value if isinstance(value, datetime) else dt_util.parse_datetime(value)
    if moment and kind == "daily" and moment.isoformat().endswith("T00:00:00+00:00"):
        # This is a date. West of UTC, that time is still on the day before.
        moment = moment.replace(tzinfo=None)
    return dt_util.as_local(moment) if moment else None


def _make_days(kind: str, entries: list[_Entry]) -> list[_Entry]:
    """Make one entry per day of a forecast by day and night, or by hour."""
    days = []
    for _, group in groupby(entries, lambda entry: entry["datetime"].date()):
        parts = list(group)
        if kind == "hourly" and days and parts[-1]["datetime"].hour < 18:
            break  # The forecast ends before this day does.
        light = [entry for entry in parts if _is_day(entry)]
        dark = [entry for entry in parts if not _is_day(entry)]
        # By day and night, the temperature of a night is the low.
        warm, cold = (light, dark) if kind == "twice_daily" else (parts, parts)
        lows = [e[name] for e in cold for name in ("temperature", "templow") if name in e]
        lows += [entry["templow"] for entry in light if "templow" in entry]
        conditions = Counter(e["condition"] for e in light or parts if "condition" in e)
        made = {
            "condition": next(iter(conditions.most_common(1)), (None,))[0],
            "temperature": max(
                (e["temperature"] for e in warm if "temperature" in e), default=None
            ),
            "templow": min(lows, default=None),
            "precipitation_probability": max(
                (e["precipitation_probability"] for e in parts if "precipitation_probability" in e),
                default=None,
            ),
        }
        days.append({name: value for name, value in made.items() if value is not None})
        days[-1]["datetime"] = parts[0]["datetime"]
    return days


def _is_day(entry: _Entry) -> bool:
    is_day = entry.get("is_daytime")
    return 6 <= entry["datetime"].hour < 18 if is_day is None else is_day


def _plain(entry: _Entry) -> _Entry:
    """Return an entry as a page gets it."""
    fields = {name: entry[name] for name in _FIELDS if name in entry}
    return {"datetime": entry["datetime"].isoformat(), **fields}


def weather(entities: Iterable[str]) -> list[str]:
    """Return the weather entities among a dashboard's entities."""
    return [entity_id for entity_id in entities if entity_id.startswith("weather.")]
