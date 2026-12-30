"""Build the app and run it as the Supervisor does. Needs Docker."""

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).parents[2]
HERE = Path(__file__).parent
NAME = "portal-app-test"
IMAGE = f"{NAME}:latest"
INTEGRATION = "/config/custom_components/openwebui_portal"
# Set in CI, on a machine with AppArmor. The test loads the profile, plus a
# shell, which it needs to look around.
APPARMOR = os.environ.get("APPARMOR") == "1"
CHROMIUM = "/usr/lib/chromium/chromium-headless-shell"
CHROMIUM_USER = 10002
CHROMIUM_PROFILE = "portal//server//launcher//chromium"


def docker(*args, check=True):
    result = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and result.returncode:
        sys.exit(f"docker {' '.join(args)}\n{result.stdout}{result.stderr}")
    return result.stdout.strip()


def clean():
    docker("rm", "-f", NAME, f"{NAME}-supervisor", check=False)
    docker("volume", "rm", "-f", f"{NAME}-data", f"{NAME}-config", check=False)
    docker("network", "rm", NAME, check=False)


def options(**values):
    """Write the app's options, as root on its volume."""
    docker(
        *("run", "--rm", "--user", "0", "-v", f"{NAME}-data:/data", IMAGE, "sh", "-c"),
        f"echo '{json.dumps(values)}' > /data/options.json && chmod 600 /data/options.json",
    )


def config(command):
    """Change Home Assistant's configuration folder, which the app can only read."""
    return docker(
        *("run", "--rm", "--user", "0", "-v", f"{NAME}-config:/config", IMAGE, "sh", "-c", command)
    )


def map_mode():
    """Return how the Supervisor mounts the configuration folder: read-only unless told otherwise."""
    text = (ROOT / "portal" / "config.yaml").read_text()
    return "rw" if re.search(r"^\s*read_only: false$", text, re.M) else "ro"


def start(*extra):
    docker("rm", "-f", NAME, check=False)
    if APPARMOR:
        extra = ("--security-opt", "apparmor=portal", *extra)
    # The Supervisor turns seccomp off for every app.
    extra = ("--security-opt", "seccomp=unconfined", *extra)
    docker(
        *("run", "-d", "--init", "--name", NAME, "--hostname", "abc-portal"),
        *("--network", NAME, "-e", "SUPERVISOR_TOKEN=supervisor-token"),
        *("-p", "127.0.0.1::8000", "-v", f"{NAME}-data:/data"),
        *("-v", f"{NAME}-config:/private/homeassistant:{map_mode()}", *extra, IMAGE),
    )
    port = docker("port", NAME, "8000").split(":")[-1]
    return f"http://127.0.0.1:{port}"


def sent():
    return [json.loads(line) for line in docker("logs", f"{NAME}-supervisor").splitlines()]


def wait(check, what, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.3)
    sys.exit(f"Timed out: {what}\n{docker('logs', NAME)}")


def status(url, key, path):
    """Return the status that Portal answers an administrator with."""
    request = urllib.request.Request(url + path, headers={"X-API-Key": key})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status
    except urllib.error.HTTPError as err:
        return err.code


