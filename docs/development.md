# Develop, test and release

## Test

`./test.sh` runs the tests against a real Portal server, which it starts with `uvx`. Set `PORTAL_COMMAND='uvx oportal@0.4.3'` to use another version. The test harness trails Home Assistant by a release or two.

`./test.sh --browser` runs the browser tests of Admin's sign-in, in `tests/browser_admin.py`. The first time, it downloads Chromium and Home Assistant's own frontend. CI runs both, on both versions of Portal.

`tests/screenshots.py` takes the screenshots of the use cases again. The top of the file says how.

## Test develop in Home Assistant

Every push to `develop` builds the app, on the generated [`app-develop`](https://github.com/zmnatz/ha-owui-portal/tree/app-develop) branch. Home Assistant sees it as a separate app, with its own key, screens and saved pages. Only run one of the two. The integration is not part of the app: the Marketplace installs it, from `develop` with an action, because its page only offers releases and pre-releases.

If the develop app is already connected, and only the integration is not from `develop`, do steps 6 to 8.

1. Back up Home Assistant.
2. If you have the released app, stop it and turn off **Start on boot**.
3. Delete the **Open WebUI Portal** entry in **Settings** > **Devices & services**. The integration itself can stay.
4. Add the app repository:

   [![Add the develop app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app-develop)

   By hand, add `https://github.com/zmnatz/ha-owui-portal#app-develop`, including `#app-develop`, in the app store.
5. Install **Open WebUI Portal (develop)** and start it.
6. If the Marketplace doesn't have the integration installed, [install the release](https://my.home-assistant.io/redirect/marketplace_repository/?owner=zmnatz&repository=ha-owui-portal&category=integration) first. Don't connect it or restart yet.
7. Replace it with `develop`: in the developer tools, open **Actions**, switch to YAML mode and run this. Use the entity ID of the integration's update entity, on its device page in **Settings** > **Devices & services** > **Marketplace**.

   ```yaml
   action: update.install
   target:
     entity_id: update.open_webui_portal
   data:
     version: develop
   ```

8. Restart Home Assistant. If it isn't connected yet, add **Open WebUI Portal** under **Discovered**.

New builds of the app show up as updates, such as `0.2.3.57`. To get one at once, select **Check for updates** in the app store. When the integration changed, run the action again and restart.

Home Assistant may offer the latest release as an update of the integration. Skip it: it replaces `develop` with the release.

To go back, stop the develop app and turn off its **Start on boot**, and delete the entry. In the Marketplace, open the integration, select the three-dot menu > **Install another version**, and pick the latest release. Restart Home Assistant, then start the released app.

## Contribute and release

The repository follows gitflow. Branch from `develop`, and open pull requests into it, for the integration and the app alike. `main` is the latest release. See [branching and labels](agents/branching.md). A change that users notice gets a line in the [changelog](../CHANGELOG.md), which also becomes the release notes.

Dependabot watches the Portal version in `requirements-portal.txt`. A new one becomes an issue labelled `ready-for-agent`.

To release, run **Actions** > **release** > **Run workflow**. It opens a pull request from `release/<version>` into `main`. Merging it, with a merge commit, tags the version, publishes the GitHub release and merges `main` back into `develop`. This needs the `RELEASE_TOKEN` [secret](https://github.com/zmnatz/github-workflows#the-token).

The app is in [`portal/`](../portal) and has the same version. Releasing updates the [`app`](https://github.com/zmnatz/ha-owui-portal/tree/app) branch, which Home Assistant installs it from. To test the app, run `python3 tests/app/test.py`, which needs Docker.
