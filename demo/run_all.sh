#!/usr/bin/env bash
# Run the three demo scripts non-interactively (about 15 s). Run each without --scripted to play it live.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
$PY -m demo.race --scripted "$@"
$PY -m demo.catch_bug --scripted
$PY -m demo.cannot_handle --scripted
