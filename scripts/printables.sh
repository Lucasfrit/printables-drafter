#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec uv run --no-project --python 3.12 \
  --with playwright \
  --with markdown \
  python "$SCRIPT_DIR/printables_upload.py" "$@"
