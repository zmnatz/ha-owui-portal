# Branching and labels

The integration and the app share `develop`. Branch from it and open pull requests into it, for either or both.

| What you change | Where | Label |
| --- | --- | --- |
| The integration | `custom_components/`, `tests/` | `integration` |
| The app | `portal/`, `tests/app/` | `app` |

A fix to the release is a hotfix from `main`, started by the release workflow.

## Generated branches

Never commit to these. `.github/scripts/app-build.sh` writes them, from `portal/` alone. The integration comes from the Marketplace, which offers the GitHub releases, and a pre-release of `develop` on every push. To test `develop`, [turn on pre-releases in the Marketplace](../development.md#test-develop-in-home-assistant).

- `app`: the released app, built when a release is tagged.
- `app-develop`: a test build, on every push to `develop`.

## Labels

Give every issue for a feature or fix `app`, `integration` or both, next to its [triage label](triage-labels.md).

## The changelog

The app and the integration share `CHANGELOG.md`. A change to `portal/` or `custom_components/` gets a line under `## Unreleased`, above the latest version. Add that heading if it is not there.

- Write for users: what they notice, and what they have to do.
- Start the line with `App:` or `Integration:` if it only matters to one of them.
- If users won't notice the change, give the pull request the label `skip-changelog` instead. Without a line or the label, the `changelog` check fails.

The release gives the heading its version. That section becomes the notes of the GitHub release, and the app build copies the file to `portal/CHANGELOG.md` on `app`. On `app-develop`, that file lists the commits since the last release instead.

A hotfix, or a release without that heading, starts with an empty section for its version. Fill it in on its branch: the release check fails until you do.

While a release is open, a line that merges into `develop` ends up under the released version when `main` merges back. Move it to `## Unreleased` afterwards.
