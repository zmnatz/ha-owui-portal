# Develop, test and release

## Test

`./test.sh` runs the tests against a real Portal server, which it starts with `uvx`. It is the version in `requirements-portal.txt`, the only one that is supported. Set `PORTAL_COMMAND` to try another. The test harness trails Home Assistant by a release or two, so it can be older than the 2026.12 that the integration needs.

`./test.sh --browser` runs the browser tests of Admin, of the ways to it from Home Assistant, of cards, of image screens and of casting, in `tests/browser_*.py`. The first time, it downloads Chromium and Home Assistant's own frontend. CI runs both.

`tests/screenshots.py` takes the screenshots of the use cases again. The top of the file says how.

## Test develop in Home Assistant

Every push to `develop` builds the app on the generated [`app-develop`](https://github.com/zmnatz/ha-owui-portal/tree/app-develop) branch, and publishes a pre-release of the integration, such as `v0.3.1b27`. Home Assistant sees the develop app as a separate app, with its own key, screens and saved pages. Only run one of the two. The integration is not part of the app: the Marketplace installs it, from the pre-release when you opt in.

Pre-releases are marked as such on GitHub, so users who have not opted in keep seeing the latest release.

If the develop app is already connected, and only the integration is not from a pre-release, do steps 6 and 7.

1. Back up Home Assistant.
2. If you have the released app, stop it and turn off **Start on boot**.
3. Delete the **Open WebUI Portal** entry in **Settings** > **Devices & services**. The integration itself can stay.
4. Add the app repository:

   [![Add the develop app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app-develop)

   By hand, add `https://github.com/zmnatz/ha-owui-portal#app-develop`, including `#app-develop`, in the app store.
5. Install **Open WebUI Portal (develop)** and start it.
6. [Open the repository in the Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=zmnatz&repository=ha-owui-portal&category=integration) and select **Include pre-releases** in its menu (three dots). On a device page, the same setting is the **Pre-release** switch entity in **Settings** > **Devices & services** > **Marketplace**: enable the entity, then turn it on.
7. Install the integration, or update it to the latest pre-release, then restart Home Assistant. If it isn't connected yet, add **Open WebUI Portal** under **Discovered**.

New pushes to `develop` publish a newer pre-release, with the same `b<number>` as the develop app's build. It shows up under **Settings** > **Updates** with its release notes; restart Home Assistant after each update. The Marketplace checks the catalog every 6 hours (and GitHub every 48 hours for a repository added from a link), so a new pre-release can take a while to appear. Select **Check for updates**, or pick its version in **Install another version**, to get it at once.

To go back to the release, turn off **Include pre-releases** (or the **Pre-release** switch), open the integration in the Marketplace and select **Install another version** > latest release, then restart Home Assistant. Stop the develop app, turn off its **Start on boot**, delete its entry, and start the released app.

## Contribute and release

The repository follows gitflow. Branch from `develop`, and open pull requests into it, for the integration and the app alike. `main` is the latest release. See [branching and labels](agents/branching.md). A change that users notice gets a line in the [changelog](../CHANGELOG.md), which also becomes the release notes.

Dependabot watches the Portal version in `requirements-portal.txt`. A new one becomes an issue labelled `ready-for-agent`. The [`upgrade-portal`](../.claude/skills/upgrade-portal/SKILL.md) skill has the steps, and the [upgrade log](agents/portal-upgrades.md) has what each version changed here.

To release, run **Actions** > **release** > **Run workflow**. It opens a pull request from `release/<version>` into `main`. Merging it, with a merge commit, tags the version, publishes the GitHub release and merges `main` back into `develop`. This needs the `RELEASE_TOKEN` [secret](https://github.com/zmnatz/github-workflows#the-token).

The app is in [`portal/`](../portal) and has the same version. Releasing updates the [`app`](https://github.com/zmnatz/ha-owui-portal/tree/app) branch, which Home Assistant installs it from. To test the app, run `python3 tests/app/test.py`, which needs Docker.
