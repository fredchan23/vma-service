#!/usr/bin/env bash
# Stop the SUT and remove its containers, network and volumes (the database starts empty next time).
# Usage: bash scripts/down.sh
set -euo pipefail

export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

docker compose -f sut/docker-compose.yml down -v --remove-orphans
