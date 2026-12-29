"""Asking for a restart in Settings > Updates after the integration changed on disk."""

import json
import shutil
from pathlib import Path

import pytest
from homeassistant.components import persistent_notification
from homeassistant.helpers import system_state
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_get_persistent_notifications,
)

from custom_components.openwebui_portal import updates

from .conftest import DOMAIN


@pytest.fixture
async def installed(hass, tmp_path, monkeypatch):
    """A copy of the integration to update, which is the one that runs."""
    folder = tmp_path / DOMAIN
    shutil.copytree(
        Path(updates.__file__).parent, folder, ignore=shutil.ignore_patterns("__pycache__")
    )
    monkeypatch.setattr(updates, "FOLDER", folder)
    await updates.async_watch_updates(hass)
    return folder


async def restart_wanted(hass):
    async_fire_time_changed(hass, dt_util.utcnow() + updates.UPDATE_INTERVAL * 1.5)
    await hass.async_block_till_done(wait_background_tasks=True)
    return DOMAIN in system_state.async_get(hass).home_assistant_restart_sources


def set_version(folder, version):
    path = folder / "manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "version": version}))


def notify(hass):
    persistent_notification.async_create(hass, "Restart Home Assistant", "Portal", DOMAIN)


async def test_new_code_asks_for_a_restart(hass, installed):
    assert not await restart_wanted(hass)
    set_version(installed, "99.0.0")
    (installed / "new.py").write_text("")
    assert await restart_wanted(hass)


async def test_same_code_needs_no_restart(hass, installed):
    set_version(installed, "99.0.0")
    (installed / ".portal_app").write_text("hash")
    (installed / "__pycache__").mkdir()
    (installed / "__pycache__" / "api.pyc").write_text("")
    assert not await restart_wanted(hass)


async def test_waits_while_the_files_are_replaced(hass, installed):
    installed.rename(installed.with_suffix(".old"))
    assert not await restart_wanted(hass)
    installed.with_suffix(".old").rename(installed)
    assert not await restart_wanted(hass)
    (installed / "api.py").write_text("")
    assert await restart_wanted(hass)


async def test_replaces_the_apps_notification(hass, installed):
    # Without an update it stays: it can say that the integration is too old.
    notify(hass)
    assert not await restart_wanted(hass)
    assert DOMAIN in async_get_persistent_notifications(hass)

    (installed / "api.py").write_text("")
    assert await restart_wanted(hass)
    assert DOMAIN not in async_get_persistent_notifications(hass)

    # The app sends it once Portal runs, which can be later.
    notify(hass)
    assert await restart_wanted(hass)
    assert DOMAIN not in async_get_persistent_notifications(hass)


async def test_starts_with_the_integration(hass, portal, setup, monkeypatch, tmp_path):
    folder = tmp_path / DOMAIN
    shutil.copytree(updates.FOLDER, folder)
    monkeypatch.setattr(updates, "FOLDER", folder)
    await setup()
    (folder / "api.py").write_text("")
    assert await restart_wanted(hass)
