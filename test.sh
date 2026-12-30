#!/usr/bin/env bash
# Test the Portal integration for Home Assistant against a real Portal server.
# Needs uv. Arguments go to pytest. With --browser as the first one, this runs the
# browser tests instead, and gets Chromium and Home Assistant's frontend for them.
set -euo pipefail
cd "$(dirname "$0")"

requirements=(-r requirements-test.txt)
if [ "${1:-}" = --browser ]; then
  shift
  browser=1
  requirements+=(-r requirements-browser.txt)
  # Two at a time. Add -n 0 to debug.
  set -- -n 2 tests/browser_admin.py tests/browser_cards.py "$@"
fi

venv="${XDG_CACHE_HOME:-$HOME/.cache}/portal-ha-integration"
python="$venv/bin/python"
[ -x "$python" ] || uv venv --quiet --python 3.14 "$venv"
uv pip install --quiet --python "$python" -r requirements-test.txt
# The harness pins Home Assistant, but not the libraries that go with it.
ha="$("$python" -c 'import homeassistant, os; print(os.path.dirname(homeassistant.__file__))')"
uv pip install --quiet --python "$python" "${requirements[@]}" habluetooth \
  -c "$ha/package_constraints.txt"

if [ -n "${browser:-}" ]; then
  # On CI, also what Chromium needs from the system.
  "$python" -m playwright install --only-shell ${CI:+--with-deps} chromium
fi

export PYTHONDONTWRITEBYTECODE=1
exec "$python" -m pytest -p no:cacheprovider "$@"
