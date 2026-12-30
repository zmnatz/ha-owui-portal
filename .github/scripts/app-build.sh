#!/usr/bin/env bash
# Build an app branch from the checked-out commit: portal/ alone, because the
# Marketplace installs the integration.
#   app-build.sh app          the release, from its tag, with the changelog
#   app-build.sh app-develop  a test build. Needs BUILD, a number that rises.
# Needs a full clone that can push.
set -euo pipefail
cd "$(dirname "$0")/../.."
branch="$1"
[[ "$branch" == app || "$branch" == app-develop ]] || { echo "unknown: $branch" >&2; exit 1; }
if [ ! -f portal/config.yaml ]; then
  echo "This commit has no app: leaving $branch as it is."
  exit 0
fi
source="$(git rev-parse HEAD)"
git fetch -q origin "+refs/heads/*:refs/remotes/origin/*"

tree="$(mktemp -d)"
trap 'rm -rf "$tree"' EXIT
git archive "$source" portal | tar x -C "$tree"
cp .github/app/repository.yaml .github/app/README.md "$tree/"
version="$(sed -n 's/^version: "\(.*\)"$/\1/p' "$tree/portal/config.yaml")"

if [ "$branch" = app-develop ]; then
  [[ "${BUILD:-}" =~ ^[0-9]+$ ]] || { echo "not a number: ${BUILD:-}" >&2; exit 1; }
  # 0.2.3.57 is newer than 0.2.3 and older than 0.2.4.
  version="$version.$BUILD"
  sed -i.bak -e "s/^version: .*/version: \"$version\"/" \
    -e "s/^name: .*/name: Open WebUI Portal (develop)/" "$tree/portal/config.yaml"
  sed -i.bak "s/^name: .*/name: Open WebUI Portal (develop)/" "$tree/repository.yaml"
  sed -i.bak "s/^TEST_BUILD = False$/TEST_BUILD = True/" "$tree/portal/run.py"
  rm "$tree/portal/config.yaml.bak" "$tree/repository.yaml.bak" "$tree/portal/run.py.bak"
  # The app's own pages are about the release.
  for page in README.md DOCS.md; do
    {
      printf '**This is a test build of develop.** Turn on **Include pre-releases** in the Marketplace, and install the integration'\''s pre-release too: see [how to test develop](%s).\n\n' \
        "https://github.com/zmnatz/ha-owui-portal/blob/develop/docs/development.md#test-develop-in-home-assistant"
      git show "$source:portal/$page"
    } > "$tree/portal/$page"
  done
  {
    printf '# Changelog\n\n## %s\n\nTest build of develop at %s. Not released yet:\n\n' "$version" "${source:0:7}"
    git log --no-merges --format='- %s' "origin/main..$source"
  } > "$tree/portal/CHANGELOG.md"
  cat > "$tree/README.md" <<README
# Test builds of the Open WebUI Portal app

[![Add the develop app repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fzmnatz%2Fha-owui-portal%23app-develop)

By hand, add the repository \`https://github.com/zmnatz/ha-owui-portal#app-develop\`, including \`#app-develop\`, in the app store. Stop the released app first, and turn on **Include pre-releases** in the Marketplace to install the integration'\''s pre-release too: see [how to test develop](https://github.com/zmnatz/ha-owui-portal/blob/develop/docs/development.md#test-develop-in-home-assistant).

Generated from [\`develop\`](https://github.com/zmnatz/ha-owui-portal/tree/develop). Don't edit this branch: every push to \`develop\` replaces what is here.
README
else
  git show "$source:CHANGELOG.md" > "$tree/portal/CHANGELOG.md"
fi

# The tree, through an index of its own, so that the checkout stays as it is.
export GIT_INDEX_FILE="$tree.index"
trap 'rm -rf "$tree" "$GIT_INDEX_FILE"' EXIT
git --work-tree="$tree" add -A -f
written="$(git write-tree)"
# On top of the last build, so that a push never rewrites the branch.
parent="$(git rev-parse -q --verify "refs/remotes/origin/$branch" || true)"
if [ -n "$parent" ] && [ "$(git rev-parse "$parent^{tree}")" = "$written" ]; then
  echo "$branch is up to date."
  exit 0
fi
commit="$(git commit-tree "$written" ${parent:+-p "$parent"} \
  -m "build: $version from ${source:0:7}")"
git push -q origin "$commit:refs/heads/$branch"
echo "Pushed $version to $branch."
