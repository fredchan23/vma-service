#!/usr/bin/env bash
# Plant one fault at a time and see whether the fast suite notices.
# Usage: bash scripts/faults-matrix.sh [flag ...]     (default: every flag in app/faults.py)
# For each flag: restart analytics with FAULTS=<flag>, run the fast suite with -x (stop at the
# first failure: one catching test is enough), record caught / missed in reports/faults/<flag>.json.
# Prints the score table at the end; exits non-zero unless every fault was caught.
set -uo pipefail

export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ -x .venv/Scripts/python ]; then PY=.venv/Scripts/python
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else echo "faults-matrix: no .venv found; run 'bash scripts/setup.sh' first." >&2; exit 1; fi

if [ $# -gt 0 ]; then
  flags=("$@")
else
  mapfile -t flags < <("$PY" -c "import sys; sys.path.insert(0, 'sut/analytics-service'); \
from app import faults; print(*sorted(faults.REGISTRY), sep='\n')" | tr -d '\r')
fi

out=reports/faults
mkdir -p "$out"
rm -f "${flags[@]/#/$out/}".json 2>/dev/null || true

for flag in "${flags[@]}"; do
  echo "=== planting: $flag"
  code=99
  if FAULTS="$flag" bash scripts/up.sh >/dev/null; then
    FAULTS="$flag" "$PY" -m pytest tests -m "not fault and not ui and not perf" -x -q --tb=line \
      -p no:cacheprovider --junitxml="$out/$flag.xml"
    code=$?
  else
    echo "faults-matrix: the stack did not start with FAULTS=$flag" >&2
  fi
  "$PY" tests/tools/faults_score.py record "$flag" "$code" "$out/$flag.xml" "$out/$flag.json"
done

echo "=== restoring the correct build"
FAULTS= bash scripts/up.sh >/dev/null
"$PY" tests/tools/faults_score.py report "$out" | tee "$out/score.md"
exit "${PIPESTATUS[0]}"
