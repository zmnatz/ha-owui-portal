"""Live video from Home Assistant's cameras, on a page or as a pop-up.

A page only gets addresses at Home Assistant, which plays the video as it does on
its own dashboards. Portal never gets a picture, except for image screens. Those it
draws on the server, where a page cannot reach Home Assistant.
"""

from __future__ import annotations

import asyncio
import time
from base64 import b64encode
from collections.abc import Iterable
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.json import json_dumps
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util.ulid import ulid

from . import pages
from .api import PortalError, Viewer
from .const import DOMAIN, LOGGER, PICTURE_AGE, PICTURE_KEPT, PICTURE_LIMIT, PICTURE_SECONDS
from .coordinator import PortalCoordinator
from .screens import viewer_place

if TYPE_CHECKING:
    # Only there once Home Assistant has a camera, with what it needs installed.
    from homeassistant.components.camera import Camera, Image

OVERLAY = "home_assistant_camera"
# How soon to notice that a page is gone, and end the camera's connection to it.
KEEPALIVE_SECONDS = 10
_DOMAIN = "camera"
_BASE = f"/api/{DOMAIN}/camera"
# Pages are in a frame that belongs to no site. The camera's token guards this.
_HEADERS = {"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"}


@callback
def _find(hass: HomeAssistant, entity_id: str) -> Camera | None:
    component = hass.data.get(_DOMAIN)
    return component.get_entity(entity_id) if component else None


@callback
def _kinds(camera: Camera) -> list[str]:
    """Return the kinds of video that Home Assistant has for a camera, best first."""
    has = camera.camera_capabilities.frontend_stream_types
    return [kind for kind, name in (("webrtc", "web_rtc"), ("hls", "hls")) if name in has]


@callback
def source(hass: HomeAssistant, entity_id: str) -> dict[str, Any] | None:
    """Return where a page finds a camera's video, unless the camera is off or unavailable.

    The addresses work for five to ten minutes. Video that plays goes on after that.
    """
    if not (camera := _find(hass, entity_id)) or not camera.available or not camera.is_on:
        return None
    query = f"?token={camera.access_tokens[-1]}"
    try:
        home = get_url(hass, allow_cloud=False)
    except NoURLAvailableError:
        home = None
    return {
        # Only for screens that open Portal at its own address.
        "home": home,
        "image": f"/api/camera_proxy/{entity_id}{query}",
        "video": [
            *(
                {"type": kind, "url": f"{_BASE}/{entity_id}/{kind}{query}"}
                for kind in _kinds(camera)
            ),
            {"type": "mjpeg", "url": f"/api/camera_proxy_stream/{entity_id}{query}"},
        ],
    }


async def _async_snapshot(hass: HomeAssistant, entity_id: str) -> Image | None:
    from homeassistant.components.camera import async_get_image  # noqa: PLC0415

    try:
        return await async_get_image(hass, entity_id, timeout=PICTURE_SECONDS)
    except Exception as err:  # noqa: BLE001 - whatever a camera's integration raises
        LOGGER.debug("No picture from %s: %s", entity_id, err)
        return None


