#!/usr/bin/env bash
# Show recent logs for all services, or only the named ones. Extra flags go to `docker compose logs`.
# Usage: bash scripts/logs.sh [-f] [analytics|event-store|postgres ...]
set -euo pipefail

export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

docker compose -f sut/docker-compose.yml logs --tail=200 "$@"
