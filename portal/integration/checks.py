"""Finds screens that are connected but no longer draw what they are sent.

Portal lists a tablet as connected for as long as its connection is open. That
of a browser that hangs can stay open for hours.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .const import CHECK_FAILURES, CHECK_INTERVAL
from .coordinator import PortalCoordinator


class ScreenChecks:
    """Ask connected screens for an answer from time to time."""

    def __init__(self, hass: HomeAssistant, coordinator: PortalCoordinator) -> None:
        """Initialize without knowing anything."""
        self.hass = hass
        self.coordinator = coordinator
        # How many times in a row a viewer did not answer.
        self._failures: dict[str, int] = {}

    @callback
    def async_start(self) -> Callable[[], None]:
        """Start asking. Return how to stop."""
        return async_track_time_interval(
            self.hass, self._async_check, CHECK_INTERVAL, cancel_on_shutdown=True
        )

    @callback
    def frozen(self, viewer_id: str) -> bool | None:
        """Tell whether a screen stopped answering, or nothing if that is not known."""
        viewer = self.coordinator.data.get(viewer_id)
        if viewer is None or not viewer.connected or viewer_id not in self._failures:
            return None
        return self._failures[viewer_id] >= CHECK_FAILURES

    async def _async_check(self, _now: datetime | None = None) -> None:
        if not self.coordinator.last_update_success:
            return
        viewers = [viewer.id for viewer in self.coordinator.data.values() if viewer.connected]
        answers = await asyncio.gather(
            *(self.coordinator.client.async_responds(viewer) for viewer in viewers)
        )
        if not all(answers):
            # Portal itself may be gone, or the screen left. Neither is a frozen screen.
            await self.coordinator.async_refresh()
            if not self.coordinator.last_update_success:
                return
        self._failures = {
            viewer: 0 if answer else self._failures.get(viewer, 0) + 1
            for viewer, answer in zip(viewers, answers, strict=True)
            if (now := self.coordinator.data.get(viewer)) and now.connected
        }
        self.coordinator.async_update_listeners()
