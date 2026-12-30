#!/usr/bin/env bash
# Read CHANGELOG.md.
#   changelog.sh notes 0.3.0   print what changed in a version. Fails if there is nothing.
#   changelog.sh check HEAD^   fail if HEAD changes the app or the integration since
#                              that commit, without a new line under Unreleased.
set -euo pipefail
cd "$(dirname "$0")/../.."

# The lines under a heading of the changelog on stdin, without blank lines before them.
section() { awk -v heading="## $1" '$0 == heading { on = 1; next } /^## / { on = 0 } on && (NF || found) { found = 1; print }'; }

case "${1:-}" in
  notes)
    notes="$(section "$2" < CHANGELOG.md)"
    [ -n "$notes" ] || { echo "CHANGELOG.md has nothing under \"## $2\"." >&2; exit 1; }
    printf '%s\n' "$notes"
    ;;
  check)
    base="$(git rev-parse --verify "$2^{commit}")"
    if git diff --quiet "$base" HEAD -- portal custom_components; then
      echo "The app and the integration are unchanged."
      exit 0
    fi
    now="$(git show HEAD:CHANGELOG.md)"
    before="$(git show "$base:CHANGELOG.md" 2> /dev/null || true)"
    # The lines of the first that the second doesn't have.
    added() { comm -23 <(sort -u <<< "$1") <(sort -u <<< "$2"); }
    # A release that merges back into develop brings its own section.
    if added "$(section Unreleased <<< "$now")" "$(section Unreleased <<< "$before")" | grep '^ *- ' > /dev/null ||
      added "$now" "$before" | grep -E '^## [0-9]+\.[0-9]+\.[0-9]+$' > /dev/null; then
      echo "The changelog has a new line."
      exit 0
    fi
    cat >&2 <<'HELP'
This changes the app or the integration, but adds no line to CHANGELOG.md.
Add one under "## Unreleased", and add that heading above the latest version if it is not there.
Start the line with "App:" or "Integration:" if it only matters to one of them.
If users won't notice the change, give the pull request the label skip-changelog instead.
HELP
    exit 1
    ;;
  *) echo "unknown: ${1:-}" >&2; exit 1 ;;
esac
