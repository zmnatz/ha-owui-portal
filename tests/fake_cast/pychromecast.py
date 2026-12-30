"""In place of the library that Portal casts with, for tests: one display, in a folder.

`played` has the picture addresses it was sent. Whoever makes `taken` uses the
display for something else.
"""

import os
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

FOLDER = Path(os.environ["FAKE_CAST"])
INFO = SimpleNamespace(
    uuid=UUID(int=1),
    friendly_name="Kitchen display",
    host="127.0.0.1",
    port=8009,
    model_name="Nest Hub",
    cast_type="cast",
)


class PyChromecastError(Exception):
    pass


class CastBrowser:
    def __init__(self, listener, zconf):
        self.devices = {INFO.uuid: INFO}

    def start_discovery(self):
        pass

    def stop_discovery(self):
        pass


class Receiver:
    def __init__(self):
        self.socket_client = SimpleNamespace(is_connected=True)
        self.media_controller = self

    @property
    def status(self):
        return SimpleNamespace(session_id="other" if (FOLDER / "taken").exists() else "portal")

    def wait(self, timeout):
        pass

    def play_media(self, url, content_type, title):
        with (FOLDER / "played").open("a") as file:
            file.write(f"{url}\n")

    def block_until_active(self, timeout):
        pass

    def disconnect(self, timeout):
        pass


def get_chromecast_from_host(host, timeout):
    return Receiver()


discovery = SimpleNamespace(CastBrowser=CastBrowser, SimpleCastListener=object)
error = SimpleNamespace(PyChromecastError=PyChromecastError)