def _encode(image: Image, viewer: Viewer, room: int) -> str | None:
    """Return a picture as an address of its own, no bigger than there is room for.

    Home Assistant can only make a JPEG smaller, down to an eighth. Takes a while.
    """
    from homeassistant.components.camera import img_util  # noqa: PLC0415

    width, height = viewer.width or 1280, viewer.height or 720
    content = image.content
    for part in (1, 2, 4, 8):
        if image.content_type in ("image/jpeg", "image/jpg"):
            content = img_util.scale_jpeg_camera_image(image, width // part, height // part)
        start = f"data:{image.content_type};base64,"
        if len(start) + (len(content) + 2) // 3 * 4 <= room:
            return start + b64encode(content).decode()
    return None


class Pictures:
    """Pictures of cameras in place of their video, for image screens."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize without pictures."""
        self.hass = hass
        # The latest of each camera: (taken, image, last_failed_attempt).
        # last_failed_attempt is the time of the last failed snapshot attempt,
        # used to back off when a camera is failing.
        self._latest: dict[str, tuple[float, Image | None, float | None]] = {}

    async def async_replace(
        self, sources: list[tuple[str, dict[str, Any]]], viewer: Viewer, room: int
    ) -> None:
        """Put pictures in place of the addresses of cameras, which share the room there is."""

        async def replace(entity_id: str, found: dict[str, Any]) -> None:
            image = await self._async_latest(entity_id)
            await _async_replace(self.hass, found, image, viewer, room // len(sources))

        await asyncio.gather(*(replace(*item) for item in sources))

    async def _async_latest(self, entity_id: str) -> Image | None:
        entry = self._latest.get(entity_id)
        if entry is None:
            taken, image, last_failed_attempt = None, None, None
        else:
            taken, image, last_failed_attempt = entry
        now = time.monotonic()
        if taken is None:
            image = await _async_snapshot(self.hass, entity_id)
            self._latest[entity_id] = (now, image, None)
        elif now - taken >= PICTURE_AGE:
            # Check backoff: don't retry if last failed attempt was recent (within PICTURE_KEPT).
            if last_failed_attempt is not None and now - last_failed_attempt < PICTURE_KEPT:
                # In backoff period, return cached image.
                pass
            else:
                fresh = await _async_snapshot(self.hass, entity_id)
                if fresh is not None:
                    image = fresh
                    taken = now
                    last_failed_attempt = None
                elif image is None or now - taken >= PICTURE_KEPT:
                    image = fresh  # None
                    taken = now
                    last_failed_attempt = None
                else:
                    last_failed_attempt = now
            self._latest[entity_id] = (taken, image, last_failed_attempt)
        return image


async def _async_replace(
    hass: HomeAssistant, found: dict[str, Any], image: Image | None, viewer: Viewer, room: int
) -> None:
    """Take the video out of what a page gets, and put a picture in if there is one that fits.

    Without one the address stays, for a Portal that may use the home network.
    """
    found["video"] = []
    if image and (url := await hass.async_add_executor_job(_encode, image, viewer, room)):
        found["image"] = url


async def async_pop_up(
    coordinator: PortalCoordinator, entity_id: str, viewers: Iterable[str], seconds: int
) -> None:
    """Show a camera over what is on some viewers, for a while."""
    hass = coordinator.hass
    if (found := source(hass, entity_id)) is None:
        raise ServiceValidationError(f"{entity_id} is unavailable or off")
    state = hass.states.get(entity_id)
    name = state.name if state else entity_id
    video = pages.camera_overlay(name, found)

    async def render(viewer: Viewer | None) -> str:
        if viewer is None or not viewer.image:
            return video
        still = dict(found)
        # Not one from before someone was at the door.
        image = await _async_snapshot(hass, entity_id)
        await _async_replace(hass, still, image, viewer, PICTURE_LIMIT)
        return pages.camera_overlay(name, still)

    async def show(viewer: str) -> str | None:
        page = await render(coordinator.data.get(viewer))
        try:
            await coordinator.client.async_overlay(viewer, page, seconds, OVERLAY)
        except PortalError as err:
            known = coordinator.data.get(viewer)
            return f"{viewer_place(coordinator, known)[0] if known else viewer} ({err})"
        return None

    # One that is off must not keep the others from showing who is at the door.
    problems = [name for name in await asyncio.gather(*map(show, viewers)) if name]
    if problems:
        raise HomeAssistantError(f"Could not show the camera on {', '.join(problems)}")


class CameraVideoView(HomeAssistantView):
    """What Home Assistant's own pages do over their websocket, for pages without a login.

    Like Home Assistant's own addresses for cameras, this needs the camera's token.
    """

    name = f"api:{DOMAIN}:camera"
    url = f"{_BASE}/{{entity_id}}/{{kind:hls|webrtc}}"
    requires_auth = False

    def _camera(self, request: web.Request, entity_id: str, kind: str) -> Camera:
        camera = _find(request.app[KEY_HASS], entity_id)
        if camera is None or request.query.get("token") not in camera.access_tokens:
            raise web.HTTPForbidden
        if not camera.is_on:
            raise web.HTTPServiceUnavailable
        if kind not in _kinds(camera):
            raise web.HTTPNotFound
        return camera

    async def get(self, request: web.Request, entity_id: str, kind: str) -> web.Response:
        """Start a stream and go to it, or say how to connect to the camera."""
        camera = self._camera(request, entity_id, kind)
        if kind == "webrtc":
            config = camera.async_get_webrtc_client_configuration()
            return self.json(config.to_frontend_dict(), headers=_HEADERS)
        from homeassistant.components.camera import async_request_stream  # noqa: PLC0415

        try:
            location = await async_request_stream(request.app[KEY_HASS], entity_id, "hls")
        except (HomeAssistantError, TimeoutError) as err:
            raise web.HTTPBadGateway from err
        return web.Response(status=HTTPStatus.FOUND, headers={**_HEADERS, "Location": location})

    async def post(self, request: web.Request, entity_id: str, kind: str) -> web.StreamResponse:
        """Pass a page's offer on to the camera, and what it answers back, a line each.

        This stays open for as long as the page plays the video.
        """
        camera = self._camera(request, entity_id, kind)
        if kind != "webrtc":
            raise web.HTTPNotFound
        offer = await request.text()
        session = ulid()
        messages: asyncio.Queue[Any] = asyncio.Queue()
        response = web.StreamResponse(
            headers={
                **_HEADERS,
                "Content-Type": "application/x-ndjson",
                "X-Accel-Buffering": "no",
            }
        )
        try:
            try:
                await camera.async_handle_async_webrtc_offer(offer, session, messages.put_nowait)
            except (HomeAssistantError, TimeoutError) as err:
                raise web.HTTPBadGateway from err
            await response.prepare(request)
            while True:
                line = ""
                try:
                    async with asyncio.timeout(KEEPALIVE_SECONDS):
                        line = json_dumps((await messages.get()).as_dict())
                except TimeoutError:
                    pass  # An empty line shows whether the page is still there.
                await response.write(f"{line}\n".encode())
        except ConnectionResetError:
            return response
        finally:
            camera.close_webrtc_session(session)
