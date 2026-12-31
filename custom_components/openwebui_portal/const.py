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
# For one to-do list: how long reading it may take, and how many items a screen gets.
ITEMS_SECONDS = 10
ITEMS_LIMIT = 100
# How long an item that was ticked on a screen stays there, also on a longer list.
TICKED_SECONDS = 600
# Without stores the items go with the values, which Portal limits to 64 KiB.
ITEMS_IN_VALUES = 30
# How long one request waits for a screen to tick something. Under the request timeout.
STORE_WAIT = 10
# How many ticks are taken from a screen at once.
TICKS_LIMIT = 50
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
# How long a camera pops up. Its address works for at least five minutes.
CAMERA_SECONDS = 30
CAMERA_LIMIT = 300
# The sizes Portal draws image screens in.
IMAGE_WIDTH = (64, 3840)
IMAGE_HEIGHT = (64, 2160)
# The size of a picture on a Google Cast display, the same as from Portal's Admin.
CAST_SIZE = (1920, 1080)
# How long Portal may take to find displays, draw the first picture and start one.
CAST_SECONDS = 60
# For one picture of a camera, on an image screen.
PICTURE_SECONDS = 5
# How long such a picture will do, on a dashboard where other things change more often.
PICTURE_AGE = 10
# How long to keep the last picture when a camera fails.
PICTURE_KEPT = 30
# How big it may be over a dashboard. Portal takes 2 MB for a page.
PICTURE_LIMIT = 1_000_000
# How long a screen gets to prove that it shows what it was sent.
RESPONSE_SECONDS = 5
# How often a connected screen is asked to prove that it is not frozen.
CHECK_INTERVAL = timedelta(minutes=2)
# How many times in a row it may fail to.
CHECK_FAILURES = 2
# Portal waits up to two minutes for a page. Sounds travel in it, and Portal takes up to 2 MB.
SOUND_SECONDS = 120
SOUND_LIMIT = 1_000_000
# How many entities another AI app gets to see at once.
ENTITIES_LIMIT = 200
