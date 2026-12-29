Portal @VERSION@ is out. Dependabot's pull request, #@PR@, moves the tested version to it, and its checks show whether the tests still pass.

[Release notes](https://github.com/open-webui/portal/releases) · [Changes](https://github.com/open-webui/portal/compare/v@CURRENT@...v@VERSION@)

## What to build

Move the integration and the app from Portal @CURRENT@ to @VERSION@.

1. Read the release notes and the changes since @CURRENT@. Look for anything that touches what the integration relies on: the screen routes it passes through (`screen.py`), pairing, screen state and stores (`api.py`, `pages.py`, `calendars.py`) and MCP (`mcp.py`).
2. On a branch from `develop`, set `oportal==@VERSION@` in `requirements-portal.txt`, fix what broke, and update "Tested with Portal" in `README.md`. Run `./test.sh`. Open a pull request into `develop`. Dependabot then closes its own.
3. After the maintainer has released it on `main`, update the app on a branch from `app`:
   - `portal/Dockerfile`: the version in the comment, and the image digest. Images are tagged by commit, not version: take the SHA of `v@VERSION@` in `open-webui/portal`, then the digest of `ghcr.io/open-webui/portal:<sha>`.
   - `./sync.sh`, which also copies the shared version.
   - `portal/CHANGELOG.md`.
   - `python3 test/test.py` (needs Docker). Open a pull request into `app`.

## Done when

- [ ] `./test.sh` passes on Portal @VERSION@ and on the older version in `.github/workflows/test.yml`.
- [ ] Each change in the release notes that affects users or the integration is handled, or the pull request says why it needs nothing.
- [ ] The pull request into `develop` is open, with anything not tested named.
- [ ] After the release, the pull request into `app` is open.

Leave releasing to the maintainer: don't merge into `main` or `app`.
