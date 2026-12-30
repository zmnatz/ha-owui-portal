#!/usr/bin/env bash
# Build the app-develop branch: the app from the app-next branch, with the integration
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
git worktree add -q --detach "$tree" origin/app-next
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

[![Add the develop app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app-develop)

By hand, add the repository \`https://github.com/zmnatz/ha-owui-portal#app-develop\`, including \`#app-develop\`, in the app store. Stop the released app first: see [how to test develop](https://github.com/zmnatz/ha-owui-portal/tree/develop#test-develop-in-home-assistant).

Generated from [\`develop\`](https://github.com/zmnatz/ha-owui-portal/tree/develop) and [\`app-next\`](https://github.com/zmnatz/ha-owui-portal/tree/app-next). Don't edit this branch: every push to \`develop\` replaces what is here.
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
