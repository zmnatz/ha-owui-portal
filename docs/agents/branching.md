# Branching and labels

The repository holds two things on separate branches. Where the files are decides where you branch from and merge into.

| What you change | Label | Branch from | Pull request into |
| --- | --- | --- | --- |
| The integration (`custom_components/`, `tests/`) | `integration` | `develop` | `develop` |
| The app (`portal/`, `test/`) | `app` | `app-next` | `app-next` |
| Workflows, scripts and docs on `develop` | none | `develop` | `develop` |
| A fix to the released integration | `integration` | `main` | started by the release workflow (`hotfix`) |
| A fix to the released app | `app` | `app` | `app`, then merge `app` into `app-next` |

## The other branches

- `main` is the latest integration release, and `app` the latest app release. Only releases and hotfixes change them.
- `app-develop` is generated from `app-next` and `develop`. Never commit to it.

## Labels

Give every issue for a feature or fix `app`, `integration` or both, next to its [triage label](triage-labels.md).

An issue with both needs two pull requests, one into each branch. Merge first the one that works without the other.

## After a merge

- A push to `develop` rebuilds `app-develop`. After a merge into `app-next`, run **Actions** > **app-develop** > **Run workflow**.
- GitHub closes an issue from `Closes #n` only for pull requests into `develop`. After a merge into `app-next`, close the issue by hand.

## Releases

See [Contribute and release](../../README.md#contribute-and-release). Don't edit `portal/integration/` by hand: `sync.sh` copies it from the integration.
