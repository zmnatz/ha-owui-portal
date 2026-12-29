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

from .const import CODE_CHECK_INTERVAL, DOMAIN, LOGGER

FOLDER = Path(__file__).parent
# What the app adds to a copy it installed: see portal/run.py on the app branch.
_MARKER = ".portal_app"


def _code_hash(folder: Path) -> str | None:
    """Return a hash of the integration without its version, which may change alone.

    None if it cannot be read, such as while the files are being replaced.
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
    """Ask for a restart once the installed code is not the code that runs."""
    running = await hass.async_add_executor_job(_code_hash, FOLDER)
    last = running
    pending = False

    async def check(_now: datetime) -> None:
        nonlocal last, pending
        if not pending:
            before, last = last, await hass.async_add_executor_job(_code_hash, FOLDER)
            # Twice the same, so not in the middle of an update: Home Assistant
            # does not let anyone take the request back.
            if last is None or last == running or last != before:
                return
            pending = True
            LOGGER.info("New code is installed. Restart Home Assistant to load it")
            system_state.async_set_home_assistant_restart_required(hass, DOMAIN)
        # The app asks for the same in a notification with this ID, once Portal has
        # started. For a copy that it did not install, the ID is of a warning that
        # the integration is too old, which stays.
        if await hass.async_add_executor_job((FOLDER / _MARKER).is_file):
            persistent_notification.async_dismiss(hass, DOMAIN)

    async_track_time_interval(
        hass, check, CODE_CHECK_INTERVAL, name="Portal updates", cancel_on_shutdown=True
    )
