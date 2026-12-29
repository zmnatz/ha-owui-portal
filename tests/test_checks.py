"""Screens that hang, and announcements on them."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from homeassistant.components import media_source
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.openwebui_portal import media_player
from custom_components.openwebui_portal.api import PortalClient

from .conftest import DOMAIN


def entity(hass, platform, viewer, key):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{viewer}_{key}")


async def check(hass, entry):
    await entry.runtime_data.checks._async_check()
    await hass.async_block_till_done()


async def test_a_frozen_screen(hass, portal, setup, monkeypatch):
    monkeypatch.setattr("custom_components.openwebui_portal.api.RESPONSE_SECONDS", 0.5)
    viewer, other = await portal.connect("Kitchen"), await portal.connect("Hall")
    entry = await setup()
    frozen = lambda i=viewer: hass.states.get(entity(hass, "binary_sensor", i, "frozen")).state  # noqa: E731
    assert frozen() == "unknown"
    await check(hass, entry)
    assert frozen() == "off"

    portal.frozen.add(viewer)
    await check(hass, entry)
    assert frozen() == "off"  # Once can be a slow moment.
    await check(hass, entry)
    assert (frozen(), frozen(other)) == ("on", "off")

    portal.frozen.clear()
    await check(hass, entry)
    assert frozen() == "off"


async def test_checks_run_by_themselves(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    await setup()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=121))
    async with asyncio.timeout(10):
        while hass.states.get(entity(hass, "binary_sensor", viewer, "frozen")).state != "off":
            await asyncio.sleep(0.05)
            await hass.async_block_till_done()


async def test_a_portal_that_is_gone_is_not_a_frozen_screen(hass, portal, setup, monkeypatch):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    await check(hass, entry)
    monkeypatch.setattr(entry.runtime_data.coordinator.client, "_url", "http://127.0.0.1:1")
    for _ in range(3):
        await check(hass, entry)
    assert entry.runtime_data.checks._failures == {viewer: 0}


@pytest.fixture
def played(monkeypatch):
    """What screens were asked to play, and what they answer."""
    result = SimpleNamespace(pages=[], answer="")

    async def play(self, viewer, content):
        result.pages.append((viewer, content))
        return result.answer

    monkeypatch.setattr(PortalClient, "async_play", play)
    return result


async def play(hass, player, media):
    await hass.services.async_call(
        "media_player",
        "play_media",
        {"entity_id": player, "media_content_id": media, "media_content_type": "music", "announce": True},
        blocking=True,
    )


async def test_an_announcement(hass, portal, setup, played, monkeypatch, tmp_path):
    viewer = await portal.connect("Kitchen")
    await setup()
    player = entity(hass, "media_player", viewer, "speaker")
    assert hass.states.get(player).state == "idle"
    file = tmp_path / "bell.mp3"
    file.write_bytes(b"ding")
    media = media_source.PlayMedia("/media/bell.mp3", "audio/mpeg", path=file)

    async def resolve(*_):
        return media

    monkeypatch.setattr(media_source, "async_resolve_media", resolve)
    await play(hass, player, "media-source://test/bell")
    [(shown_on, page)] = played.pages
    assert shown_on == viewer and "data:audio/mpeg;base64,ZGluZw==" in page

    played.answer = "NotAllowedError"
    with pytest.raises(HomeAssistantError, match="Tap the screen once"):
        await play(hass, player, "media-source://test/bell")
    assert hass.states.get(player).state == "idle"

    monkeypatch.setattr(media_player, "SOUND_LIMIT", 3)
    with pytest.raises(HomeAssistantError, match="too long"):
        await play(hass, player, "media-source://test/bell")
    for wrong in ("/config/secrets.yaml", "file:///etc/passwd"):
        with pytest.raises(HomeAssistantError, match="can only play"):
            await play(hass, player, wrong)
    assert len(played.pages) == 2


async def test_speech(hass, portal, setup, played, monkeypatch):
    from homeassistant.components import tts

    viewer = await portal.connect("Kitchen")
    await setup()

    async def result():
        yield b"he"
        yield b"llo"

    stream = SimpleNamespace(content_type="audio/mpeg", async_stream_result=result)
    monkeypatch.setattr(tts, "async_get_stream", lambda hass, token: {"a.mp3": stream}.get(token))

    async def resolve(*_):
        return media_source.PlayMedia("/api/tts_proxy/a.mp3", "audio/mpeg")

    monkeypatch.setattr(media_source, "async_resolve_media", resolve)
    await play(hass, entity(hass, "media_player", viewer, "speaker"), "media-source://tts/x")
    assert "base64,aGVsbG8=" in played.pages[0][1]
