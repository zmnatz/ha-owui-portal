# Develop, test and release

## Test

`./test.sh` runs the tests against a real Portal server, which it starts with `uvx`. Set `PORTAL_COMMAND='uvx oportal@0.4.3'` to use another version. The test harness trails Home Assistant by a release or two.

`./test.sh --browser` runs the browser tests of Admin's sign-in, in `tests/browser_admin.py`. The first time, it downloads Chromium and Home Assistant's own frontend. CI runs both, on both versions of Portal.

`tests/screenshots.py` takes the screenshots of the use cases again. The top of the file says how.

## Test develop in Home Assistant

Every push to `develop` builds the app, on the generated [`app-develop`](https://github.com/zmnatz/ha-owui-portal/tree/app-develop) branch. Home Assistant sees it as a separate app, with its own key, screens and saved pages. Only run one of the two. The integration is not part of the app, so you copy that by hand.

1. Back up Home Assistant.
2. If you have the released app, stop it and turn off **Start on boot**.
3. Delete the **Open WebUI Portal** entry in **Settings** > **Devices & services**, and uninstall the integration in the Marketplace. If `/config/custom_components/openwebui_portal` is still there, delete it.
4. Add the app repository:

   [![Add the develop app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app-develop)

   By hand, add `https://github.com/zmnatz/ha-owui-portal#app-develop`, including `#app-develop`, in the app store.
5. Install **Open WebUI Portal (develop)** and start it.
6. Copy [`custom_components/openwebui_portal`](https://github.com/zmnatz/ha-owui-portal/tree/develop/custom_components/openwebui_portal) from `develop` to `/config/custom_components/`, and restart Home Assistant. Then add **Open WebUI Portal** under **Discovered**.

New builds of the app show up as updates, such as `0.2.3.57`. To get one at once, select **Check for updates** in the app store. Copy the integration again when that changed. To go back, stop the develop app and turn off its **Start on boot**, delete the entry and the folder, start the released app, and install the integration from the Marketplace.

## Contribute and release

The repository follows gitflow. Branch from `develop`, and open pull requests into it, for the integration and the app alike. `main` is the latest release. See [branching and labels](agents/branching.md). A change that users notice gets a line in the [changelog](../CHANGELOG.md), which also becomes the release notes.

Dependabot watches the Portal version in `requirements-portal.txt`. A new one becomes an issue labelled `ready-for-agent`.

To release, run **Actions** > **release** > **Run workflow**. It opens a pull request from `release/<version>` into `main`. Merging it, with a merge commit, tags the version, publishes the GitHub release and merges `main` back into `develop`. This needs the `RELEASE_TOKEN` [secret](https://github.com/zmnatz/github-workflows#the-token).

The app is in [`portal/`](../portal) and has the same version. Releasing updates the [`app`](https://github.com/zmnatz/ha-owui-portal/tree/app) branch, which Home Assistant installs it from. To test the app, run `python3 tests/app/test.py`, which needs Docker.
