#!/usr/bin/env bash
# Set the version of the integration and the app on a release or hotfix branch,
# and print it.
# Takes patch, minor, major, or the new version.
set -euo pipefail
cd "$(dirname "$0")/../.."
manifest=custom_components/openwebui_portal/manifest.json
IFS=. read -r major minor patch <<< "$(jq -r .version "$manifest")"
case "$1" in
  patch) version="$major.$minor.$((patch + 1))" ;;
  minor) version="$major.$((minor + 1)).0" ;;
  major) version="$((major + 1)).0.0" ;;
  *) version="$1" ;;
esac
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "not x.y.z: $version" >&2; exit 1; }
# Not with jq, which would reformat the whole file.
sed -i.bak "s/\"version\": \".*\"/\"version\": \"$version\"/" "$manifest"
rm "$manifest.bak"
if [ -f portal/config.yaml ]; then
  sed -i.bak "s/^version: .*/version: \"$version\"/" portal/config.yaml
  log=portal/CHANGELOG.md
  if grep -q '^## Unreleased$' "$log"; then
    sed -i.bak "s/^## Unreleased$/## $version/" "$log"
  else
    awk -v v="$version" 'NR == 1 { print; printf "\n## %s\n\n- Integration %s.\n", v, v; next } 1' \
      "$log" > "$log.new"
    mv "$log.new" "$log"
  fi
  rm -f portal/config.yaml.bak "$log.bak"
fi
echo "$version"
