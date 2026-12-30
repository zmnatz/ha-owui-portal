"""Plays announcements on a screen, such as those of tts.speak."""

from __future__ import annotations

from base64 import b64encode
from typing import Any

import aiohttp
from homeassistant.components import media_source
from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PortalConfigEntry, pages
from .api import Viewer
from .const import DOMAIN, SOUND_LIMIT
from .entity import PortalEntity, async_add_per_viewer

_SPEECH = "/api/tts_proxy/"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the speakers."""
    async_add_per_viewer(
        entry, async_add_entities, ScreenSpeaker, fits=lambda viewer: not viewer.image
    )
    coordinator = entry.runtime_data.coordinator
    registry = er.async_get(hass)

    @callback
    def remove_from_image_screens() -> None:
        """Remove speakers from before it was known that a screen only shows pictures."""
        for viewer in coordinator.data.values():
            unique_id = f"{viewer.id}_{ScreenSpeaker.key}"
            if viewer.image and (
                entity_id := registry.async_get_entity_id(Platform.MEDIA_PLAYER, DOMAIN, unique_id)
            ):
                registry.async_remove(entity_id)

    remove_from_image_screens()
    entry.async_on_unload(coordinator.async_add_listener(remove_from_image_screens))


class ScreenSpeaker(PortalEntity, MediaPlayerEntity):
    """The speaker of a screen, for short sounds."""

    key = "speaker"
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_media_content_type = MediaType.MUSIC
    _attr_supported_features = (
        MediaPlayerEntityFeature.PLAY_MEDIA | MediaPlayerEntityFeature.MEDIA_ANNOUNCE
    )

    def __init__(self, entry: PortalConfigEntry, viewer: Viewer) -> None:
        """Initialize the speaker."""
        super().__init__(entry, viewer)
        self._playing = 0

    @property
    def available(self) -> bool:
        """Return whether the screen is there to play something."""
        return super().available and self.viewer.connected

    @property
    def state(self) -> MediaPlayerState:
        """Return whether something plays."""
        return MediaPlayerState.PLAYING if self._playing else MediaPlayerState.IDLE

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Play a sound, and return once it is over."""
        sound, mime_type = await _async_read(self.hass, media_id, self.entity_id)
        page = pages.sound(f"data:{mime_type};base64,{b64encode(sound).decode()}")
        self._playing += 1
        self.async_write_ha_state()
        try:
            problem = await self.manager.client.async_play(self.viewer_id, page)
        finally:
            self._playing -= 1
            self.async_write_ha_state()
        if problem == "NotAllowedError":
            raise HomeAssistantError(
                f"The browser of {self.viewer.name if self.viewer else 'this screen'} does not "
                "allow sound yet. Tap the screen once, or allow autoplay in the browser."
            )
        if problem:
            raise HomeAssistantError(f"The screen could not play this: {problem}")


async def _async_read(hass: HomeAssistant, media_id: str, entity_id: str) -> tuple[bytes, str]:
    """Return a sound and its type.

    It goes to the screen as part of a page, because a screen may be at an
    address from which it cannot reach Home Assistant's files.
    """
    url, mime_type, path = media_id, None, None
    if media_source.is_media_source_id(media_id):
        media = await media_source.async_resolve_media(hass, media_id, entity_id)
        url, mime_type, path = media.url, media.mime_type, media.path
    sound = b""
    if url.startswith(_SPEECH):
        from homeassistant.components import tts  # noqa: PLC0415

        stream = tts.async_get_stream(hass, url.removeprefix(_SPEECH))
        if stream is None:
            raise HomeAssistantError("This speech is no longer there")
        mime_type = stream.content_type
        async for chunk in stream.async_stream_result():
            sound += chunk
            _check(len(sound))
    elif path is not None:
        _check((await hass.async_add_executor_job(path.stat)).st_size)
        sound = await hass.async_add_executor_job(path.read_bytes)
    elif url.startswith(("http://", "https://")):
        try:
            async with async_get_clientsession(hass).get(
                url, timeout=aiohttp.ClientTimeout(total=30), raise_for_status=True
            ) as response:
                mime_type = mime_type or response.content_type
                async for chunk in response.content.iter_chunked(65536):
                    sound += chunk
                    _check(len(sound))
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise HomeAssistantError(f"Could not get the sound: {err!r}") from err
    else:
        raise HomeAssistantError("A screen can only play speech, media files and web addresses")
    if not (mime_type or "").startswith("audio/"):
        raise HomeAssistantError(f"This is not a sound but {mime_type or 'unknown'}")
    return sound, mime_type


def _check(size: int) -> None:
    if size > SOUND_LIMIT:
        raise HomeAssistantError("This is too long for a screen, which plays about a minute")
