#!/usr/bin/env bash
# Check that Postgres and both services are healthy. Exits non-zero if any component is not.
# Usage: bash scripts/healthcheck.sh
# Env:   ANALYTICS_URL (default http://127.0.0.1:8000)  STORE_URL (default http://127.0.0.1:8001)
set -uo pipefail

export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

ANALYTICS_URL="${ANALYTICS_URL:-http://127.0.0.1:8000}"
STORE_URL="${STORE_URL:-http://127.0.0.1:8001}"

failed=0

check_http() { # name url
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$2" || true)
  if [ "$code" = "200" ]; then
    echo "ok    $1 ($2 -> 200)"
  else
    echo "FAIL  $1 ($2 -> ${code:-no response})" >&2
    failed=1
  fi
}

if docker compose -f sut/docker-compose.yml exec -T postgres pg_isready -U vma_admin -d vma -q 2>/dev/null; then
  echo "ok    postgres (pg_isready)"
else
  echo "FAIL  postgres (pg_isready)" >&2
  failed=1
fi

check_http "analytics /health" "$ANALYTICS_URL/health"
check_http "event-store /health" "$STORE_URL/health"

exit "$failed"
