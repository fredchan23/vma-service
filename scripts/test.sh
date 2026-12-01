#!/usr/bin/env bash
# Run the test suite and write HTML reports to reports/.
# Usage: bash scripts/test.sh [unit|fast|fault|ui|all] [extra pytest args]   (default: fast)
#   unit   tests/unit only; needs no running services
#   fast   everything except fault-injection, UI and performance tests (starts the stack if needed)
#   fault  fault-injection tests only, on the fault stack (kill containers; leaves it running)
#   ui     Playwright browser tests of the results page (needs `playwright install chromium` once)
#   all    fast, then fault
# Performance (Locust) runs have their own command (see SPEC.md).
set -euo pipefail

export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

mode="${1:-fast}"
[ $# -gt 0 ] && shift

if [ -x .venv/Scripts/python ]; then PY=.venv/Scripts/python
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else
  echo "test: no .venv found; run 'bash scripts/setup.sh' first." >&2
  exit 1
fi

ensure_stack() {
  if ! bash scripts/healthcheck.sh >/dev/null 2>&1; then
    echo "test: stack is not healthy; starting it"
    bash scripts/up.sh
  fi
}

html() { echo --html="reports/$1" --self-contained-html; }

run_unit()  { "$PY" -m pytest tests/unit $(html unit-report.html) "$@"; }
# Coverage covers the pure analytics modules that unit tests exercise in-process; the API and
# SQL tests drive containers, so they cannot contribute line coverage.
COV=(--cov=app.detector --cov=app.presets --cov=app.video --cov-branch
     --cov-report=html:reports/coverage --cov-report=term)
run_ui() {
  ensure_stack
  docker compose -f sut/docker-compose.yml up -d --wait
  "$PY" -m pytest tests/ui $(html ui-report.html) "$@"
}
# A fault run leaves the slowed-down analytics container behind; go back to the normal config.
run_fast() {
  ensure_stack
  docker compose -f sut/docker-compose.yml up -d --wait
  "$PY" -m pytest tests -m "not fault and not ui and not perf" "${COV[@]}" $(html report.html) "$@"
}
# The fault stack is the normal one plus sut/docker-compose.fault.yml (slower jobs, so there is time
# to kill a container mid-job). `up -d --wait` recreates only what the override changes.
run_fault() {
  ensure_stack
  docker compose -f sut/docker-compose.yml -f sut/docker-compose.fault.yml up -d --wait
  VMA_FAULT_STACK=1 "$PY" -m pytest tests -m fault $(html fault-report.html) "$@"
}

case "$mode" in
  unit)  run_unit "$@" ;;
  fast)  run_fast "$@" ;;
  fault) run_fault "$@" ;;
  ui)    run_ui "$@" ;;
  all)   run_fast "$@"; run_fault "$@" ;;
  *)     echo "usage: bash scripts/test.sh [unit|fast|fault|ui|all] [pytest args]" >&2; exit 2 ;;
esac
