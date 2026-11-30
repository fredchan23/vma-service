#!/usr/bin/env bash
# Run the SUT detector over every ground-truth clip inside the test-tools container and write
# tests/data/tiers.json and docs/ground-truth-tiers.md. Run scripts/gen-clips.sh first.
# Usage: bash scripts/measure-clips.sh [--check]
set -euo pipefail

# Git Bash on Windows rewrites arguments that start with "/"; keep Docker arguments untouched.
export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

IMAGE=test-tools
docker build -q -t "$IMAGE" tests/tools >/dev/null

docker run --rm -v "$PWD:/work" -w /work -e PYTHONPATH=sut/analytics-service \
  "$IMAGE" python tests/tools/measure_clips.py "$@"
