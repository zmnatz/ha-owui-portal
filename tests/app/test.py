"""Build the app and run it as the Supervisor does. Needs Docker."""

import json
import os
import shutil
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
INTEGRATION = "/private/homeassistant/custom_components/openwebui_portal"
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


def start(*extra):
    docker("rm", "-f", NAME, check=False)
    if APPARMOR:
        extra = ("--security-opt", "apparmor=portal", *extra)
    docker(
        *("run", "-d", "--init", "--name", NAME, "--hostname", "abc-portal"),
        *("--network", NAME, "-e", "SUPERVISOR_TOKEN=supervisor-token"),
        *("-p", "127.0.0.1::8000", "-v", f"{NAME}-data:/data"),
        *("-v", f"{NAME}-config:/private/homeassistant", *extra, IMAGE),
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
    # As .github/scripts/app-build.sh does.
    copy = ROOT / "portal" / "integration"
    shutil.rmtree(copy, ignore_errors=True)
    source = ROOT / "custom_components" / "openwebui_portal"
    shutil.copytree(source, copy, ignore=shutil.ignore_patterns("__pycache__"))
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

    # The first start installs, announces Portal, and asks for a restart.
    options(install_integration=True)
    url = start()
    first, second = wait(lambda: len(sent()) >= 2 and sent(), "first messages")
    assert first["path"] == "/discovery" and first["ok"], first
    assert first["body"]["service"] == "openwebui_portal"
    config = first["body"]["config"]
    assert (config["host"], config["port"]) == ("abc-portal", 8000), config
    key = config["api_key"]
    assert second["path"].endswith("persistent_notification/create") and second["ok"], second
    assert viewers(url, key) == 200 and viewers(url, "wrong") == 401
    assert json.loads(sh(f"cat {INTEGRATION}/manifest.json"))["domain"] == "openwebui_portal"
    assert key not in docker("logs", NAME)

    # Names like homeassistant.local can lead to either.
    assert answers("127.0.0.1"), "no IPv4"
    assert answers("[::1]"), "no IPv6"

    # What Open Web UI opens, from a process that is no more than Portal.
    page = docker(
        *("exec", f"{NAME}-supervisor", "python", "-c"),
        "import urllib.request as u; print(u.urlopen('http://abc-portal:8099/x').read().decode())",
    )
    assert 'href="/portal/admin"' in page and 'href="/portal"' in page, page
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

    # It stops quickly, and a restart changes nothing.
    began = time.monotonic()
    docker("stop", "-t", "20", NAME)
    assert time.monotonic() - began < 8, "slow to stop"
    assert docker("inspect", "-f", "{{.State.ExitCode}}", NAME) == "0"
    url = start()
    third = wait(lambda: len(sent()) >= 3 and sent()[2], "second announcement")
    assert third["body"] == first["body"]
    time.sleep(2)
    assert len(sent()) == 3, "asked for a restart again"

    # An outdated copy of its own is updated. This one cannot ask for a restart.
    sh(
        f"cd {INTEGRATION} && rm -f updates.py && echo '# old' >> const.py && python -IB -c \"import sys;"
        "sys.path.insert(0,'/private'); import run; from pathlib import Path;"
        "p=Path('.'); (p/run.MARKER).write_text(run.digest(p))\""
    )
    start()
    wait(lambda: len(sent()) >= 5, "update")
    assert "# old" not in sh(f"cat {INTEGRATION}/const.py")

    # One that can is updated without a notification.
    sh(
        f"cd {INTEGRATION} && echo '# old' >> const.py && touch updates.py && python -IB -c"
        " \"import sys;sys.path.insert(0,'/private'); import run; from pathlib import Path;"
        "p=Path('.'); (p/run.MARKER).write_text(run.digest(p))\""
    )
    count = len(sent())
    start()
    wait(lambda: len(sent()) > count, "announcement after an update")
    time.sleep(2)
    assert [m["path"] for m in sent()[count:]] == ["/discovery"], sent()[count:]
    assert "# old" not in sh(f"cat {INTEGRATION}/const.py")

    # A new version of the same code is copied without asking for a restart.
    sh(
        f"cd {INTEGRATION} && sed -i 's/\"version\": .*/\"version\": \"0.1.0\"/' manifest.json"
        " && python -IB -c \"import sys;sys.path.insert(0,'/private'); import run;"
        " from pathlib import Path; p=Path('.'); (p/run.MARKER).write_text(run.digest(p))\""
    )
    count = len(sent())
    start()
    wait(lambda: len(sent()) > count, "announcement after a new version")
    time.sleep(2)
    assert [m["path"] for m in sent()[count:]] == ["/discovery"], sent()[count:]
    assert "0.1.0" not in sh(f"cat {INTEGRATION}/manifest.json")

    # Someone else's copy is not. The user's own key replaces the generated one.
    sh(f"echo '# mine' >> {INTEGRATION}/const.py")
    options(install_integration=True, admin_api_key="my-own-key")
    count = len(sent())
    url = start()
    last = wait(lambda: len(sent()) > count and sent()[count], "own key")
    assert last["body"]["config"]["api_key"] == "my-own-key"
    assert viewers(url, "my-own-key") == 200 and viewers(url, key) == 401
    assert "# mine" in sh(f"cat {INTEGRATION}/const.py")

    # An old copy from elsewhere is left alone too, but the user is told.
    sh(f"sed -i 's/\"version\": .*/\"version\": \"0.1.0\"/' {INTEGRATION}/manifest.json")
    count = len(sent())
    start()
    wait(lambda: any("too old" in str(m["body"]) for m in sent()[count:]), "notice")
    assert "0.1.0" in sh(f"cat {INTEGRATION}/manifest.json")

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
