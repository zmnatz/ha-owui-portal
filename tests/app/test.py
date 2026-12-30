"""Build the app and run it as the Supervisor does. Needs Docker."""

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parents[2]
HERE = Path(__file__).parent
NAME = "portal-app-test"
IMAGE = f"{NAME}:latest"
INTEGRATION = "/config/custom_components/openwebui_portal"
# Set in CI, on a machine with AppArmor. The test loads the profile, plus a
# shell, which it needs to look around.
APPARMOR = os.environ.get("APPARMOR") == "1"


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
        f"echo '{json.dumps(values)}' > /data/options.json",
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


def viewers(url, key):
    request = urllib.request.Request(f"{url}/admin/viewers", headers={"X-API-Key": key})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as err:
        return err.code


def answers(address):
    """Whether Portal answers on one of the app's own addresses."""
    get = f"import urllib.request as u; print(u.urlopen('http://{address}:8000/', timeout=5).status)"
    return docker("exec", NAME, "python", "-c", get, check=False) == "200"


def sh(command, user="0"):
    return docker("exec", "-u", user, NAME, "sh", "-c", command, check=False)


def load_profile(shell):
    """Load the app's AppArmor profile, as the Supervisor does."""
    profile = (ROOT / "portal" / "apparmor.txt").read_text()
    if shell:
        end = "  /app/.venv/bin/oportal cx -> server,\n"
        assert end in profile
        profile = profile.replace(end, f"  /bin/busybox rix,\n  /tmp/** rw,\n  @{{PROC}}/{{,**}} r,\n  ptrace (read),\n{end}")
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
    url = start()
    first, second = wait(lambda: len(sent()) >= 2 and sent(), "first messages")
    assert first["path"] == "/discovery" and first["ok"], first
    assert first["body"]["service"] == "openwebui_portal"
    address = first["body"]["config"]
    assert (address["host"], address["port"]) == ("abc-portal", 8000), address
    key = address["api_key"]
    assert second["path"].endswith("persistent_notification/create") and second["ok"], second
    assert viewers(url, key) == 200 and viewers(url, "wrong") == 401
    message = second["body"]["message"]
    assert "add the integration from the Marketplace](https://my.home-assistant.io/" in message
    assert map_mode() == "ro" and not config("ls /config"), "wrote to Home Assistant's configuration"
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
    found = sh(
        "for p in /proc/[0-9]*; do grep -qa '[o]portal' $p/cmdline"
        " && echo $(stat -c %u $p) ${p#/proc/}; done"
    )
    processes = [line.split() for line in found.splitlines()]
    assert processes and {owner for owner, _ in processes} == {"10001"}, found
    portal = processes[0][1]
    environment = sh(f"tr '\\0' '\\n' < /proc/{portal}/environ", user="10001:10001")
    assert "PORTAL_DATA" in environment and "SUPERVISOR" not in environment, environment
    for path in ("/private", "/private/homeassistant", "/data/admin_key", "/proc/1/environ"):
        assert not sh(f"head -c 9 {path}/* {path} 2>/dev/null", user="10001:10001"), path

    if APPARMOR:
        labels = sh(
            "for p in /proc/[0-9]*; do grep -qaE '[o]portal|[i]ngress.py' $p/cmdline"
            " && cat $p/attr/current; done"
        )
        assert set(labels.splitlines()) == {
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
    assert viewers(url, "my-own-key") == 200 and viewers(url, key) == 401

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
