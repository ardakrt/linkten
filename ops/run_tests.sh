#!/bin/bash
set -euo pipefail
TD=$(mktemp -d)
trap "rm -rf $TD" EXIT
cd /opt/video-downloader
PYTHON_BIN="/opt/video-downloader/runtime-security/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="/opt/video-downloader/.venv/bin/python"
fi
"$PYTHON_BIN" scripts/optimize_static.py
DATA_DIR="$TD" SESSION_SECRET="test-secret-key" AKIS_SKIP_WORKERS="1" \
  "$PYTHON_BIN" -m unittest discover -s tests -v "$@"
if command -v node >/dev/null 2>&1; then
  node --test tests/*.cjs
fi
