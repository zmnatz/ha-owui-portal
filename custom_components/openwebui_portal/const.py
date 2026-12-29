"""Constants for the Open WebUI Portal integration."""

import logging
from datetime import timedelta

DOMAIN = "openwebui_portal"
# In a config entry that the Portal app made: the app's slug.
CONF_APP = "app"
LOGGER = logging.getLogger(__package__)

POLL_INTERVAL = timedelta(seconds=15)
# Pages warn that they are not live after three missed heartbeats.
HEARTBEAT = timedelta(seconds=60)
PUSH_COOLDOWN = 1.0
# Portal refuses more than 64 KiB for a screen, which other agents may use some of.
STATE_LIMIT = 60 * 1024
EVENTS_INTERVAL = timedelta(minutes=5)
# For one calendar.
EVENTS_SECONDS = 10
EVENTS_LIMIT = 1000
FORECAST_INTERVAL = timedelta(minutes=15)
# While an integration has none yet.
FORECAST_RETRY = timedelta(minutes=1)
# For one forecast.
FORECAST_SECONDS = 10
FORECAST_DAYS = 8
FORECAST_HOURS = 24
# The option to show voice timers on the screen in the same room.
CONF_TIMERS = "timers"
# How long a finished timer stays on a screen.
TIMER_FINISHED_SECONDS = 20
# How long a dashboard keeps its viewer after the last card that showed it.
CARD_UNUSED = timedelta(days=30)
MESSAGE_SECONDS = 15
# How long a screen gets to prove that it shows what it was sent.
RESPONSE_SECONDS = 5
