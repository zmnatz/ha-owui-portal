# Open WebUI Portal app for Home Assistant

> [!WARNING]
> **Alpha software.** Expect bugs and breaking changes, and back up Home Assistant first.

This branch holds the Home Assistant app that runs [Portal](https://github.com/open-webui/portal). The integration is on [`main`](https://github.com/zmnatz/ha-owui-portal), with the full guide. They are apart because the Marketplace does not accept a repository that contains apps.

[![Add this app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app)

By hand, the address is `https://github.com/zmnatz/ha-owui-portal#app`, including `#app`. Then see [the app's documentation](portal/DOCS.md).

## Development

- `python3 test/test.py` builds the app and runs it against a stand-in for the Supervisor. It needs Docker.
- `./sync.sh` copies the integration from `main` into the app, with its version.
- To update Portal, change the image digest in `portal/Dockerfile`.
- The app and the integration share one version. For a change to either, raise `version` in the integration's `manifest.json` on `main`, run `./sync.sh` and add to `portal/CHANGELOG.md`. Merging on `main` makes the release, and Home Assistant offers the app update once this branch has it.
