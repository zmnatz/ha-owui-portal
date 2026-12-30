"""The one changelog, as releases, the app build and pull requests use it."""

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
LOG = """# Changelog

## Unreleased

- App: a new page.

## 0.3.0

- Integration: a card.
  - With an editor.

## 0.2.3

- App: older.
"""


class Repo:
    """A copy of this repository's scripts, app and integration, with its own changelog."""

    def __init__(self, path):
        self.path = path
        for folder in (".github", "portal", "custom_components"):
            shutil.copytree(ROOT / folder, path / folder, ignore=shutil.ignore_patterns("__pycache__"))
        self.log = path / "CHANGELOG.md"
        self.log.write_text(LOG)
        self.git("init", "-q", "-b", "develop")
        self.commit()

    def run(self, *command, env=None):
        who = {
            f"GIT_{role}_{key}": value
            for role in ("AUTHOR", "COMMITTER")
            for key, value in (("NAME", "Test"), ("EMAIL", "test@example.com"))
        }
        # Without the settings of whoever runs the tests, such as signed commits.
        env = os.environ | (env or {}) | who | {"GIT_CONFIG_GLOBAL": os.devnull}
        return subprocess.run(
            command, cwd=self.path, env=env, capture_output=True, text=True, check=False
        )

    def git(self, *arguments):
        done = self.run("git", *arguments)
        assert done.returncode == 0, done.stderr
        return done.stdout

    def script(self, name, *arguments):
        return self.run(f".github/scripts/{name}.sh", *arguments)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "change")

    def edit(self, file):
        with (self.path / file).open("a") as opened:
            opened.write("\n")

    def check(self):
        """Check the last commit as a pull request."""
        self.commit()
        return self.script("changelog", "check", "HEAD^")

    def build(self, branch, monkeypatch):
        """Build an app branch, and fetch it from an origin of its own."""
        origin = str(self.path.parent / "origin")
        self.git("init", "-q", "--bare", origin)
        self.git("remote", "add", "origin", origin)
        self.git("push", "-q", "origin", "develop:main")
        monkeypatch.setenv("BUILD", "57")
        build = self.script("app-build", branch)
        assert build.returncode == 0, build.stderr
        self.git("fetch", "-q", "origin")


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "repo")


def test_notes_are_the_section_of_a_version(repo):
    notes = repo.script("changelog", "notes", "0.3.0")
    assert notes.returncode == 0
    assert notes.stdout == "- Integration: a card.\n  - With an editor.\n"


@pytest.mark.parametrize("version", ["0.4.0", "0.3", "0x3.0"])
def test_no_notes_for_an_unknown_version(repo, version):
    notes = repo.script("changelog", "notes", version)
    assert notes.returncode != 0
    assert notes.stdout == "" and version in notes.stderr


def test_no_notes_for_an_empty_section(repo):
    repo.log.write_text("# Changelog\n\n## 0.4.0\n\n## 0.3.0\n\n- A card.\n")
    assert repo.script("changelog", "notes", "0.4.0").returncode != 0


@pytest.mark.parametrize(
    "file", ["portal/run.py", "portal/DOCS.md", "custom_components/openwebui_portal/const.py"]
)
def test_a_change_needs_a_line(repo, file):
    repo.edit(file)
    without = repo.check()
    assert without.returncode != 0
    assert "## Unreleased" in without.stderr and "skip-changelog" in without.stderr

    repo.edit(file)
    repo.log.write_text(LOG.replace("- App: a new page.\n", "- App: a new page.\n- App: a fix.\n"))
    assert repo.check().returncode == 0


def test_other_changes_need_no_line(repo):
    repo.edit(".github/dependabot.yml")
    assert repo.check().returncode == 0


def test_a_line_under_a_released_version_does_not_count(repo):
    repo.edit("portal/run.py")
    repo.log.write_text(LOG.replace("- Integration: a card.\n", "- Integration: a card.\n- App: a fix.\n"))
    assert repo.check().returncode != 0


def test_the_first_line_after_a_release(repo):
    released = LOG.replace("## Unreleased", "## 0.4.0")
    repo.log.write_text(released)
    repo.commit()
    repo.edit("portal/run.py")
    repo.log.write_text(released.replace("## 0.4.0", "## Unreleased\n\n- App: a fix.\n\n## 0.4.0"))
    assert repo.check().returncode == 0


def test_a_release_that_merges_back_needs_no_line(repo):
    assert repo.script("prepare-release", "minor").returncode == 0
    assert repo.check().returncode == 0


def test_an_unknown_base_fails(repo):
    assert repo.script("changelog", "check", "nothing").returncode != 0


def test_a_release_names_its_section(repo):
    assert repo.script("prepare-release", "9.9.9").stdout == "9.9.9\n"
    assert repo.log.read_text() == LOG.replace("Unreleased", "9.9.9")
    assert repo.script("changelog", "notes", "9.9.9").stdout == "- App: a new page.\n"


def test_a_hotfix_gets_an_empty_section_to_fill_in(repo):
    released = LOG.replace("## Unreleased\n\n- App: a new page.\n\n", "")
    repo.log.write_text(released)
    assert repo.script("prepare-release", "9.9.9").returncode == 0
    assert repo.log.read_text() == released.replace("## 0.3.0", "## 9.9.9\n\n## 0.3.0")
    assert repo.script("changelog", "notes", "9.9.9").returncode != 0


def test_the_app_gets_a_copy(repo, monkeypatch):
    repo.build("app", monkeypatch)
    assert repo.git("show", "origin/app:portal/CHANGELOG.md") == LOG
    assert "CHANGELOG.md" not in repo.git("ls-tree", "--name-only", "origin/app").splitlines()


def test_the_app_comes_without_the_integration(repo, monkeypatch):
    repo.build("app-develop", monkeypatch)
    files = repo.git("ls-tree", "-r", "--name-only", "origin/app-develop").splitlines()
    assert "portal/run.py" in files and not [name for name in files if "manifest.json" in name]
    config = (repo.path / "portal" / "config.yaml").read_text()
    released = next(line for line in config.splitlines() if line.startswith("version: "))
    built = repo.git("show", "origin/app-develop:portal/config.yaml").splitlines()
    assert released.removesuffix('"') + '.57"' in built


@pytest.mark.parametrize("branch", ["app", "app-develop"])
@pytest.mark.parametrize("installed", [False, True])
def test_a_test_build_points_to_the_integration_prerelease(
    repo, tmp_path, monkeypatch, branch, installed
):
    repo.build(branch, monkeypatch)
    built = tmp_path / "built_run.py"
    built.write_text(repo.git("show", f"origin/{branch}:portal/run.py"))
    spec = importlib.util.spec_from_file_location("built_run", built)
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)

    app.CONFIG = tmp_path / "config"
    if installed:  # by an earlier version of the app
        folder = app.CONFIG / "custom_components" / app.DOMAIN
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text("{}")
        (folder / app.MARKER).touch()
    notice = app.missing_integration()
    steps = "docs/development.md#test-develop-in-home-assistant"
    assert (steps in notice) == (branch == "app-develop")
    assert ("pre-release" in notice) == (branch == "app-develop")
    assert (app.MARKETPLACE in notice) == (branch == "app")
    for page in ("README.md", "DOCS.md"):
        text = repo.git("show", f"origin/{branch}:portal/{page}")
        assert (steps in text) == (branch == "app-develop")
        assert ("pre-release" in text) == (branch == "app-develop")
        assert text.endswith((repo.path / "portal" / page).read_text())
    branch_readme = repo.git("show", f"origin/{branch}:README.md")
    assert ("pre-release" in branch_readme) == (branch == "app-develop")
