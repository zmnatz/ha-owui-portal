---
name: upgrade-portal
description: Move this repository to a newer Portal (oportal) version. Use when asked to upgrade or update Portal, or for an issue labelled `portal-update`.
---

# Upgrade Portal

Moves the integration, the app and their tests from the pinned Portal to a newer one, and records what each version did in the [upgrade log](../../../docs/agents/portal-upgrades.md).

**Lean on Portal.** This project connects Home Assistant to Portal, and Portal does the rest. The best answer to something new in Portal is that it works through us unchanged. The next best is a thin call to it. Code of our own is for what only Home Assistant knows: its states, areas, logins and address.

A green test suite proves little here. On 0.8.0 every existing test passed, while one button added in Portal kept the integration from loading. Find what broke in Portal's **diff**, then write the test that shows it.

Only the new Portal and the Home Assistant version in `hacs.json` have to work.

## 1. Set the range

The current version is in `requirements-portal.txt`. The new one is the latest on PyPI, unless you were given one. Clone `open-webui/portal` outside this repository, with its tags. Run `./test.sh -q` on the current version for a baseline.

Done when both tags are in the clone, and the baseline passes or its failures are noted.

## 2. Read every version in between

Take the versions one at a time, oldest first. For each, read its section of Portal's `CHANGELOG.md`, then `git diff` from the version before it. Release notes leave things out: labels, response fields and which address a page shows.

Compare the diff with each **contract**, which is everything here that relies on Portal without Portal knowing:

| Contract | Here | In Portal |
| --- | --- | --- |
| Requests and answers of the REST API | `api.py`, `calendars.py` | `oportal/main.py`, `access.py`, `viewer.py`, `routers/` |
| Names that Portal only still takes for older clients. Move to the new ones now, while both work | `api.py`, `tests/conftest.py` | `oportal/compat.py` |
| Limits that we copy | `const.py`, `area_tags.py`, `calendars.py` | `Field(` and `MAX_` in `oportal/` |
| Every path that Admin asks for: the proxy has a list, and answers 404 to the rest | `_ROUTES` in `admin.py` | all `fetch`, `EventSource` and `api(` calls, and plain links (`href="/`), in `src/routes/admin/` |
| Every path that the viewer asks for | `_ROUTES` in `screen.py`, `frame.py` | the same in `src/routes/+page.svelte`, `src/lib/` |
| Labels, ids, links and page text that our scripts and styles look for | `_FILL_IN` and `_MOVE_LINKS` in `admin.py`, `_MOVE_ADMIN_LINK` in `screen.py`, `_HIDE_SETTINGS` in `frame.py`, `_SHIM` in `screen.py` | `src/` |
| Addresses that Portal builds from its own host, which screens may not reach | `_with_address` and `_with_link` in `admin.py`, `picture_link` in `screen.py` | `base_url` in `oportal/` |
| How Portal calls `pychromecast` and `zeroconf`, which `tests/fake_cast` stands in for, and when it stops casting | `tests/fake_cast/`, `async_cast` in `coordinator.py`, `cast.play` in `portal/portal_server.py` | `oportal/cast.py`, `oportal/images.py` |
| `window.portal` in pages | `pages/` | `src/lib/portal.html` |
| MCP tools and headers | `mcp.py` | `oportal/mcp_server.py` |
| The image: user, paths, programs it starts, settings | `portal/Dockerfile`, `portal/run.py`, `portal/apparmor.txt` | `Dockerfile`, `docker/chromium.c`, `oportal/env.py`, `oportal/renderer.py` |

Sort each change into the log, under its version:

- **Broke**: a contract no longer holds. Say what users would have seen.
- **Tests**: what no test here would have caught.
- **Retire**: something of ours that Portal now does itself.
- **Features**: what needs work here before people can use it. Only a link to its issue: the issue has the status, and the log would go stale.
- **Nothing to do**: with the reason. Most new features belong here, because they work at Portal's own address, in Admin or over MCP. Check that they do.

Done when every line of Portal's changelog in the range, and every contract, has an entry or a reason.

## 3. Fix what broke, and retire what is double

