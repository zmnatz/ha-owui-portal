"""Run the integration against a real Portal server.

PORTAL_COMMAND is the `oportal` to start, such as one from a checkout. Without
it, the version in requirements-portal.txt is started.
"""

import asyncio
import contextlib
import itertools
import json
import os
import shlex
import socket
import subprocess
import sys
import time
import urllib.request
from http.cookies import SimpleCookie
from pathlib import Path

import aiohttp

# Before the test harness adds its own package of the same name.
import custom_components  # noqa: F401
import pytest
import pytest_socket
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "openwebui_portal"
ADMIN = "admin-key"
APP_SERVER = Path(__file__).parent.parent / "portal" / "portal_server.py"
FAKE_CAST = Path(__file__).parent / "fake_cast"
_addresses = itertools.count()


def _portal_command(app: bool) -> str:
    pins = Path(__file__).parent.parent / "requirements-portal.txt"
    version = next(
        line.removeprefix("oportal==")
        for line in pins.read_text().splitlines()
        if line.startswith("oportal==")
    )
    if app:
        return f"uvx --from oportal=={version} python {shlex.quote(str(APP_SERVER))}"
    return f"uvx oportal@{version}"


@contextlib.contextmanager
def serve(folder, key=ADMIN, port=None, approval=True, chromium="/bin/false", cast=False, app=None):
    """Run Portal with its data in a folder, on a free port unless one is given.

    It can add image screens, but only draws them with a real Chromium. With cast,
    it finds the display in tests/fake_cast, which keeps what it does in the folder.
    With app, it starts as in the app, with these settings from run.py.
    """
    pytest_socket.enable_socket()
    if port is None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
    process = subprocess.Popen(
        [
            *shlex.split(os.environ.get("PORTAL_COMMAND") or _portal_command(app is not None)),
            *("--isolated", "--host", "127.0.0.1", "--port", str(port)),
            *("--admin-api-key", key, "--cwd", str(folder)),
        ],
        # Portal limits how often one address may ask for approval.
        env={
            **os.environ,
            "PORTAL_FORWARDED_ALLOW_IPS": "127.0.0.1",
            "PORTAL_REQUIRE_APPROVAL": str(approval).lower(),
            "PORTAL_CHROMIUM": chromium,
            # run.py also gives the app its key and folder like this.
            **(
                {}
                if app is None
                else {"PORTAL_ADMIN_API_KEY": key, "PORTAL_DATA": str(folder / "data"), **app}
            ),
            **({"PYTHONPATH": str(FAKE_CAST), "FAKE_CAST": str(folder)} if cast else {}),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(300):
            try:
                urllib.request.urlopen(f"{url}/openapi.json", timeout=1).close()
                break
            except OSError:
                assert process.poll() is None, "Portal stopped"
                time.sleep(0.1)
        yield url
    finally:
        process.terminate()
        process.wait(10)


@pytest.fixture(scope="session")
def portal_url(tmp_path_factory):
    """Start Portal on a free port, with its own data."""
    with serve(tmp_path_factory.mktemp("portal")) as url:
        yield url


class Portal:
    """Portal's own API, as its Admin and its browsers use it."""

    def __init__(self, url, session):
        self.url, self.session = url, session
        self.streams = {}
        self.readers = []
        self.frozen = set()

    async def call(self, method, path, body=None, key=ADMIN, **params):
        async with self.session.request(
            method,
            self.url + path,
            json=body,
            params=params,
            headers={"X-API-Key": key},
        ) as response:
            assert response.status < 300, await response.text()
            return await response.json() if response.status != 204 else None

    async def ask(self, name):
        """Open Portal in a new browser, at an address of its own."""
        address = f"10.0.{next(_addresses) % 250}.1"
        async with self.session.post(
            f"{self.url}/pairings", json={"name": name}, headers={"X-Forwarded-For": address}
        ) as response:
            assert response.status == 200, await response.text()
            return await response.json(), SimpleCookie(response.headers["Set-Cookie"])

    async def pair(self, name):
        """Pair a browser and leave it offline."""
        pairing, cookie = await self.ask(name)
        await self.call("POST", "/admin/devices", {"id": pairing["id"], "name": name})
        value = next(iter(cookie.values()))
        return pairing["id"], {"Cookie": f"{value.key}={value.value}"}

    async def connect(self, name):
        """Pair a browser and open its event stream."""
        viewer, headers = await self.pair(name)
        stream = await self.session.get(
            f"{self.url}/events?viewer=true&register=true",
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=None),
        )
        self.streams[viewer] = stream
        client = None
        while not client:
            line = (await stream.content.readline()).decode()
            if line.startswith("id:"):
                client = line[3:].strip()
        async with self.session.post(
            f"{self.url}/viewers/{client}",
            headers=headers,
            json={"width": 960, "height": 600, "theme": "dark"},
        ) as response:
            assert response.status < 300, await response.text()
        self.readers.append(asyncio.create_task(self._draw(viewer, client, stream, headers)))
        return viewer

    async def image_screen(self, name, **options):
        """Add a screen for a device without a browser. Return its ID and link."""
        body = {"name": name, "image": {"width": 800, "height": 480, **options}}
        made = await self.call("POST", "/admin/screens", body)
        return made["id"], made["url"]

    async def _draw(self, viewer, client, stream, headers):
        """Answer pages that wait for one, as a browser does, unless it is frozen."""
        event = None
        async for raw in stream.content:
            line = raw.decode().strip()
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:") and event == "overlay":
                layer = json.loads(line[5:])
                if "portal.resolve" in (layer["content"] or "") and viewer not in self.frozen:
                    body = {"token": layer["token"], "action": "resolve", "value": True}
                    url = f"{self.url}/viewers/{client}"
                    async with self.session.post(url, headers=headers, json=body) as response:
                        assert response.status < 300, await response.text()
            elif not line:
                event = None

    async def screen(self, viewer):
        return await self.call("GET", "/portal", viewer=viewer)

    async def data(self, viewer):
        """Return what the integration sent to the page on screen."""
        screen = await self.screen(viewer)
        return json.loads(screen["state"].get("home_assistant", "null"))

    async def show(self, viewer, content):
        await self.call("POST", "/portal", {"viewer": viewer, "content": content})

    async def values(self, viewer, check, timeout=5):
        """Wait until the data on screen passes a check."""
        async with asyncio.timeout(timeout):
            while True:
                data = await self.data(viewer)
                if data and check(data["states"]):
                    return data["states"]
                await asyncio.sleep(0.1)


@pytest.fixture
async def portal(portal_url, socket_enabled):
    """Give each test a Portal without viewers or keys."""
    jar = aiohttp.DummyCookieJar()
    async with aiohttp.ClientSession(cookie_jar=jar) as session:
        server = Portal(portal_url, session)
        yield server
        for reader in server.readers:
            reader.cancel()
        await asyncio.gather(*server.readers, return_exceptions=True)
        for stream in server.streams.values():
            stream.close()
        for key in await server.call("GET", "/admin/keys"):
            await server.call("DELETE", f"/admin/keys/{key['id']}")
        listing = await server.call("GET", "/admin/devices")
        for viewer in listing["paired"]:
            await server.call("DELETE", f"/admin/devices/{viewer['id']}")
        for request in listing["pending"]:
            await server.call("DELETE", f"/admin/pairings/{request['id']}")


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Load this repository's integration."""


@pytest.fixture
async def setup(hass, portal):
    """Return a function that sets up the integration."""
    assert await async_setup_component(hass, "homeassistant", {})
    entries = []

    async def run(key=ADMIN):
        entry = MockConfigEntry(domain=DOMAIN, data={"url": portal.url, "api_key": key})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entries.append(entry)
        return entry

    yield run
    for entry in entries:
        if entry.state.recoverable and entry.state.value == "loaded":
            await hass.config_entries.async_unload(entry.entry_id)


def content(result):
    """Return a tool result as the model reads it."""
    return json.loads(json.dumps(result.data))
