"""Ask for a restart in Settings > Updates once new code is installed.

The Portal app or the user replaces the files while Home Assistant keeps running
the old ones. Nothing tells the integration, so it compares them now and then.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.helpers import system_state
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, LOGGER, UPDATE_INTERVAL

FOLDER = Path(__file__).parent
# What the app adds to the copy it installed.
_MARKER = ".portal_app"


def _code(folder: Path) -> str | None:
    """Return a hash of the integration without its version, which may change alone.

    None while the files are being replaced.
    """
    result = hashlib.sha256()
    try:
        manifest = json.loads((folder / "manifest.json").read_bytes())
        manifest.pop("version", None)
        result.update(json.dumps(manifest, sort_keys=True).encode())
        for path in sorted(folder.rglob("*")):
            name = path.relative_to(folder)
            if (
                path.is_file()
                and "__pycache__" not in name.parts
                and str(name) not in (_MARKER, "manifest.json")
            ):
                result.update(f"{name}\0".encode())
                result.update(hashlib.sha256(path.read_bytes()).digest())
    except (OSError, ValueError):
        return None
    return result.hexdigest()


async def async_watch_updates(hass: HomeAssistant) -> None:
    """Compare the installed code with the code that runs, until they differ."""
    running = await hass.async_add_executor_job(_code, FOLDER)
    pending = False

    async def check(_now: datetime) -> None:
        nonlocal pending
        if not pending:
            installed = await hass.async_add_executor_job(_code, FOLDER)
            if running is None or installed is None or installed == running:
                return
            pending = True
            LOGGER.info("A new version is installed. Restart Home Assistant to load it")
            system_state.async_set_home_assistant_restart_required(hass, DOMAIN)
        # The app asks for the same in a notification, once Portal has started.
        persistent_notification.async_dismiss(hass, DOMAIN)

    async_track_time_interval(
        hass, check, UPDATE_INTERVAL, name="Portal updates", cancel_on_shutdown=True
    )