On a branch from `develop`, set the new version in `requirements-portal.txt`. For each **Broke** entry, write a failing test, then the fix. Test what a page does or looks for in the browser tests (`tests/browser_*.py`), and the rest over HTTP. Read why the test fails: it has to be the fault it is named after, and not an earlier error that hides it.

For each **Retire** entry, replace our code with Portal's, or file an issue if that changes what users see.

Take out what was there for the version before. If the integration now relies on something new, have it raise `_TOO_OLD` in `api.py`, with the new version in that text.

Done when each **Broke** entry names a test that failed for its reason before the fix, and each **Retire** entry is gone or has an issue.

## 4. Update the app

Images are tagged by commit. The app uses the one with Chromium, for image links. Get the digest of the multi-platform index, not of one platform:

```bash
sha="$(git -C <clone> rev-parse 'v<version>^{commit}')"
docker buildx imagetools inspect "ghcr.io/open-webui/portal:$sha-chromium" --format '{{.Manifest.Digest}}'
```

Put it in `portal/Dockerfile`, with the version in the comment.

If the upgrade needs more of the app than a new image:

- **Use what the Supervisor has** before adding an option or a page, such as its **Network** setting for ports.
- **The Supervisor is stricter than the linter in CI.** An option it does not understand makes it refuse the whole app. `test_the_supervisor_takes_the_options` covers the options. Check any other new key against `supervisor/apps/validate.py` in `home-assistant/supervisor`.
- **Home Assistant is another container.** Test what it needs of the app from a second one, as `tests/app/test.py` does. From inside the app, a closed port still answers.

Done when the digest is that of the new version, and each new key in `portal/config.yaml` was checked.

## 5. File the features

An upgrade only keeps things working. File an issue for a **Features** entry only if both hold:

- It cannot work without us: it needs what only Home Assistant knows, or our proxy stands in its way.
- It works with the app, or the issue says first that it would not.

Otherwise move it to **Nothing to do**. If Portal is only hard to reach for it, the work is to stop being in the way, for every feature at once.

Search the open and closed issues first: a closed one can hold the decision. File one issue for each thing that a person can do in the end, even when it takes both the app and the integration. Label it `enhancement`, `needs-triage`, and `app`, `integration` or both ([which is which](../../../docs/agents/branching.md)). Give it:

- the problem, and the thinnest way to solve it with what Portal has;
- what the maintainer has to decide;
- acceptance criteria that end where the user does. "Sending to `kitchen` with Portal's own tool reaches the screen", instead of "the screen has a tag for its area";
- the page in `docs/` that will explain it, and a line in the changelog, as criteria too.

Done when each **Features** entry has an issue number.

## 6. Update the text

- `README.md`: "It needs Portal", and any limit that changed.
- Where the docs and `translations/en.json` name something in Portal's Admin, use its new name.
- `CHANGELOG.md`, under `## Unreleased`: the new version, what users notice, and in which order to update the app and the integration. Work out what each does with the old version of the other.
- This skill, if you met a contract that the table lacks.

Then `git grep` the old version number, the names that Portal changed, and "yet". Outside the changelog and the log, each hit is right or gets fixed.

Done when that search has nothing left to fix.

## 7. Check it all

These don't depend on each other, so run them side by side.

```bash
./test.sh -q -n 3
./test.sh --browser -q
python3 tests/app/test.py
```

The first run after a change to `requirements-test.txt` updates the environment they share, so let one finish first. The app test needs Docker, and only checks AppArmor in CI. A newer Chromium may need something that `portal/apparmor.txt` refuses: the test then prints what was denied.

`develop` requires checks by name, such as `test (current)`. A job in `test.yml` that gets another name blocks every pull request.

Done when all three pass, and CI on the pull request.

## 8. Hand over what no test shows

The tests have no Supervisor, no real tablet, and an older Home Assistant than users have. So put a list in the pull request for the maintainer to try on [the develop builds](../../../docs/development.md#test-develop-in-home-assistant), once it is merged:

- [ ] The app updates from the released version, starts, and Home Assistant connects.
- [ ] A screen that was there before still shows its dashboard, and a new one can be added.
- [ ] Admin opens from **Open Web UI** without typing a key.
- [ ] One line for each **Broke** entry and each change to `portal/`: what to do, and what to see.

Done when the list is in the pull request, along with anything from step 7 that you could not run.
