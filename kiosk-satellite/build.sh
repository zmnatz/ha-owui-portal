#!/usr/bin/env bash
# Test the Kiosk Satellite plugin and build its ZIP, in dist/.
# Needs Python 3, a JDK from 17 (JAVA_HOME) and an Android SDK with build-tools (ANDROID_HOME).
set -euo pipefail
cd "$(dirname "$0")"

# The plugin SDK and its build tools, at a commit that was read.
sdk_commit=5df9dbc57f495344414e1b66c263badeb5f8617c
sdk="${XDG_CACHE_HOME:-$HOME/.cache}/kiosk-satellite-plugins/$sdk_commit"
if [ ! -f "$sdk/tools/build.py" ]; then
  mkdir -p "$sdk"
  git -C "$sdk" init -q
  git -C "$sdk" fetch -q --depth 1 https://github.com/jxlarrea/kiosk-satellite-plugins "$sdk_commit"
  git -C "$sdk" checkout -q FETCH_HEAD
fi

java="${JAVA_HOME:+$JAVA_HOME/bin/}"
classes="$(mktemp -d)"
trap 'rm -rf "$classes"' EXIT
"${java}javac" -d "$classes" src/io/github/zmnatz/portalviewer/Visibility.java tests/VisibilityTest.java
"${java}java" -cp "$classes" io.github.zmnatz.portalviewer.VisibilityTest

python3 "$sdk/tools/build.py" "$PWD" "$@"
