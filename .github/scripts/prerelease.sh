#!/usr/bin/env bash
# Publish the integration from develop as a GitHub pre-release, so testers can
# opt into it in the Marketplace. Only the newest pre-release stays listed;
# the tags of older ones are kept.
# Needs BUILD (a number that rises), REPO (owner/name), GH_TOKEN, and origin.
set -euo pipefail
cd "$(dirname "$0")/../.."

[[ "${BUILD:-}" =~ ^[0-9]+$ ]] || { echo "not a number: ${BUILD:-}" >&2; exit 1; }
repo="${REPO:-zmnatz/ha-owui-portal}"
manifest=custom_components/openwebui_portal/manifest.json
IFS=. read -r major minor patch <<< "$(jq -r .version "$manifest")"
version="$major.$minor.$((patch + 1))b$BUILD"
tag="v$version"
source="$(git rev-parse HEAD)"
guide="https://github.com/zmnatz/ha-owui-portal/blob/develop/docs/development.md#test-develop-in-home-assistant"
work="$(mktemp -d)"
trap 'rm -rf "$work" "$work.index"' EXIT

# The tag carries the pre-release version in the manifest, without changing develop.
blob="$(git show "$source:$manifest" |
  sed "s/\"version\": \".*\"/\"version\": \"$version\"/" |
  git hash-object -w --stdin)"
export GIT_INDEX_FILE="$work.index"
git read-tree "$source"
git update-index --cacheinfo "100644,$blob,$manifest"
commit="$(git commit-tree "$(git write-tree)" -p "$source" \
  -m "prerelease: $version from ${source:0:7}")"
if ! git ls-remote --exit-code --tags origin "refs/tags/$tag" > /dev/null; then
  git push -q origin "$commit:refs/tags/$tag"
fi

{
  printf '**Pre-release of `develop`.** Enable **Include pre-releases** in the Marketplace to get updates like this, and restart Home Assistant after installing. [How to test develop](%s)\n\n' "$guide"
  printf 'Not released yet, at %s:\n\n' "${source:0:7}"
  git fetch -q origin "+refs/heads/main:refs/remotes/origin/main"
  git log --no-merges --format='- %s' "origin/main..$source"
} > "$work/notes"

gh release list --repo "$repo" --json tagName,isPrerelease > "$work/releases"
if ! jq -e --arg tag "$tag" '.[] | select(.tagName == $tag)' "$work/releases" > /dev/null; then
  gh release create "$tag" --repo "$repo" --verify-tag --prerelease \
    --title "$tag" --notes-file "$work/notes"
fi
# Keep only the newest pre-release in the list. Its tag, and the tags of older
# pre-releases, stay: the tag ruleset protects v* tags from deletion.
jq -r --arg tag "$tag" '.[] | select(.isPrerelease and .tagName != $tag) | .tagName' "$work/releases" |
  while read -r old; do
    gh release delete "$old" --repo "$repo" --yes
  done
