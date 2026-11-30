#!/usr/bin/env bash
# Drift check: regenerate the lossless clips in the test-tools container and compare decoded
# frame hashes with tests/data/manifest.json. A difference prints a warning (and a GitHub
# Actions warning annotation); it never fails, because the committed clips stay the test input.
# Usage: bash scripts/verify-clips.sh
set -euo pipefail

# Git Bash on Windows rewrites arguments that start with "/"; keep Docker arguments untouched.
export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

IMAGE=test-tools
docker build -q -t "$IMAGE" tests/tools >/dev/null

docker run --rm -e "GITHUB_ACTIONS=${GITHUB_ACTIONS:-}" -v "$PWD:/work" -w /work "$IMAGE" \
  python tests/data/generate_clips.py --verify
