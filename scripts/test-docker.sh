#!/usr/bin/env bash
# Run the API and SQL tests inside a Linux container, for machines whose host Python cannot load
# psycopg's binary DLLs (for example Windows Smart App Control blocks them).
# Usage: bash scripts/test-docker.sh [pytest args]   (default: tests/api tests/sql)
# Needs Docker. Starts the stack if it is not healthy. Fault, UI and perf tests are not run here:
# the UI tests work on the host (`bash scripts/test.sh ui`), the fault tests need `test.sh fault`.
set -euo pipefail

export MSYS_NO_PATHCONV=1
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! bash scripts/healthcheck.sh >/dev/null 2>&1; then
  echo "test-docker: stack is not healthy; starting it"
  bash scripts/up.sh
fi
docker compose -f sut/docker-compose.yml up -d --wait

docker build -q -f tests/Dockerfile.runner -t vma-test-runner . >/dev/null

targets=("$@")
[ ${#targets[@]} -eq 0 ] && targets=(tests/api tests/sql)

mkdir -p reports
docker run --rm \
  --network vma_default \
  -v //var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:/work" -w /work \
  -e ANALYTICS_URL=http://analytics:8000 \
  -e STORE_URL=http://event-store:8001 \
  -e DB_HOST=postgres -e DB_PORT=5432 \
  -e PYTHONDONTWRITEBYTECODE=1 \
  vma-test-runner \
  python -m pytest "${targets[@]}" -m "not fault and not ui and not perf" \
    -p no:cacheprovider --html=reports/docker-report.html --self-contained-html
