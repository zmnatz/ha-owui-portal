Portal @VERSION@ is out. Dependabot's pull request, #@PR@, moves the tested version to it, and its checks show whether the tests still pass.

[Release notes](https://github.com/open-webui/portal/releases) · [Changes](https://github.com/open-webui/portal/compare/v@CURRENT@...v@VERSION@)

## What to build

Move the integration and the app from Portal @CURRENT@ to @VERSION@. Follow the `upgrade-portal` skill, in `.claude/skills/upgrade-portal/SKILL.md`. Dependabot closes its own pull request once yours is merged.

## Done when

- [ ] Each version after @CURRENT@ has its entries in `docs/agents/portal-upgrades.md`: what broke, the tests added, what of ours Portal now does itself, the features that need work here, and what needs nothing.
- [ ] Every check of the skill's last step passes on Portal @VERSION@.
- [ ] The pull request into `develop` is open, with a list of what to try in Home Assistant, and anything not tested named.

Leave releasing to the maintainer: don't merge into `main`.
