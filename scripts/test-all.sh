#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${VIDEO_LIBRARY_TEST_DSN:-}" ]]; then
  echo "VIDEO_LIBRARY_TEST_DSN must point to the disposable test database" >&2
  exit 2
fi

project_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
"$project_root/.venv/bin/pytest" -q
"$project_root/scripts/test-ui.sh" -q
