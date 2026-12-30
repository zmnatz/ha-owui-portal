# Branching and labels

The integration and the app share `develop`. Branch from it and open pull requests into it, for either or both.

| What you change | Where | Label |
| --- | --- | --- |
| The integration | `custom_components/`, `tests/` | `integration` |
| The app | `portal/`, `tests/app/` | `app` |

A fix to the release is a hotfix from `main`, started by the release workflow.

## Generated branches

Never commit to these. `.github/scripts/app-build.sh` writes them, with a copy of the integration in `portal/integration/`.

- `app`: the released app, built when a release is tagged.
- `app-develop`: a test build, on every push to `develop`.

## Labels

Give every issue for a feature or fix `app`, `integration` or both, next to its [triage label](triage-labels.md).

## The app's changelog

A change that app users notice gets a line under `## Unreleased` in `portal/CHANGELOG.md`. The release gives that heading its version.
