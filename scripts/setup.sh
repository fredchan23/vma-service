#!/usr/bin/env bash
# Create (or refresh) the test virtualenv in .venv and install the pinned test dependencies.
# Requires Python 3.13, the same minor version as the SUT. Safe to re-run.
# Usage: bash scripts/setup.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

find_python() {
  local candidate
  for candidate in python3.13 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 \
       && [ "$("$candidate" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" = "3.13" ]; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

if ! PY="$(find_python)"; then
  echo "setup: Python 3.13 not found on PATH (the SUT and the tests must share one minor version)." >&2
  exit 1
fi

if [ -x .venv/Scripts/python ]; then VENV_PY=.venv/Scripts/python   # Windows layout
elif [ -x .venv/bin/python ]; then VENV_PY=.venv/bin/python         # Linux / macOS layout
else
  echo "setup: creating .venv with $($PY --version)"
  "$PY" -m venv .venv
  if [ -x .venv/Scripts/python ]; then VENV_PY=.venv/Scripts/python; else VENV_PY=.venv/bin/python; fi
fi

if [ "$("$VENV_PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')" != "3.13" ]; then
  echo "setup: existing .venv is not Python 3.13; delete .venv and re-run." >&2
  exit 1
fi

"$VENV_PY" -m pip install --quiet --disable-pip-version-check -r tests/requirements.txt
echo "setup: ready ($("$VENV_PY" --version), pytest $("$VENV_PY" -m pytest --version 2>&1 | awk '{print $2}'), $("$VENV_PY" -m ruff --version))"
