"""python -m bench.verify RUN_DIR [--committed results/]: the gates check.sh enforces.

Fails (exit 1) if any of these hold:
  - the two `all` runs (greedy_all_entropy.json, greedy_all_entropy.run2.json) differ
  - a run differs from its committed file in results/ (or no committed file exists)
  - a full run totals fewer than 7,920 guesses (below the proven optimum: a bug)
  - a run has unsolved games
  - the greedy `all` run needs more than 6 guesses for some answer
  - greedy `all` does not use strictly fewer guesses than every baseline seed
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bench.report import MAX_GUESSES, OPTIMUM_TOTAL

MAIN = "greedy_all_entropy.json"
REPEAT = "greedy_all_entropy.run2.json"


def _load(p: Path) -> dict:
    return json.loads(p.read_text())


def check(run_dir: Path, committed: Path) -> list[str]:
    errors: list[str] = []
    runs = {p.name: _load(p) for p in sorted(run_dir.glob("*.json"))}
    if MAIN not in runs:
        return [f"missing {MAIN} in {run_dir}"]

    if REPEAT in runs and runs[REPEAT]["results_sha256"] != runs[MAIN]["results_sha256"]:
        errors.append(f"{MAIN} and {REPEAT} differ: the benchmark is not deterministic")

    for name, run in runs.items():
        if name == REPEAT:
            continue
        s = run["results"]["summary"]
        ref = committed / name
        if not ref.exists():
            errors.append(f"{name}: no committed results/{name} to compare against")
        elif _load(ref)["results_sha256"] != run["results_sha256"]:
            errors.append(f"{name}: differs from committed results/{name}")
        if s["unsolved"]:
            errors.append(f"{name}: {len(s['unsolved'])} unsolved games")
        if s["below_optimum"]:
            errors.append(f"{name}: total {s['total_guesses']} < optimum {OPTIMUM_TOTAL} (bug)")

    main = runs[MAIN]["results"]["summary"]
    if main["max"] > MAX_GUESSES:
        errors.append(f"{MAIN}: max {main['max']} guesses > {MAX_GUESSES} ({main['failures']})")
    baselines = {n: r for n, r in runs.items() if n.startswith("random_seed")}
    if not baselines:
        errors.append("no baseline runs (random_seed*.json)")
    for name, run in baselines.items():
        b = run["results"]["summary"]["total_guesses"]
        if not main["total_guesses"] < b:
            errors.append(f"{MAIN} total {main['total_guesses']} does not beat {name} ({b})")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bench.verify", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--committed", type=Path, default=Path("results"))
    args = ap.parse_args(argv)
    errors = check(args.run_dir, args.committed)
    for e in errors:
        print(f"FAIL: {e}", file=sys.stderr)
    if not errors:
        print("bench.verify: all gates pass", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
