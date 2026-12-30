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


def version(folder: Path) -> tuple[int, ...]:
    """Return an integration's version, or nothing if it has no usable one."""
    try:
        text = json.loads((folder / "manifest.json").read_text())["version"]
        return tuple(int(part) for part in text.split("."))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ()


def same_code(one: Path, other: Path) -> bool:
    """Tell whether two copies differ in nothing but their version.

    The integration has the app's version, so it changes with every update.
    """

    def files(folder: Path) -> dict[str, object]:
        found: dict[str, object] = {}
        for path in folder.rglob("*"):
            if path.is_file() and path.name != MARKER and "__pycache__" not in path.parts:
                content: object = path.read_bytes()
                if path == folder / "manifest.json":
                    with contextlib.suppress(ValueError, TypeError, AttributeError):
                        content = json.loads(content)
                        content.pop("version", None)
                found[str(path.relative_to(folder))] = content
        return found

    return files(one) == files(other)


def outdated() -> bool:
    """Tell whether Home Assistant has an older integration than the app needs."""
    target = CONFIG / "custom_components" / DOMAIN
    return (
        target.exists() and version(target) < version(SOURCE) and not same_code(target, SOURCE)
    )


def install_integration() -> bool:
    """Copy the integration to Home Assistant. Return whether to ask for a restart.

    An integration with updates.py sees that it was replaced, and asks for the
    restart itself, in Settings > Updates.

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
    restart = not (target.exists() and same_code(target, SOURCE))
    asks_itself = (target / "updates.py").is_file()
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
    if restart:
        log("Installed the integration. Restart Home Assistant to load it.")
    else:
        log("Updated the integration's version. No restart is needed.")
    return restart and not asks_itself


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


def connect(portal: subprocess.Popen, key: str, notice: str | None) -> None:
    """Announce Portal to Home Assistant."""
    if wait_until_ready(portal):
        # Home Assistant shows this once the integration is there. It keeps it
        # through restarts, and only announces it again when it changed.
        config = {"host": os.uname().nodename, "port": PORT, "api_key": key}
        tell("announce Portal", "discovery", {"service": DOMAIN, "config": config}, 3)
        if notice:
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

    installed = False
    if options.get("install_integration", True):
        try:
            installed = install_integration()
        except OSError as err:
            log(f"Could not install the integration: {err}")

    notice = None
    if installed:
        notice = "Restart Home Assistant to finish. Portal is then connected by itself."
    elif outdated():
        log("The installed integration is too old to connect by itself.")
        notice = (
            "Your Open WebUI Portal integration is too old for the app. Update it where you "
            "installed it, such as Settings > Marketplace, and restart Home Assistant. "
            "Portal is then connected by itself."
        )

    def stop(*_: object) -> None:
        raise Stopped

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    portal = start_portal(options, key)
    ingress = start_ingress()
    try:
        connect(portal, key, notice)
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
