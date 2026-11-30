#!/usr/bin/env bash
# Build the test-tools image and run clip generation inside it with the repo mounted at /work.
# Usage: bash scripts/gen-clips.sh [args passed to tests/data/generate_clips.py, e.g. --check]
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

if [[ ! -f tests/data/generate_clips.py ]]; then
  echo "gen-clips: tests/data/generate_clips.py does not exist yet (task 1.3)" >&2
  exit 1
fi

docker run --rm -v "$PWD:/work" -w /work "$IMAGE" python tests/data/generate_clips.py "$@"
