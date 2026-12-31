"""Give each screen a tag in Portal with the name of its area.

Portal's own tools can then send to a room. Tags that someone set in Portal's Admin
stay, so this remembers which one it added itself.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .api import PortalClient, PortalError
from .const import DOMAIN, LOGGER

# What Portal allows.
TAG_LENGTH = 32
TAG_LIMIT = 16


def tag_for(area: str) -> str:
    """Return the tag for an area's name, as Portal keeps it. Commas separate tags there."""
    name = "".join(char if char.isprintable() and char != "," else " " for char in area)
    return " ".join(name.casefold().split())[:TAG_LENGTH].strip()


def _store(hass: HomeAssistant) -> Store[dict[str, str]]:
    return Store(hass, 1, f"{DOMAIN}.area_tags")


class AreaTags:
    """Keeps the tags of screens in line with their areas."""

    def __init__(self, hass: HomeAssistant, client: PortalClient) -> None:
        """Initialize without tags."""
        self._client = client
        self._store = _store(hass)
        # The tag that this added, by viewer.
        self._added: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        """Load which tags are ours. Do this before the first sync."""
        self._added = await self._store.async_load() or {}

    async def async_sync(
        self, listed: Mapping[str, list[str]], areas: Mapping[str, str | None]
    ) -> None:
        """Update the tags of the viewers whose area has another name than their tag.

        `listed` has the tags that Portal just gave, and `areas` the names of areas.
        """
        async with self._lock:
            wanted = {
                viewer: tag_for(area) if area else ""
                for viewer, area in areas.items()
                if viewer in listed
            }
            if not any(self._outdated(viewer, listed[viewer], tag) for viewer, tag in wanted.items()):
                return
            before = dict(self._added)
            try:
                # An update replaces the whole list, so start from the latest.
                latest = await self._client.async_tags()
                for viewer, tag in wanted.items():
                    if viewer in latest and self._outdated(viewer, latest[viewer], tag):
                        await self._async_update(viewer, latest[viewer], tag)
            except PortalError as err:
                LOGGER.debug("Could not update the tags of screens: %s", err)
            finally:
                if self._added != before:
                    await self._store.async_save(self._added)

    def _outdated(self, viewer: str, tags: list[str], tag: str) -> bool:
        added = self._added.get(viewer)
        if added and added != tag:
            return True
        return bool(tag) and tag not in tags and len(tags) < TAG_LIMIT

    async def _async_update(self, viewer: str, tags: list[str], tag: str) -> None:
        added = self._added.get(viewer)
        kept = [item for item in tags if item != added]
        adds = bool(tag) and tag not in kept and len(kept) < TAG_LIMIT
        new = [*kept, tag] if adds else kept
        if set(new) != set(tags):
            await self._client.async_set_tags(viewer, new)
        if adds:
            self._added[viewer] = tag
        else:
            self._added.pop(viewer, None)


async def async_remove_store(hass: HomeAssistant) -> None:
    """Forget which tags are ours, because the integration is removed. The tags stay."""
    await _store(hass).async_remove()
