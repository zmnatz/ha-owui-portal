"""Live video from Home Assistant's cameras, on a page or as a pop-up.

A page only gets addresses at Home Assistant, which plays the video as it does on
its own dashboards. Portal never gets a picture.
"""

from __future__ import annotations

import asyncio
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
from .api import PortalError
from .const import DOMAIN
from .coordinator import PortalCoordinator
from .screens import viewer_place

if TYPE_CHECKING:
    # Only there once Home Assistant has a camera, with what it needs installed.
    from homeassistant.components.camera import Camera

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


async def async_pop_up(
    coordinator: PortalCoordinator, entity_id: str, viewers: Iterable[str], seconds: int
) -> None:
    """Show a camera over what is on some viewers, for a while."""
    hass = coordinator.hass
    if (found := source(hass, entity_id)) is None:
        raise ServiceValidationError(f"{entity_id} is unavailable or off")
    state = hass.states.get(entity_id)
    page = pages.camera_overlay(state.name if state else entity_id, found)

    async def show(viewer: str) -> str | None:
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
