#!/usr/bin/env bash
# Build the app-develop branch: the app from the app branch, with the integration
# from the checked-out commit. Needs BUILD, a number that rises with every build,
# and a full clone that can push.
set -euo pipefail
cd "$(dirname "$0")/../.."
branch=app-develop
[[ "$BUILD" =~ ^[0-9]+$ ]] || { echo "not a number: $BUILD" >&2; exit 1; }
source="$(git rev-parse HEAD)"
git fetch -q origin "+refs/heads/*:refs/remotes/origin/*"

tree="$(mktemp -d)"
trap 'git worktree remove --force "$tree"' EXIT
git worktree add -q --detach "$tree" origin/app
"$tree/sync.sh" "$source" > /dev/null

# 0.2.3.57 is newer than 0.2.3 and older than 0.2.4.
manifest="$tree/portal/integration/manifest.json"
version="$(jq -r .version "$manifest").$BUILD"
sed -i.bak "s/\"version\": \".*\"/\"version\": \"$version\"/" "$manifest"
sed -i.bak -e "s/^version: .*/version: \"$version\"/" \
  -e "s/^name: .*/name: Open WebUI Portal (develop)/" "$tree/portal/config.yaml"
sed -i.bak "s/^name: .*/name: Open WebUI Portal (develop)/" "$tree/repository.yaml"
rm "$manifest.bak" "$tree/portal/config.yaml.bak" "$tree/repository.yaml.bak"
{
  printf '# Changelog\n\n## %s\n\nTest build of develop at %s. Not released yet:\n\n' "$version" "${source:0:7}"
  git log --no-merges --format='- %s' "origin/main..$source"
} > "$tree/portal/CHANGELOG.md"
cat > "$tree/README.md" <<README
# Test builds of the Open WebUI Portal app

Generated from [\`develop\`](https://github.com/zmnatz/ha-owui-portal/tree/develop) and [\`app\`](https://github.com/zmnatz/ha-owui-portal/tree/app). Don't edit this branch: every push to \`develop\` replaces what is here. See [how to use it](https://github.com/zmnatz/ha-owui-portal/tree/develop#test-develop-in-home-assistant).
README
# The workflow's token may not push workflow files.
rm -rf "$tree/.github"

git -C "$tree" add -A
# On top of the last build, so that a push never rewrites the branch.
parent="$(git rev-parse -q --verify "refs/remotes/origin/$branch" || true)"
commit="$(git -C "$tree" commit-tree "$(git -C "$tree" write-tree)" ${parent:+-p "$parent"} \
  -m "build: $version from develop at ${source:0:7}")"
git push -q origin "$commit:refs/heads/$branch"
echo "Pushed $version to $branch."
