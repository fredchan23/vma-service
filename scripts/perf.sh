#!/usr/bin/env bash
# Run the Locust load test against the running stack and write reports/perf.html and
# reports/perf-summary.json. Locust runs in a Linux container on the compose network, so it
# behaves the same on a laptop and on CI (gevent's native modules are blocked on some Windows
# hosts). Numbers are published, never gated: a failed request is reported in the summary, and
# this script still exits 0 unless Locust itself could not run.
# Usage: bash scripts/perf.sh [users] [run-time]     defaults: 4 users, 60s
set -euo pipefail

export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

users="${1:-4}"
run_time="${2:-60s}"

bash scripts/healthcheck.sh >/dev/null 2>&1 || bash scripts/up.sh
mkdir -p reports

# Same pinned base image as the test-tools image; locust and its dependencies come from the
# fully pinned tests/requirements.txt (as constraints, so nothing resolves to a newer version).
IMAGE="$(sed -n 's/^FROM \(python:3.13-slim@sha256:[0-9a-f]*\).*/\1/p' tests/tools/Dockerfile | head -1)"

set +e
docker run --rm --network vma_default -v "$PWD:/work" -w /work "$IMAGE" sh -c "
  pip install -q --disable-pip-version-check -c tests/requirements.txt locust &&
  locust -f tests/perf/locustfile.py --headless -u $users -r 1 -t $run_time \
    --host http://analytics:8000 --html reports/perf.html --exit-code-on-error 0"
status=$?
set -e

if [ ! -f reports/perf-summary.json ]; then
  echo "perf: Locust did not produce a summary (exit $status)" >&2
  exit 1
fi
