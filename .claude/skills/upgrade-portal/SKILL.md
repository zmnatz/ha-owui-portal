---
name: upgrade-portal
description: Move this repository to a newer Portal (oportal) version. Use when asked to upgrade or update Portal, or for an issue labelled `portal-update`.
---

# Upgrade Portal

Moves the integration, the app and their tests from the pinned Portal to a newer one, and records what each version did in the [upgrade log](../../../docs/agents/portal-upgrades.md).

A green test suite proves little here. On 0.8.0 every existing test passed, while one button added in Portal kept the integration from loading. Find what broke in Portal's **diff**, then write the test that shows it.

## 1. Set the range

The current version is in `requirements-portal.txt`. The new one is the latest on PyPI, unless you were given one. Clone `open-webui/portal` outside this repository, with its tags. Run `./test.sh -q` on the current version for a baseline.

Done when both tags are in the clone, and the baseline passes or its failures are noted.

## 2. Read every version in between

Take the versions one at a time, oldest first. For each, read its section of Portal's `CHANGELOG.md`, then `git diff` from the version before it. Release notes leave things out: labels, response fields and which address a page shows.

Compare the diff with each **contract**, which is everything here that relies on Portal without Portal knowing:

| Contract | Here | In Portal |
| --- | --- | --- |
| Requests and answers of the REST API | `api.py`, `calendars.py` | `oportal/main.py`, `access.py`, `viewer.py`, `routers/` |
| Every path that Admin asks for: the proxy has a list, and answers 404 to the rest | `_ROUTES` in `admin.py` | all `fetch`, `EventSource` and `api(` calls, and plain links (`href="/`), in `src/routes/admin/` |
| Every path that the viewer asks for | `_ROUTES` in `screen.py`, `frame.py` | the same in `src/routes/+page.svelte`, `src/lib/` |
| Labels, ids and page text that our scripts and styles look for | `_FILL_IN` in `admin.py`, `_HIDE_SETTINGS` in `frame.py`, `_SHIM` in `screen.py` | `src/` |
| Addresses that Portal builds from its own host, which screens may not reach | `_with_address` in `admin.py` | `base_url` in `oportal/` |
| How Portal calls `pychromecast` and `zeroconf`, which `tests/fake_cast` stands in for, and when it stops casting | `tests/fake_cast/`, `async_cast` in `coordinator.py`, `cast.play` in `portal/portal_server.py` | `oportal/cast.py`, `oportal/images.py` |
| `window.portal` in pages | `pages/` | `src/lib/portal.html` |
| MCP tools and headers | `mcp.py` | `oportal/mcp_server.py` |
| The image: user, paths, programs it starts, settings | `portal/Dockerfile`, `portal/run.py`, `portal/apparmor.txt` | `Dockerfile`, `docker/chromium.c`, `oportal/env.py`, `oportal/renderer.py` |

Sort each change into the log, under its version:

- **Broke**: a contract no longer holds. Say what users would have seen.
- **Tests**: what no test here would have caught.
- **Features**: what this project could use.
- **Nothing to do**: with the reason.

Done when every line of Portal's changelog in the range, and every contract, has an entry or a reason.

## 3. Fix what broke

On a branch from `develop`, set the new version in `requirements-portal.txt`. For each **Broke** entry, write a failing test, then the fix. Test what a page does or looks for in the browser tests (`tests/browser_*.py`), and the rest over HTTP.

Only the new version has to work, so take out what was there for the one before. If the integration now relies on something new, raise `_TOO_OLD` in `api.py`.

Done when each **Broke** entry names a test that failed before its fix.

## 4. Update the app

Images are tagged by commit. The app uses the one with Chromium, for image links. Get the digest of the multi-platform index, not of one platform:

```bash
sha="$(git -C <clone> rev-parse 'v<version>^{commit}')"
docker buildx imagetools inspect "ghcr.io/open-webui/portal:$sha-chromium" --format '{{.Manifest.Digest}}'
```

Put it in `portal/Dockerfile`, with the version in the comment.

## 5. File the features

An upgrade only keeps things working. For each entry under **Features** that makes sense in Home Assistant, search the open and closed issues, then file one with `enhancement`, `needs-triage`, and `app`, `integration` or both ([which is which](../../../docs/agents/branching.md)). Give the problem, what to decide and acceptance criteria. Put its number in the log.

Done when each **Features** entry has an issue number, or a reason for having none.

## 6. Update the text

- `README.md`: "It needs Portal", and any limit that changed.
- Where the docs and `translations/en.json` name something in Portal's Admin, use its new name.
- `CHANGELOG.md`, under `## Unreleased`: the new version, and what users notice.
- This skill, if you met a contract that the table lacks.

## 7. Check it all

These don't depend on each other, so run them side by side.

```bash
./test.sh -q -n 3
./test.sh --browser -q
python3 tests/app/test.py
```

The first run after a change to `requirements-test.txt` updates the environment they share, so let one finish first. The app test needs Docker, and only checks AppArmor in CI. A newer Chromium may need something that `portal/apparmor.txt` refuses: the test then prints what was denied.

Done when all three pass. Name what you could not run in the pull request.
