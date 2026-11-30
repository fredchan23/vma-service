#!/usr/bin/env bash
# Build the test-tools image and run clip generation inside it with the repo mounted at /work.
# Regenerating is deliberate: the committed clips are the test input and CI never runs this.
# Prints the ffmpeg version on every run. Drift check: scripts/verify-clips.sh.
# Usage: bash scripts/gen-clips.sh [args passed to tests/data/generate_clips.py]
#        bash scripts/gen-clips.sh --versions   (print ffmpeg and OpenCV versions and exit)
set -euo pipefail

# Git Bash on Windows rewrites arguments that start with "/"; keep Docker arguments untouched.
export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

IMAGE=test-tools
docker build -q -t "$IMAGE" tests/tools >/dev/null

if [[ "${1:-}" == "--versions" ]]; then
  docker run --rm "$IMAGE" sh -c 'cat /opt/ffmpeg-version.txt; python -c "import cv2; print(\"opencv\", cv2.__version__)"'
  exit 0
fi

docker run --rm -v "$PWD:/work" -w /work "$IMAGE" python tests/data/generate_clips.py "$@"
