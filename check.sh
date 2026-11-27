#!/usr/bin/env bash
# The one command: every check behind the project's claims. Exit 0 only if all pass.
#
#   ./check.sh                 uses A's feedback as the referee (WORDLE_FEEDBACK=module:function)
#   REFEREE=b ./check.sh       development only, until A's rules engine exists
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
REFEREE="${REFEREE:-partner}"
OUT="$(mktemp -d)"; trap 'rm -rf "$OUT"' EXIT

step() { printf '\n== %s\n' "$*"; }

step "hand-written tests unchanged";      $PY -m checks sums
step "pattern table built and validated"; $PY -m bot.patterns build
step "unit, property, tiny-list tests";   $PY -m pytest -q
step "checks on A's code";                $PY -m checks --referee "$REFEREE" allpairs selby ranker
if [ -f tests/test_integration.py ]; then
  step "real websocket server";           $PY -m pytest -q -m integration
else
  step "real websocket server: SKIPPED (no tests/test_integration.py until the server exists)"
fi

step "benchmark: all, twice; candidates; baseline seeds 0-2"
$PY -m bench --referee "$REFEREE" --pool all        --out "$OUT/greedy_all_entropy.json"
$PY -m bench --referee "$REFEREE" --pool all        --out "$OUT/greedy_all_entropy.run2.json"
$PY -m bench --referee "$REFEREE" --pool candidates --out "$OUT/greedy_candidates_entropy.json"
for s in 0 1 2; do
  $PY -m bench --referee "$REFEREE" --bot random --seed "$s" --out "$OUT/random_seed$s.json"
done

step "determinism, committed results, floor, max 6, beats baseline"
$PY -m bench.verify "$OUT" --committed results
$PY -m bench.summary "$OUT"
printf '\ncheck.sh: ALL CHECKS PASSED\n'
