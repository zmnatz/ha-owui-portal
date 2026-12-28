"""Start Portal, and connect it to Home Assistant.

Screens reach Portal over the network, so it runs as its own user, without the
Supervisor token and without access to Home Assistant's files. Only this script,
which takes no input from the network, has those.
"""

import contextlib
import hashlib
import json
import os
import secrets
import shutil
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
SOURCE = Path("/private/integration")
CONFIG = Path("/private/homeassistant")
MARKER = ".portal_app"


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


def digest(folder: Path) -> str:
    """Return a hash of an integration's files, without what Python adds."""
    result = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.name != MARKER and "__pycache__" not in path.parts:
            result.update(f"{path.relative_to(folder)}\0".encode())
            result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def install_integration() -> bool:
    """Copy the integration to Home Assistant. Return whether it changed.

    The marker holds the hash of what the app installed. Without it, or when the
    files differ from it, the copy belongs to the Marketplace or the user.
    """
    parent = CONFIG / "custom_components"
    target = parent / DOMAIN
    if target.is_symlink() or target.exists():
        marker = target / MARKER
        if not marker.is_file() or marker.read_text().strip() != digest(target):
            log("The integration was installed another way. Leaving it alone.")
            return False
        if digest(target) == digest(SOURCE):
            return False
    parent.mkdir(exist_ok=True)
    new, old = parent / f".{DOMAIN}.new", parent / f".{DOMAIN}.old"
    for path in (new, old):
        shutil.rmtree(path, ignore_errors=True)
    shutil.copytree(SOURCE, new)
    (new / MARKER).write_text(digest(new))
    if target.exists():
        target.rename(old)
    new.rename(target)
    shutil.rmtree(old, ignore_errors=True)
    log("Installed the integration. Restart Home Assistant to load it.")
    return True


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


def listen_address() -> str:
    """Return a host for Portal to listen on, over IPv4 and IPv6.

    Docker passes IPv6 connections on to the app, but Portal takes one host. It
    listens on every address that a name has, so this makes a name with both.
    """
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


def start_portal(options: dict, key: str) -> subprocess.Popen:
    folder = DATA / "portal"
    folder.mkdir(mode=0o700, exist_ok=True)
    os.chown(folder, PORTAL_USER, PORTAL_USER)
    env = {name: os.environ[name] for name in ("PATH", "TZ") if name in os.environ}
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
        ["oportal", "--isolated", "--host", listen_address(), "--port", str(PORT)],
        cwd=folder,
        env=env,
        user=PORTAL_USER,
        group=PORTAL_USER,
        extra_groups=[],
    )


def connect(portal: subprocess.Popen, key: str, installed: bool) -> None:
    """Announce Portal to Home Assistant."""
    if wait_until_ready(portal):
        # Home Assistant shows this once the integration is there. It keeps it
        # through restarts, and only announces it again when it changed.
        config = {"host": os.uname().nodename, "port": PORT, "api_key": key}
        tell("announce Portal", "discovery", {"service": DOMAIN, "config": config}, 3)
        if installed:
            message = {
                "title": "Open WebUI Portal",
                "message": "Restart Home Assistant to finish. Then go to Settings > "
                "Devices & services, where Portal is discovered, and select Add.",
                "notification_id": DOMAIN,
            }
            tell(
                "ask for a restart",
                "core/api/services/persistent_notification/create",
                message,
                30,
            )


def main() -> int:
    # Portal has to cross /data to reach its folder. The rest stays private.
    DATA.chmod(0o711)
    options = json.loads((DATA / "options.json").read_text())
    key = admin_key(options)

    installed = False
    if options.get("install_integration", True):
        try:
            installed = install_integration()
        except OSError as err:
            log(f"Could not install the integration: {err}")

    def stop(*_: object) -> None:
        raise Stopped

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    portal = start_portal(options, key)
    try:
        connect(portal, key, installed)
        # Portal stopped by itself, which the Supervisor should see as a failure.
        return portal.wait() or 1
    except Stopped:
        portal.terminate()
        portal.wait()
        return 0


if __name__ == "__main__":
    sys.exit(main())
