"""python -m bench: play every answer and write one JSON report.

Exit status 1 if the run is invalid (unsolved games) or beats the proven optimum (a bug).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from bench import referee
from bench.report import build_meta, build_report, canonical_json
from bench.runner import run_benchmark
from bot.factory import BotSpec
from bot.patterns import table_fingerprint
from bot.pools import POOLS
from bot.scorers import SCORERS
from bot.wordlists import WordLists

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"


def default_name(args: argparse.Namespace) -> str:
    if args.bot == "random":
        return f"random_seed{args.seed}.json"
    return f"greedy_{args.pool}_{args.scorer}.json"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bench", description=__doc__)
    ap.add_argument("--bot", choices=["greedy", "random"], default="greedy")
    ap.add_argument("--pool", choices=sorted(POOLS), default="all")
    ap.add_argument("--scorer", choices=sorted(SCORERS), default="entropy")
    ap.add_argument("--seed", type=int, default=0, help="baseline only")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--limit", type=int, default=None, help="first N answers (alphabetical)")
    ap.add_argument("--max-turns", type=int, default=20)
    ap.add_argument("--referee", choices=["partner", "b"], default="partner",
                    help="whose feedback scores the games (default: A's; 'b' for development)")
    ap.add_argument("--no-memo", action="store_true",
                    help="disable the bot memo, to measure real per-move time (same results)")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    try:
        label, _ = referee.resolve(args.referee)  # fail fast if A's function is missing
    except RuntimeError as e:
        print(f"bench: {e}", file=sys.stderr)
        return 1
    spec = BotSpec(kind=args.bot, pool=args.pool, scorer=args.scorer, seed=args.seed,
                   memo=not args.no_memo)
    words = WordLists.load(spec.data_dir)
    answers = list(words.answers[: args.limit] if args.limit else words.answers)

    t0 = time.perf_counter()
    games, move_times = run_benchmark(
        spec, answers, args.referee, workers=args.workers, max_turns=args.max_turns
    )
    runtime = time.perf_counter() - t0

    greedy = args.bot == "greedy"
    config = {
        "bot": args.bot,
        "pool": args.pool if greedy else None,
        "scorer": args.scorer if greedy else None,
        "seed": None if greedy else args.seed,
        "max_turns": args.max_turns,
        "limit": args.limit,
    }
    meta = build_meta(runtime, move_times, {
        "wordlists_fingerprint": words.fingerprint(),
        "table_fingerprint": table_fingerprint(words),
        "workers": args.workers,
        "memo": not args.no_memo,
        "referee": label,  # in meta: a correct A referee must reproduce the same results hash
    })
    report = build_report(config, games, meta)

    out = args.out or RESULTS_DIR / default_name(args)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(canonical_json(report))

    s = report["results"]["summary"]
    print(
        f"{out.name}: opener {s['opener']}  avg {s['average']}  total {s['total_guesses']}  "
        f"max {s['max']}  >6: {len(s['failures'])}  unsolved: {len(s['unsolved'])}  "
        f"time {meta['runtime_seconds']}s  move p95 {meta['move_ms_p95']}ms",
        file=sys.stderr,
    )
    if s["unsolved"]:
        print(f"INVALID: {len(s['unsolved'])} games hit --max-turns", file=sys.stderr)
        return 1
    if s["below_optimum"]:
        print(f"BUG: total {s['total_guesses']} is below the proven optimum 7920", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
