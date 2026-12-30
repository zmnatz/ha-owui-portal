"""Start Portal, and connect it to Home Assistant.

Screens reach Portal over the network, so it runs as its own user, without the
Supervisor token and without access to Home Assistant's files. Only this script,
which takes no input from the network, has the token, and can read those files.
"""

import contextlib
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DOMAIN = "openwebui_portal"
PORT = 8000
PORTAL_USER = 10001
ANY_ADDRESS = "portal-any-address"
DATA = Path("/data")
CONFIG = Path("/private/homeassistant")
# In a copy of the integration that an earlier version of the app installed.
MARKER = ".portal_app"
MARKETPLACE = (
    "https://my.home-assistant.io/redirect/marketplace_repository/"
    "?owner=zmnatz&repository=ha-owui-portal&category=integration"
)
GUIDE = "https://github.com/zmnatz/ha-owui-portal#1-install-the-app"
# app-build.sh turns this on for app-develop. A test build points to how to
# get the integration's pre-release from the Marketplace.
TEST_BUILD = False
TEST_GUIDE = (
    "https://github.com/zmnatz/ha-owui-portal/blob/develop/docs/development.md"
    "#test-develop-in-home-assistant"
)
TEST_NOTICE = (
    f"This is a test build of Portal. It needs the integration's pre-release from "
    f"develop too: [turn on pre-releases in the Marketplace]({TEST_GUIDE})."
)


class Stopped(BaseException):
    """The app was asked to stop."""


def log(message: str) -> None:
    print(f"[app] {message}", flush=True)


def admin_key(options: dict) -> str:
    """Return the user's key, or one made on the first start."""
    if key := (options.get("admin_api_key") or "").strip():
        return key
    path = DATA / "admin_key"
    if not path.exists():
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


def missing_integration() -> str | None:
    """Return what to ask the user, unless the Marketplace has the integration.

    The app only reads: installing and updating the integration is up to the user.
    """
    folder = CONFIG / "custom_components" / DOMAIN
    if not (folder / "manifest.json").is_file():
        log("Home Assistant does not have the integration yet.")
        if TEST_BUILD:
            return TEST_NOTICE
        return (
            f"Portal is running. To connect it, [add the integration from the Marketplace]"
            f"({MARKETPLACE}), then confirm the connection. [Steps]({GUIDE})"
        )
    if (folder / MARKER).is_file():
        log("An earlier version of the app installed the integration. It gets no more updates.")
        if TEST_BUILD:
            return TEST_NOTICE
        return (
            f"The app no longer updates the integration. To keep getting updates, [install it "
            f"from the Marketplace]({MARKETPLACE}), over the one you have. Your screens and "
            f"dashboards stay. [Steps]({GUIDE})"
        )
    return None


def supervisor(path: str, body: dict) -> None:
    request = urllib.request.Request(
        f"http://supervisor/{path}",
        json.dumps(body).encode(),
        {
            "Authorization": f"Bearer {os.environ['SUPERVISOR_TOKEN']}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30):
        pass


def tell(what: str, path: str, body: dict, tries: int = 1) -> bool:
    """Send something to Home Assistant, which may still be starting."""
    for attempt in range(tries):
        try:
            supervisor(path, body)
            return True
        except (OSError, urllib.error.URLError) as err:
            problem = err
        if attempt + 1 < tries:
            time.sleep(10)
    log(f"Could not {what}: {problem}")
    return False


def wait_until_ready(portal: subprocess.Popen) -> bool:
    for _ in range(120):
        if portal.poll() is not None:
            return False
        with contextlib.suppress(OSError):
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=3).close()
            return True
        time.sleep(0.5)
    return False


def listen_address(options: dict) -> str:
    """Return a host for Portal to listen on.

    If expose_portal_port is false, only listen on localhost so it's not
    reachable from the network. Otherwise, listen on all addresses (IPv4 and IPv6).
    """
    if not options.get("expose_portal_port", True):
        return "127.0.0.1"
    try:
        with socket.socket(socket.AF_INET6) as probe:
            probe.bind(("::", 0))
        with open("/etc/hosts", "a") as file:
            file.write(f"\n0.0.0.0 {ANY_ADDRESS}\n:: {ANY_ADDRESS}\n")
        socket.getaddrinfo(ANY_ADDRESS, PORT)
    except OSError as err:
        log(f"Listening on IPv4 only: {err}")
        return "0.0.0.0"
    return ANY_ADDRESS


def lan_ip() -> str | None:
    """Return the LAN IP address, if we can find one."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1)
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        pass
    # Fallback: try to get IP from hostname
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return None


def write_lan_ip(options: dict) -> None:
    """Write the LAN IP for the ingress page to use. Non-blocking."""
    if not options.get("expose_portal_port", True):
        return
    try:
        ip = lan_ip()
    except OSError:
        return
    if ip:
        path = DATA / "portal_lan_ip"
        try:
            path.write_text(ip)
        except OSError:
            pass


def start_portal(options: dict, key: str) -> subprocess.Popen:
    folder = DATA / "portal"
    folder.mkdir(mode=0o700, exist_ok=True)
    os.chown(folder, PORTAL_USER, PORTAL_USER)
    # The image says how to start Chromium, as a user of its own.
    passed = ("PATH", "TZ", "PORTAL_CHROMIUM", "PORTAL_CHROMIUM_ISOLATED")
    env = {name: os.environ[name] for name in passed if name in os.environ}
    env |= {
        "HOME": str(folder),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PORTAL_ADMIN_API_KEY": key,
        "PORTAL_DATA": str(folder),
    }
    if proxies := (options.get("trusted_proxies") or "").strip():
        env["PORTAL_FORWARDED_ALLOW_IPS"] = proxies
    return subprocess.Popen(
        ["oportal", "--isolated", "--host", listen_address(options), "--port", str(PORT)],
        cwd=folder,
        env=env,
        user=PORTAL_USER,
        group=PORTAL_USER,
        extra_groups=[],
    )


def start_ingress() -> subprocess.Popen:
    """Start what Open Web UI opens, without anything that is private."""
    return subprocess.Popen(
        ["/opt/ingress.py"],  # by name, for its AppArmor profile
        cwd="/",
        env={},
        user=PORTAL_USER,
        group=PORTAL_USER,
        extra_groups=[],
    )


def connect(portal: subprocess.Popen, key: str) -> None:
    """Announce Portal to Home Assistant, and ask for the integration if it is missing."""
    if wait_until_ready(portal):
        # Home Assistant shows this once the integration is there. It keeps it
        # through restarts, and only announces it again when it changed.
        config = {"host": os.uname().nodename, "port": PORT, "api_key": key}
        tell("announce Portal", "discovery", {"service": DOMAIN, "config": config}, 3)
        if notice := missing_integration():
            message = {
                "title": "Open WebUI Portal",
                "message": notice,
                "notification_id": DOMAIN,
            }
            tell(
                "send a notification",
                "core/api/services/persistent_notification/create",
                message,
                30,
            )


def main() -> int:
    # Portal has to cross /data to reach its folder. The rest stays private.
    DATA.chmod(0o711)
    options = json.loads((DATA / "options.json").read_text())
    key = admin_key(options)

    def stop(*_: object) -> None:
        raise Stopped

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    write_lan_ip(options)
    portal = start_portal(options, key)
    ingress = start_ingress()
    try:
        connect(portal, key)
        # Portal stopped by itself, which the Supervisor should see as a failure.
        return portal.wait() or 1
    except Stopped:
        portal.terminate()
        portal.wait()
        return 0
    finally:
        ingress.kill()


if __name__ == "__main__":
    sys.exit(main())
