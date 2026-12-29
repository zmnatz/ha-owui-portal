#!/usr/bin/env bash
# Open an issue for the Portal version in requirements-portal.txt. An issue that
# is still open for an older one is updated. Needs BASE (the commit before the
# bump), PR (its number) and a GH_TOKEN that can write issues.
set -euo pipefail
cd "$(dirname "$0")/../.."
pinned() { sed -n 's/^oportal==//p'; }
version="$(pinned < requirements-portal.txt)"
git fetch -q --depth=1 origin "$BASE"
current="$(git show "$BASE:requirements-portal.txt" | pinned)"
title="Update to Portal $version"
if [ -z "$version" ] || [ "$version" = "$current" ]; then
  echo "No new Portal version."
  exit 0
fi
# Also closed ones: a version that was turned down stays turned down.
if [ -n "$(gh issue list --label portal-update --state all --limit 200 --json title --jq ".[] | select(.title == \"$title\") | .title")" ]; then
  echo "There is already an issue: $title"
  exit 0
fi
body="$(sed -e "s/@VERSION@/$version/g" -e "s/@CURRENT@/$current/g" -e "s/@PR@/$PR/g" .github/portal-update.md)"
open="$(gh issue list --label portal-update --state open --json number --jq '.[0].number // empty')"
if [ -n "$open" ]; then
  gh issue edit "$open" --title "$title" --body "$body"
  gh issue comment "$open" --body "A newer version is out. This issue is now for Portal $version."
else
  gh issue create --title "$title" --body "$body" --label portal-update --label ready-for-agent
fi
