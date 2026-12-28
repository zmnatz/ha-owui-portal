#!/usr/bin/env bash
# Copy the integration into the app, from main or another git ref.
set -euo pipefail
cd "$(dirname "$0")"
ref="${1:-origin/main}"
rm -rf portal/integration
mkdir portal/integration
git archive "$ref:custom_components/openwebui_portal" | tar x -C portal/integration
echo "Copied the integration from $(git rev-parse --short "$ref"). Raise the version in portal/config.yaml."
