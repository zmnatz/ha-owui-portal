"""Asking for a restart in Settings > Updates after the integration changed on disk."""

import json
import shutil
from pathlib import Path

import pytest
from homeassistant.components import persistent_notification
from homeassistant.helpers import system_state
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_get_persistent_notifications,
)

from custom_components.openwebui_portal import updates

from .conftest import DOMAIN


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """A copy of the integration to update, which is the one that runs."""
    folder = tmp_path / DOMAIN
    shutil.copytree(
        Path(updates.__file__).parent, folder, ignore=shutil.ignore_patterns("__pycache__")
    )
    monkeypatch.setattr(updates, "FOLDER", folder)
    return folder


@pytest.fixture
async def installed(hass, copy):
    await updates.async_watch_updates(hass)
    return copy


async def check(hass, freezer):
    freezer.tick(updates.CODE_CHECK_INTERVAL * 1.5)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    return DOMAIN in system_state.async_get(hass).home_assistant_restart_sources


async def restart_wanted(hass, freezer):
    await check(hass, freezer)
    return await check(hass, freezer)


def set_version(folder, version):
    path = folder / "manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "version": version}))


def notify(hass):
    persistent_notification.async_create(hass, "Restart Home Assistant", "Portal", DOMAIN)


async def test_new_code_asks_for_a_restart(hass, installed, freezer):
    assert not await restart_wanted(hass, freezer)
    set_version(installed, "99.0.0")
    (installed / "new.py").write_text("")
    assert await restart_wanted(hass, freezer)


async def test_same_code_needs_no_restart(hass, installed, freezer):
    set_version(installed, "99.0.0")
    (installed / ".portal_app").write_text("hash")
    (installed / "__pycache__").mkdir()
    (installed / "__pycache__" / "api.pyc").write_text("")
    assert not await restart_wanted(hass, freezer)


async def test_waits_while_the_files_are_replaced(hass, installed, freezer):
    installed.rename(installed.with_suffix(".old"))
    assert not await restart_wanted(hass, freezer)
    installed.with_suffix(".old").rename(installed)
    assert not await restart_wanted(hass, freezer)
    (installed / "api.py").write_text("")
    assert await restart_wanted(hass, freezer)


async def test_replaces_the_apps_notification(hass, installed, freezer):
    (installed / ".portal_app").write_text("hash")
    notify(hass)
    assert not await restart_wanted(hass, freezer)
    assert DOMAIN in async_get_persistent_notifications(hass)

    (installed / "api.py").write_text("")
    assert await restart_wanted(hass, freezer)
    assert DOMAIN not in async_get_persistent_notifications(hass)

    # The app sends it once Portal runs, which can be later.
    notify(hass)
    assert await restart_wanted(hass, freezer)
    assert DOMAIN not in async_get_persistent_notifications(hass)


async def test_keeps_the_warning_that_another_copy_is_too_old(hass, installed, freezer):
    notify(hass)
    (installed / "api.py").write_text("")
    assert await restart_wanted(hass, freezer)
    assert DOMAIN in async_get_persistent_notifications(hass)


async def test_half_an_update_asks_for_nothing(hass, installed, freezer):
    code = (installed / "api.py").read_text()
    (installed / "api.py").unlink()
    assert not await check(hass, freezer)
    (installed / "api.py").write_text(code)
    assert not await restart_wanted(hass, freezer)


async def test_replaced_during_the_start(hass, copy, freezer):
    copy.rename(copy.with_suffix(".old"))
    await updates.async_watch_updates(hass)
    copy.with_suffix(".old").rename(copy)
    assert await restart_wanted(hass, freezer)


async def test_starts_with_the_integration(hass, portal, setup, copy, freezer):
    await setup()
    (copy / "api.py").write_text("")
    assert await restart_wanted(hass, freezer)
