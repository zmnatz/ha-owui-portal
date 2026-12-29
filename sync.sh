#!/usr/bin/env bash
# Copy the integration into the app, from main or another git ref.
set -euo pipefail
cd "$(dirname "$0")"
ref="${1:-origin/main}"
rm -rf portal/integration
mkdir portal/integration
git archive "$ref:custom_components/openwebui_portal" | tar x -C portal/integration
# The app and the integration share one version.
version="$(sed -n 's/.*"version": "\(.*\)".*/\1/p' portal/integration/manifest.json)"
sed -i.bak "s/^version: .*/version: \"$version\"/" portal/config.yaml
rm portal/config.yaml.bak
echo "Copied the integration $version from $(git rev-parse --short "$ref"). Add it to portal/CHANGELOG.md."
