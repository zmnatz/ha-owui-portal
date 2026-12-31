"""Publishing develop as an integration pre-release for the Marketplace."""

import json
import os
import re
import stat

import pytest

from .test_changelog import LOG, Repo

GH_STUB = '''#!/usr/bin/env python3
"""A gh stub that keeps release entries in a file and records every call."""

import json
import os
import sys
from pathlib import Path

state = Path(os.environ["GH_STATE"])
calls = Path(os.environ["GH_CALLS"])
args = sys.argv[1:]
if calls.exists():
    log = json.loads(calls.read_text())
else:
    log = []
log.append(args)
calls.write_text(json.dumps(log))
releases = json.loads(state.read_text()) if state.exists() else []

if args[:3] == ["release", "list", "--repo"]:
    print(json.dumps(releases))
elif args[0] == "release" and args[1] == "create":
    tag = args[2]
    notes = Path(args[args.index("--notes-file") + 1]).read_text()
    releases.insert(0, {"tagName": tag, "isPrerelease": "--prerelease" in args, "notes": notes})
elif args[0] == "release" and args[1] == "delete":
    releases = [item for item in releases if item["tagName"] != args[2]]
else:
    sys.exit(f"unexpected gh call: {args}")

state.write_text(json.dumps(releases))
'''


class GitHub:
    """The release entries on GitHub, and the calls that changed them."""

    def __init__(self, path, monkeypatch, entries=()):
        path.mkdir(parents=True, exist_ok=True)
        self.state = path / "releases.json"
        self.calls_file = path / "gh-calls.json"
        self.state.write_text(json.dumps(list(entries)))
        self.bin = path / "bin"
        self.bin.mkdir()
        stub = self.bin / "gh"
        stub.write_text(GH_STUB)
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        monkeypatch.setenv("PATH", f"{self.bin}:{os.environ['PATH']}")
        monkeypatch.setenv("GH_TOKEN", "test-token")
        monkeypatch.setenv("REPO", "zmnatz/ha-owui-portal")

    @property
    def releases(self):
        return json.loads(self.state.read_text())

    @property
    def calls(self):
        return json.loads(self.calls_file.read_text())

    def env(self, build):
        return {
            "BUILD": str(build),
            "GH_TOKEN": "test-token",
            "GH_STATE": str(self.state),
            "GH_CALLS": str(self.calls_file),
            "REPO": "zmnatz/ha-owui-portal",
            "PATH": f"{self.bin}:{os.environ['PATH']}",
        }


def set_version(work, version):
    """Give the integration a version, whatever version this repo is at."""
    manifest = work.path / "custom_components/openwebui_portal/manifest.json"
    text, count = re.subn(r'"version": "[^"]*"', f'"version": "{version}"', manifest.read_text())
    assert count == 1
    manifest.write_text(text)
    work.commit()
    return manifest


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A copy of this repo at 0.3.0, with a bare origin that already has that release."""
    work = Repo(tmp_path / "repo")
    set_version(work, "0.3.0")
    work.git("tag", "v0.3.0")
    origin = str(tmp_path / "origin")
    work.git("init", "-q", "--bare", origin)
    work.git("remote", "add", "origin", origin)
    work.git("push", "-q", "origin", "develop:main", "v0.3.0")
    github = GitHub(tmp_path / "gh", monkeypatch, [{"tagName": "v0.3.0", "isPrerelease": False}])
    return work, github


def tag_manifest(repo, tag):
    repo.git("fetch", "-q", "origin", f"refs/tags/{tag}:refs/tags/{tag}")
    return json.loads(repo.git("show", f"{tag}:custom_components/openwebui_portal/manifest.json"))


@pytest.mark.parametrize(
    "current,expected",
    [("0.3.0", "v0.3.1b27"), ("0.3.1", "v0.3.2b27"), ("1.0.0", "v1.0.1b27")],
)
def test_a_push_publishes_a_prerelease_of_the_next_version(
    repo, tmp_path, monkeypatch, current, expected
):
    work, _ = repo
    manifest = set_version(work, current)
    work.git("push", "-q", "origin", "develop:main")
    github = GitHub(tmp_path / "gh-test", monkeypatch, [{"tagName": f"v{current}", "isPrerelease": False}])

    done = work.run(".github/scripts/prerelease.sh", env=github.env(27))
    assert done.returncode == 0, done.stderr

    releases = github.releases
    assert [item["tagName"] for item in releases] == [expected, f"v{current}"]
    assert releases[0]["isPrerelease"] is True
    assert releases[1]["isPrerelease"] is False
    assert "test-develop-in-home-assistant" in releases[0]["notes"]
    create = next(args for args in github.calls if args[:2] == ["release", "create"])
    assert create[2] == expected and "--prerelease" in create and "--verify-tag" in create
    assert "--latest" not in create

    # The tag carries the pre-release version, without changing develop.
    assert tag_manifest(work, expected)["version"] == expected.removeprefix("v")
    assert json.loads(manifest.read_text())["version"] == current
    assert work.git("rev-parse", f"{expected}^") == work.git("rev-parse", "HEAD")
    assert work.git("show", f"{expected}:CHANGELOG.md") == LOG


def test_only_the_newest_prerelease_stays_listed(repo, tmp_path, monkeypatch):
    work, _ = repo
    for build in (25, 26):
        work.git("tag", f"v0.3.1b{build}")
    work.git("push", "-q", "origin", "v0.3.1b25", "v0.3.1b26")
    github = GitHub(
        tmp_path / "gh-test",
        monkeypatch,
        [
            {"tagName": "v0.3.1b26", "isPrerelease": True},
            {"tagName": "v0.3.1b25", "isPrerelease": True},
            {"tagName": "v0.3.0", "isPrerelease": False},
        ],
    )

    done = work.run(".github/scripts/prerelease.sh", env=github.env(27))
    assert done.returncode == 0, done.stderr

    assert [item["tagName"] for item in github.releases] == ["v0.3.1b27", "v0.3.0"]
    deleted = [args[2] for args in github.calls if args[:2] == ["release", "delete"]]
    assert set(deleted) == {"v0.3.1b25", "v0.3.1b26"}
    assert all("--cleanup-tag" not in args for args in github.calls)
    # The tags of older pre-releases stay, as protected tags cannot be deleted.
    assert work.git("ls-remote", "--tags", "origin", "v0.3.1b*").splitlines()
    assert len(work.git("ls-remote", "--tags", "origin", "v0.3.1b*").splitlines()) == 3


def test_a_retry_reuses_an_existing_release(repo, tmp_path, monkeypatch):
    work, _ = repo
    work.git("tag", "v0.3.1b27")
    work.git("push", "-q", "origin", "v0.3.1b27")
    github = GitHub(
        tmp_path / "gh-test",
        monkeypatch,
        [
            {"tagName": "v0.3.1b27", "isPrerelease": True},
            {"tagName": "v0.3.1b26", "isPrerelease": True},
            {"tagName": "v0.3.0", "isPrerelease": False},
        ],
    )

    done = work.run(".github/scripts/prerelease.sh", env=github.env(27))
    assert done.returncode == 0, done.stderr
    assert [item["tagName"] for item in github.releases] == ["v0.3.1b27", "v0.3.0"]
    assert not [args for args in github.calls if args[:2] == ["release", "create"]]
    assert [args[2] for args in github.calls if args[:2] == ["release", "delete"]] == ["v0.3.1b26"]
