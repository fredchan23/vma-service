#!/usr/bin/env bash
# Build and start the SUT (Postgres, event store, analytics service) and wait until healthy.
# Usage: bash scripts/up.sh        Env: UP_WAIT_TIMEOUT (seconds, default 120)
set -euo pipefail

# Git Bash on Windows rewrites arguments that start with "/"; keep Docker arguments untouched.
export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

COMPOSE=(docker compose -f sut/docker-compose.yml)
timeout_s="${UP_WAIT_TIMEOUT:-120}"

start=$SECONDS
if ! "${COMPOSE[@]}" up -d --build --wait --wait-timeout "$timeout_s"; then
  echo "up: services did not become healthy within ${timeout_s}s" >&2
  "${COMPOSE[@]}" ps >&2 || true
  exit 1
fi
echo "up: all services healthy after $((SECONDS - start))s"
