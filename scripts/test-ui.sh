#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${VIDEO_LIBRARY_TEST_DSN:-}" ]]; then
  echo "VIDEO_LIBRARY_TEST_DSN must point to the disposable test database" >&2
  exit 2
fi

project_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
"$project_root/.venv/bin/python" -m playwright install --only-shell chromium
exec "$project_root/.venv/bin/pytest" \
  "$project_root/tests/e2e" \
  -m e2e \
  --browser chromium \
  --tracing retain-on-failure \
  --screenshot only-on-failure \
  --output "$project_root/test-results" \
  "$@"
