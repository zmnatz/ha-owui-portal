"""Live video from cameras, in pages and as a pop-up over a screen."""

import asyncio
import json
from base64 import b64encode
from datetime import timedelta

import pytest
from homeassistant.components.camera import (
    Camera,
    CameraEntityFeature,
    WebRTCAnswer,
    WebRTCCandidate,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from webrtc_models import RTCIceCandidateInit

from custom_components.openwebui_portal import cameras

from .conftest import DOMAIN
from .test_assist import tools  # noqa: F401
from .test_setup import device, make
from .test_timers import overlays

BASE = f"/api/{DOMAIN}/camera"


class Doorbell(Camera):
    """A camera that only has pictures."""

    _attr_name = "Front Door"

    def __init__(self, entity_id="camera.front_door"):
        super().__init__()
        self.entity_id = entity_id

    async def async_camera_image(self, width=None, height=None):
        return b"picture"


class Sharp(Doorbell):
    """A camera with pictures that are too big for the values of a page."""

    async def async_camera_image(self, width=None, height=None):
        return b"x" * 200_000


class Broken(Doorbell):
    """A camera that gives no picture."""

    async def async_camera_image(self, width=None, height=None):
        return None


class Streaming(Doorbell):
    """A camera with video that Home Assistant passes on."""

    _attr_supported_features = CameraEntityFeature.STREAM

    async def async_create_stream(self):
        return self.stream_made

    class stream_made:  # noqa: N801
        """Stands in for ffmpeg."""

        started = 0

        @staticmethod
        def add_provider(fmt):
            assert fmt == "hls"

        @classmethod
        async def start(cls):
            cls.started += 1

        @staticmethod
        def endpoint_url(fmt):
            return "/api/hls/abc/master_playlist.m3u8"


class Direct(Doorbell):
    """A camera that sends its video to the browser itself."""

    _attr_supported_features = CameraEntityFeature.STREAM
    broken = False

    def __init__(self):
        super().__init__()
        self.offers, self.closed = {}, asyncio.Event()

    async def async_handle_async_webrtc_offer(self, offer_sdp, session_id, send_message):
        self.offers[session_id] = offer_sdp
        if self.broken:
            raise HomeAssistantError("No answer")
        send_message(WebRTCAnswer("the answer"))
        send_message(WebRTCCandidate(RTCIceCandidateInit("a candidate", sdp_mid="0")))

    def close_webrtc_session(self, session_id):
        assert session_id in self.offers
        self.closed.set()


@pytest.fixture
async def add(hass):
    """Return a function that adds a camera."""
    assert await async_setup_component(hass, "camera", {})

    async def run(camera):
        await hass.data["camera"].async_add_entities([camera])
        return camera

    return run


@pytest.fixture
def popups(monkeypatch):
    """Record what is put over screens."""
    seen = []
    render = cameras.pages.camera_overlay

    def record(name, source):
        seen.append((name, source))
        return render(name, source)

    monkeypatch.setattr(cameras.pages, "camera_overlay", record)
    return seen


async def show(hass, *viewers, entity_id="camera.front_door", **data):
    await hass.services.async_call(
        DOMAIN,
        "show_camera",
        {"entity_id": entity_id, "device_id": [device(hass, v).id for v in viewers], **data},
        blocking=True,
    )


def kinds(source):
    return [video["type"] for video in source["video"]]


@pytest.mark.parametrize(
    ("camera", "expected"),
    [
        (Doorbell, ["mjpeg"]),
        (Streaming, ["hls", "mjpeg"]),
        (Direct, ["webrtc", "mjpeg"]),
    ],
)
async def test_a_page_gets_the_video_that_the_camera_has(
    hass, portal, setup, add, hass_client_no_auth, camera, expected
):
    viewer = await portal.connect("Kitchen")
    await setup()
    await add(camera())
    await make(hass, viewer, "Door", entities=["camera.front_door"], html="<p>Hi")
    item = (await portal.data(viewer))["states"]["camera.front_door"]
    assert kinds(item["camera"]) == expected
    # Home Assistant's own addresses work as they are.
    client = await hass_client_no_auth()
    response = await client.get(item["camera"]["image"])
    assert await response.read() == b"picture"
    # The attributes stay without them.
    assert not {"access_token", "entity_picture"} & item["attributes"].keys()


async def test_new_addresses_reach_the_page(hass, portal, setup, add):
    viewer = await portal.connect("Kitchen")
    await setup()
    camera = await add(Doorbell())
    await make(hass, viewer, "Door", entities=["camera.front_door"])
    camera.async_update_token()
    camera.async_write_ha_state()
    token = camera.access_tokens[-1]
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await portal.values(viewer, lambda s: token in s["camera.front_door"]["camera"]["image"])


async def test_no_video_from_a_camera_that_is_off_or_not_exposed(
    hass, portal, setup, add, tools  # noqa: F811
):
    viewer = await portal.connect("Kitchen")
    await setup()
    camera = Doorbell()
    camera._attr_is_on = False
    await add(camera)
    await make(hass, viewer, "Door", entities=["camera.front_door"])
    assert "camera" not in (await portal.data(viewer))["states"]["camera.front_door"]
    error, _ = await tools(
        "make_custom_page", name="Door", html="<p>", entities=["camera.front_door"]
    )
    assert error


async def test_popup_over_the_dashboard(hass, portal, setup, add, popups):
    kitchen, hall = await portal.connect("Kitchen"), await portal.connect("Hall")
    await setup()
    await add(Streaming())
    await make(hass, kitchen, "House", entities=[])
    before = (await portal.screen(kitchen))["content"]
    await show(hass, kitchen, seconds=1)
    assert await overlays(portal, kitchen) == {cameras.OVERLAY}
    assert await overlays(portal, hall) == set()
    [(name, source)] = popups
    assert name == "Front Door" and kinds(source) == ["hls", "mjpeg"]
    # Portal takes it away by itself, and what was there is still there.
    async with asyncio.timeout(5):
        while await overlays(portal, kitchen):
            await asyncio.sleep(0.1)
    assert (await portal.screen(kitchen))["content"] == before


async def test_popup_on_the_screens_that_are_there(hass, portal, setup, add):
    offline, _ = await portal.pair("Office")
    kitchen = await portal.connect("Kitchen")
    await setup()
    await add(Doorbell())
    with pytest.raises(HomeAssistantError, match="Office"):
        await show(hass, offline, kitchen)
    assert await overlays(portal, kitchen) == {cameras.OVERLAY}


@pytest.mark.parametrize("problem", ["_attr_is_on", "_attr_available"])
async def test_popup_needs_a_camera_that_works(hass, portal, setup, add, problem):
    viewer = await portal.connect("Kitchen")
    await setup()
    camera = Doorbell()
    setattr(camera, problem, False)
    await add(camera)
    for entity_id in ("camera.front_door", "camera.other"):
        with pytest.raises(ServiceValidationError, match=entity_id):
            await show(hass, viewer, entity_id=entity_id)
    assert await overlays(portal, viewer) == set()


async def test_a_limited_key_can_show_it(hass, portal, setup, add):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    await setup(key["key"])
    await add(Doorbell())
    await show(hass, viewer)
    assert await overlays(portal, viewer) == {cameras.OVERLAY}


async def test_the_stream_only_starts_when_it_is_asked_for(
    hass, portal, setup, add, hass_client_no_auth
):
    viewer = await portal.connect("Kitchen")
    await setup()
    camera = await add(Streaming())
    camera.stream_made.started = 0
    await make(hass, viewer, "Door", entities=["camera.front_door"])
    source = (await portal.data(viewer))["states"]["camera.front_door"]["camera"]
    assert camera.stream_made.started == 0
    client = await hass_client_no_auth()
    response = await client.get(source["video"][0]["url"], allow_redirects=False)
    assert response.status == 302
    assert response.headers["Location"] == "/api/hls/abc/master_playlist.m3u8"
    assert camera.stream_made.started == 1


async def test_only_with_the_cameras_token(hass, portal, setup, add, hass_client_no_auth):
    await setup()
    camera = await add(Direct())
    client = await hass_client_no_auth()
    token = camera.access_tokens[-1]
    for path in (
        f"{BASE}/camera.front_door/webrtc",
        f"{BASE}/camera.front_door/webrtc?token=x",
        f"{BASE}/camera.other/webrtc?token={token}",
    ):
        # Not 401, which could get a wall tablet banned.
        assert (await client.get(path)).status == 403
        assert (await client.post(path, data="offer")).status == 403
    # This camera has no such video.
    assert (await client.get(f"{BASE}/camera.front_door/hls?token={token}")).status == 404
    assert (await client.post(f"{BASE}/camera.front_door/hls?token={token}")).status == 404
    camera._attr_is_on = False
    camera.async_write_ha_state()
    assert (await client.get(f"{BASE}/camera.front_door/webrtc?token={token}")).status == 503
    assert not camera.offers


async def test_a_page_connects_to_the_camera(
    hass, portal, setup, add, hass_client_no_auth, monkeypatch
):
    monkeypatch.setattr(cameras, "KEEPALIVE_SECONDS", 0.05)
    await setup()
    camera = await add(Direct())
    client = await hass_client_no_auth()
    url = cameras.source(hass, "camera.front_door")["video"][0]["url"]
    # Pages are in a frame that belongs to no site.
    config = await client.get(url, headers={"Origin": "null"})
    assert config.headers["Access-Control-Allow-Origin"] == "*"
    assert "configuration" in await config.json()

    response = await client.post(url, data="the offer", headers={"Origin": "null"})
    assert response.headers["Access-Control-Allow-Origin"] == "*"
    lines = [json.loads(await response.content.readline()) for _ in range(2)]
    assert lines[0] == {"type": "answer", "answer": "the answer"}
    assert lines[1]["type"] == "candidate"
    assert lines[1]["candidate"]["candidate"] == "a candidate"
    assert list(camera.offers.values()) == ["the offer"]
    assert not camera.closed.is_set()
    response.close()  # The pop-up went away.
    async with asyncio.timeout(5):
        await camera.closed.wait()

    camera.broken = True
    assert (await client.post(url, data="the offer")).status == 502


PICTURE = f"data:image/jpeg;base64,{b64encode(b'picture').decode()}"


async def frame_with(hass, portal, setup, add, *cameras_):
    """Show a dashboard with cameras on an image screen. Return the screen."""
    frame, _ = await portal.image_screen("Frame")
    await setup()
    for camera in cameras_:
        await add(camera)
    await make(hass, frame, "Door", entities=[camera.entity_id for camera in cameras_])
    return frame


async def camera_on(portal, viewer, entity_id="camera.front_door"):
    return (await portal.data(viewer))["states"][entity_id]["camera"]


async def test_an_image_screen_gets_a_picture(hass, portal, has_devices, setup, add):
    """Portal draws it on the server, where a page cannot load anything from Home Assistant."""
    tablet = await portal.connect("Kitchen")
    frame = await frame_with(hass, portal, setup, add, Streaming())
    assert await camera_on(portal, frame) | {"home": None} == {
        "home": None,
        "image": PICTURE,
        "video": [],
    }
    await make(hass, tablet, "Door", entities=["camera.front_door"])
    assert kinds(await camera_on(portal, tablet)) == ["hls", "mjpeg"]


async def test_a_new_picture_follows(hass, portal, has_devices, setup, add, monkeypatch):
    monkeypatch.setattr(cameras, "PICTURE_AGE", 0)
    camera = Doorbell()
    frame = await frame_with(hass, portal, setup, add, camera)

    async def newer(width=None, height=None):
        return b"newer"

    camera.async_camera_image = newer
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    encoded = b64encode(b"newer").decode()
    await portal.values(frame, lambda s: encoded in s["camera.front_door"]["camera"]["image"])


async def test_pictures_are_made_to_fit(hass, portal, has_devices, setup, add, monkeypatch):
    """Portal takes 64 KiB of values for a screen, for all cameras together."""
    sizes = []

    def scale(image, width, height):
        # Eight times as small each way at most, as Home Assistant does it.
        sizes.append((width, height))
        return image.content[: len(image.content) * width * height // (800 * 480)]

    monkeypatch.setattr("homeassistant.components.camera.img_util.scale_jpeg_camera_image", scale)
    doors = [Sharp("camera.front_door"), Sharp("camera.back_door")]
    frame = await frame_with(hass, portal, setup, add, *doors)
    for camera in doors:
        image = (await camera_on(portal, frame, camera.entity_id))["image"]
        assert image.startswith("data:image/jpeg;base64,eHh4")
    assert sizes[:3] == [(800, 480), (400, 240), (200, 120)]


async def test_a_camera_that_fails_for_a_moment(
    hass, portal, has_devices, setup, add, monkeypatch
):
    monkeypatch.setattr(cameras, "PICTURE_AGE", 0)
    camera, tries = Doorbell(), []
    frame = await frame_with(hass, portal, setup, add, camera)

    async def fails(width=None, height=None):
        tries.append(1)

    camera.async_camera_image = fails
    # The last picture stays, and a camera that hangs is not asked again right away.
    for _ in range(3):
        await make(hass, frame, "Door", entities=["camera.front_door"])
        assert (await camera_on(portal, frame))["image"] == PICTURE
    assert len(tries) == 1
    # It must not pass for a live one for long.
    monkeypatch.setattr(cameras, "PICTURE_KEPT", 0)
    await make(hass, frame, "Door", entities=["camera.front_door"])
    assert (await camera_on(portal, frame))["image"].startswith("/api/camera_proxy/")


@pytest.mark.parametrize("camera", [Sharp, Broken])
async def test_an_address_when_there_is_no_picture_that_fits(
    hass, portal, has_devices, setup, add, monkeypatch, camera
):
    monkeypatch.setattr(
        "homeassistant.components.camera.img_util.scale_jpeg_camera_image",
        lambda image, *_: image.content,
    )
    frame = await frame_with(hass, portal, setup, add, camera())
    found = await camera_on(portal, frame)
    assert found["image"].startswith("/api/camera_proxy/camera.front_door?") and not found["video"]


async def test_popup_with_a_picture(hass, portal, has_devices, setup, add, popups):
    tablet = await portal.connect("Kitchen")
    frame, _ = await portal.image_screen("Frame")
    await setup()
    await add(Streaming())
    # Without Chromium, Portal has nowhere to put it.
    with pytest.raises(HomeAssistantError, match="Frame"):
        await show(hass, tablet, frame)
    seen = {tuple(kinds(source)): source["image"] for _, source in popups}
    assert seen[()] == PICTURE
    assert seen["hls", "mjpeg"].startswith("/api/camera_proxy/")
    assert await overlays(portal, tablet) == {cameras.OVERLAY}