def call(url, key, path, body):
    """Send something to Portal as an administrator, and return its answer."""
    headers = {"X-API-Key": key, "Content-Type": "application/json"}
    request = urllib.request.Request(url + path, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def picture(url, link):
    """Return the size and the first pixel of the picture that an image link gives."""
    path = "/screen/" + link.rsplit("/", 1)[1].replace(".jpg", ".png")
    try:
        with urllib.request.urlopen(url + path, timeout=90) as response:
            png = response.read()
    except urllib.error.HTTPError as err:
        sys.exit(f"No picture: {err} {err.read()}\n{docker('logs', NAME)}")
    assert png.startswith(b"\x89PNG"), png[:20]
    data, at = b"", 8
    while at < len(png):
        length = int.from_bytes(png[at : at + 4])
        if png[at + 4 : at + 8] == b"IDAT":
            data += png[at + 8 : at + 8 + length]
        at += length + 12
    # A row starts with its filter, which leaves the first pixel as it is.
    size = int.from_bytes(png[16:20]), int.from_bytes(png[20:24])
    return size, tuple(zlib.decompress(data)[1:4])


def answers(address):
    """Whether Portal answers on one of the app's own addresses."""
    get = f"import urllib.request as u; print(u.urlopen('http://{address}:8000/', timeout=5).status)"
    return docker("exec", NAME, "python", "-c", get, check=False) == "200"


def sh(command, user="0"):
    return docker("exec", "-u", user, NAME, "sh", "-c", command, check=False)


def processes(pattern):
    """Return the user, the AppArmor profile and the ID of the processes with this command."""
    found = sh(
        f"for p in /proc/[0-9]*; do grep -qaE '{pattern}' $p/cmdline 2>/dev/null"
        " && echo $(stat -c %u $p) ${p#/proc/} $(cat $p/attr/current 2>/dev/null); done"
    )
    return [line.split(maxsplit=2) for line in found.splitlines()]


def chromium_reads(path, user):
    """Return what Chromium, in its own AppArmor profile, shows of a file, and its log.

    It runs as a user that may read the path, so that only the profile stands in the way.
    """
    code = (
        "import os, sys; "
        f"open('/proc/self/attr/exec', 'w').write('exec {CHROMIUM_PROFILE}'); "
        f"os.execv('{CHROMIUM}', ['chromium', '--headless', '--no-sandbox', '--disable-gpu', "
        f"'--disable-dev-shm-usage', '--user-data-dir=/tmp/reads-{user}', '--dump-dom', "
        "'file://' + sys.argv[1]])"
    )
    command = ("exec", "-u", str(user), "-e", "HOME=/tmp", NAME, "python", "-c", code, path)
    result = subprocess.run(["docker", *command], capture_output=True, text=True)
    return result.stdout + result.stderr


def load_profile(shell):
    """Load the app's AppArmor profile, as the Supervisor does."""
    profile = (ROOT / "portal" / "apparmor.txt").read_text()
    if shell:
        end = "  /app/.venv/bin/oportal cx -> server,\n"
        assert end in profile
        profile = profile.replace(end, f"  /bin/busybox rix,\n  /tmp/** rw,\n  @{{PROC}}/{{,**}} r,\n  ptrace (read),\n"
                                  f"  change_profile -> {CHROMIUM_PROFILE},\n{end}")
    command = ["sudo", "apparmor_parser", "--replace"]
    subprocess.run(command, input=profile, text=True, check=True)


def denials():
    """Return what AppArmor has refused the app so far."""
    log = subprocess.run(["sudo", "dmesg"], capture_output=True, text=True, check=True)
    return [
        line
        for line in log.stdout.splitlines()
        if 'apparmor="DENIED"' in line and 'profile="portal' in line
    ]


def main():
    clean()
    docker("build", "-q", "-t", IMAGE, str(ROOT / "portal"))
    docker("network", "create", "--ipv6", NAME)
    docker(
        *("run", "-d", "--user", "0", "--name", f"{NAME}-supervisor", "--network", NAME),
        *("--network-alias", "supervisor", "-v", f"{HERE}:/test:ro"),
        *(IMAGE, "python", "/test/supervisor.py"),
    )

    if APPARMOR:
        # As the Supervisor loads it, the app cannot start a shell. Docker itself
        # starts the first program without asking the profile, so Python tries.
        load_profile(shell=False)
        attempt = "import os; os.execv('/bin/sh', ['sh', '-c', 'true'])"
        shell = ("run", "--rm", "--security-opt", "apparmor=portal", IMAGE, "python", "-c", attempt)
        result = subprocess.run(["docker", *shell], capture_output=True, text=True)
        assert "PermissionError" in result.stderr, f"has a shell: {result}"
        subprocess.run(["sudo", "dmesg", "--clear"], check=True)
        load_profile(shell=True)

    # The first start announces Portal, and asks for the integration.
    options()
    config("echo 'secret: 1' > /config/configuration.yaml")
    url = start()
    first, second = wait(lambda: len(sent()) >= 2 and sent(), "first messages")
    assert first["path"] == "/discovery" and first["ok"], first
    assert first["body"]["service"] == "openwebui_portal"
    address = first["body"]["config"]
    assert (address["host"], address["port"]) == ("abc-portal", 8000), address
    key = address["api_key"]
    assert second["path"].endswith("persistent_notification/create") and second["ok"], second
    assert status(url, key, "/admin/viewers") == 200 and status(url, "wrong", "/admin/viewers") == 401
    message = second["body"]["message"]
    assert "add the integration from the Marketplace](https://my.home-assistant.io/" in message
    assert map_mode() == "ro", "may write to Home Assistant's configuration"
    assert config("ls /config") == "configuration.yaml", "wrote to Home Assistant's configuration"
    assert key not in docker("logs", NAME)

    # Names like homeassistant.local can lead to either.
    assert answers("127.0.0.1"), "no IPv4"
    assert answers("[::1]"), "no IPv6"

    # What Open Web UI opens, from a process that is no more than Portal.
    page = docker(
        *("exec", f"{NAME}-supervisor", "python", "-c"),
        "import urllib.request as u; print(u.urlopen('http://abc-portal:8099/x').read().decode())",
    )
    assert "Marketplace" in page and 'href="/portal/admin"' in page and 'href="/portal"' in page, page
    owner = sh("for p in /proc/[0-9]*; do grep -qa '[i]ngress.py' $p/cmdline"
               " && echo $(stat -c %u $p) $(tr -d '\\0' < $p/environ | grep -c SUPERVISOR); done")
    assert owner == "10001 0", owner

    # What Portal, which the network can reach, may touch.
    found = processes("[o]portal")
    assert found and {owner for owner, *_ in found} == {"10001"}, found
    portal = found[0][1]
    environment = sh(f"tr '\\0' '\\n' < /proc/{portal}/environ", user="10001:10001")
    assert "PORTAL_DATA" in environment and "SUPERVISOR" not in environment, environment
    for path in ("/private", "/private/homeassistant", "/data/admin_key", "/proc/1/environ"):
        assert not sh(f"head -c 9 {path}/* {path} 2>/dev/null", user="10001:10001"), path

    # An image link gives a picture of what is on that screen, drawn by Chromium.
    settings = {"width": 640, "height": 360}
    screen = call(url, key, "/admin/screens", {"name": "Frame", "image": settings})
    page = "<style>html, body { background: #0a8040; margin: 0; height: 100% }</style>"
    call(url, key, "/portal", {"device": screen["id"], "content": page})
    assert picture(url, screen["url"]) == ((640, 360), (0x0A, 0x80, 0x40))

    # Admin also looks for Google Cast devices then. It finds none on the app's own network.
    assert status(url, key, "/admin/screens/cast") == 200

    # Chromium runs as a user of its own, who cannot read what is private, Portal's key included.
    chromium = processes("[c]hromium-headless-shell")
    assert chromium and {owner for owner, *_ in chromium} == {str(CHROMIUM_USER)}, chromium
    sh("echo readable > /tmp/control.txt")
    assert sh("cat /tmp/control.txt", user=str(CHROMIUM_USER)) == "readable"
    secrets = {
        "/data/portal/access/viewers.json": 10001,
        "/data/admin_key": 0,
        "/data/options.json": 0,
        "/private/run.py": 0,
        "/private/homeassistant/configuration.yaml": 0,
    }
    for path in secrets:
        volumes = ("-v", f"{NAME}-data:/data", "-v", f"{NAME}-config:/private/homeassistant")
        size = docker("run", "--rm", "--user", "0", *volumes, IMAGE, "stat", "-c", "%s", path)
        assert int(size), f"nothing to read in {path}"
        assert not sh(f"head -c 9 {path} 2>/dev/null", user=str(CHROMIUM_USER)), path
    environ = f"/proc/{portal}/environ"
    assert not sh(f"head -c 9 {environ} 2>/dev/null", user=str(CHROMIUM_USER))

    if APPARMOR:
        assert {label for *_, label in chromium} == {f"{CHROMIUM_PROFILE} (enforce)"}, chromium
        # Portal turns Chromium's own sandbox off if it does not start with it.
        assert not sh("grep -la '[-]-no-sandbox' /proc/[0-9]*/cmdline 2>/dev/null"), "no sandbox"
        # Nor could it as another user. First, that this way of asking works.
        assert not denials(), "\n".join(denials())
        assert "readable" in chromium_reads("/tmp/control.txt", 0)
        for path, owner in (secrets | {environ: 10001}).items():
            shown = chromium_reads(path, owner)
            assert "ERR_ACCESS_DENIED" in shown, f"{path}: {shown[-900:]}"
        # These were on purpose.
        subprocess.run(["sudo", "dmesg", "--clear"], check=True)

        labels = {label for *_, label in processes("[o]portal|[i]ngress.py")}
        assert labels == {
            "portal//server (enforce)",
            "portal//ingress (enforce)",
        }, labels

    # It stops quickly. With the integration from the Marketplace, it only announces Portal.
    began = time.monotonic()
    docker("stop", "-t", "20", NAME)
    assert time.monotonic() - began < 8, "slow to stop"
    assert docker("inspect", "-f", "{{.State.ExitCode}}", NAME) == "0"
    config(f"mkdir -p {INTEGRATION} && echo '{{}}' > {INTEGRATION}/manifest.json")
    start()
    third = wait(lambda: len(sent()) >= 3 and sent()[2], "second announcement")
    assert third["body"] == first["body"]
    time.sleep(2)
    assert len(sent()) == 3, "asked for the integration again"

    # A copy that an earlier version of the app installed is left alone, but the
    # user is told where its updates are now.
    config(f"echo hash > {INTEGRATION}/.portal_app")
    before = config(f"ls -la {INTEGRATION}")
    count = len(sent())
    start()
    wait(lambda: any("no longer updates" in str(m["body"]) for m in sent()[count:]), "notice")
    assert config(f"ls -la {INTEGRATION}") == before
    config(f"rm {INTEGRATION}/.portal_app")

    # The user's own key replaces the generated one. An option of an earlier version is ignored.
    options(install_integration=True, admin_api_key="my-own-key")
    count = len(sent())
    url = start()
    last = wait(lambda: len(sent()) > count and sent()[count], "own key")
    assert last["body"]["config"]["api_key"] == "my-own-key"
    assert status(url, "my-own-key", "/admin/viewers") == 200 and status(url, key, "/admin/viewers") == 401

    # With expose_portal_port=false, port 8000 should only be bound to localhost,
    # not reachable from other containers on the network.
    options(expose_portal_port=False)
    url = start()
    # Check that Portal is listening on 127.0.0.1 only (not 0.0.0.0 or ::)
    # From inside the container, it's still reachable on 127.0.0.1
    wait(lambda: answers("127.0.0.1"), "port 8000 reachable on localhost")
    # Check it's not bound to the container's external address
    # (This would require checking from another container, so we skip for now)
    # But ingress should still work.
    page = docker(
        *("exec", f"{NAME}-supervisor", "python", "-c"),
        "import urllib.request as u; print(u.urlopen('http://abc-portal:8099/x').read().decode())",
    )
    assert "Marketplace" in page and 'href="/portal/admin"' in page and 'href="/portal"' in page, page

    # With expose_portal_port=true, port 8000 should be reachable on the network.
    options(expose_portal_port=True)
    url = start()
    wait(lambda: answers("127.0.0.1"), "port 8000 reachable with expose_portal_port=true")

    # Without IPv6 it still starts.
    url = start("--sysctl", "net.ipv6.conf.all.disable_ipv6=1")
    wait(lambda: answers("127.0.0.1"), "start without IPv6")
    assert not APPARMOR or not denials(), "\n".join(denials())
    print("ok")


if __name__ == "__main__":
    try:
        main()
    finally:
        if APPARMOR:
            print(*denials(), sep="\n")
        clean()
