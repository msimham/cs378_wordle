#!/usr/bin/env bash
# Run the three demo scripts in order (about 15 s).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
$PY -m demo.race "$@"
$PY -m demo.catch_bug
$PY -m demo.cannot_handle
