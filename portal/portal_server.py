#!/app/.venv/bin/python
"""Start Portal, and have Google Cast displays load pictures from the app's port.

Portal gives a display the address of its own network interface. In the app, that
is on an internal network. run.py passes on what the Supervisor knows: the
addresses of the machine, and the port that the app has there.
"""

import os
import sys
from ipaddress import ip_address, ip_interface
from urllib.parse import urlsplit

from fastapi import HTTPException
from oportal import cast
from oportal.cli import main

CLOSED = (
    "Displays load pictures from the app's own port. Open port 8000 under Network in "
    "the app's Configuration tab, then restart the app"
)


def origin(display: str) -> str | None:
    """Return where a display at this address finds Portal, if it can."""
    port = os.environ.get("APP_PORT")
    addresses = [ip_interface(item) for item in os.environ.get("APP_ADDRESSES", "").split()]
    if not port or not addresses:
        return None
    # On the display's own network, or else the machine's main address, which is first.
    near = (item for item in addresses if ip_address(display) in item.network)
    return f"http://{next(near, addresses[0]).ip}:{port}"


portal_play = cast.play


async def play(device, url, picture, started):
    """Cast as Portal does, with an address that the display can reach."""
    if (reachable := origin(device.host)) is None:
        started.set_exception(HTTPException(409, CLOSED))
        return
    await portal_play(device, reachable + urlsplit(url).path, picture, started)


cast.play = play

if __name__ == "__main__":
    sys.exit(main())
