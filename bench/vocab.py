"""python -m bench.vocab: how much is knowing the answer list worth to the duel bot? (D7)

Compares the duel bot with vocab="answers" (it knows the 2,315 answers and guesses from all
12,972 legal words) against vocab="scowl60" (SCOWL 60 ∪ answers are its possible secrets
and its guesses, like a regular player).

1. Solve: plain Wordle on all 2,315 answers (λ = 0, the bot's own word hidden).
2. Duel: the two bots play each other through game/duel.py's rules, for both styles. Each
   random pair of answers is played twice, so each bot moves first once.

    python -m bench.vocab                 # 300 pairs per style (~3 min)
    python -m bench.vocab --pairs 50      # quicker
    python -m bench.vocab --out results/duel_vocab.json
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter

import numpy as np

from bot.factory import BotSpec, make_bot
from bot.patterns import feedback_b
from bot.wordlists import WordLists

SPECS = {"answers": dict(vocab="answers", pool="all"),
         "scowl60": dict(vocab="scowl60", pool="vocab")}


def solve(vocab: str) -> dict:
    bot = make_bot(BotSpec(kind="duel", **SPECS[vocab]))
    me = bot.choose_secret(0)
    counts, times, openers = [], [], Counter()
    for secret in WordLists.load().answers:
        hist: list = []
        while not hist or hist[-1][0] != secret:
            t = time.perf_counter()
            g = bot.next_move(me, hist)
            times.append(time.perf_counter() - t)
            hist.append((g, None, feedback_b(g, secret)))  # None: own word hidden
        counts.append(len(hist))
        openers[hist[0][0]] += 1
    c = np.array(counts)
    return {"avg": round(float(c.mean()), 4), "total": int(c.sum()), "max": int(c.max()),
            "over6": int((c > 6).sum()), "dist": {str(k): v for k, v in sorted(Counter(counts).items())},
            "opener": openers.most_common(1)[0][0],
            "move_p95_ms": round(float(np.percentile(times, 95)) * 1000, 2)}


def duel(leak_weight: float, pairs: int, seed: int = 7) -> dict:
    from demo.duel import play_game  # uses game/duel.py's rules

    bots = {v: make_bot(BotSpec(kind="duel", leak_weight=leak_weight, **SPECS[v])) for v in SPECS}
    answers = WordLists.load().answers
    rng = random.Random(seed)
    wins, reasons, points = Counter(), Counter(), Counter()
    for i in range(pairs):
        a, b = rng.sample(answers, 2)
        secrets = {"answers": a, "scowl60": b} if i % 2 == 0 else {"answers": b, "scowl60": a}
        for first in SPECS:
            log = play_game(secrets, first, lambda p, h: bots[p].next_move(secrets[p], h))
            wins[log.winner or "draw"] += 1
            reasons[log.reason] += 1
            for p in SPECS:
                points[p] += log.score[p]["total"]
    games = 2 * pairs
    return {"games": games, "wins": {k: wins[k] for k in ("answers", "scowl60", "draw")},
            "win_pct": {k: round(100 * wins[k] / games, 1) for k in ("answers", "scowl60")},
            "reasons": dict(reasons), "avg_points": {p: round(points[p] / games, 2) for p in SPECS}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bench.vocab")
    ap.add_argument("--pairs", type=int, default=300)
    ap.add_argument("--out", help="also write the numbers as JSON")
    args = ap.parse_args(argv)
    report: dict = {"solve": {}, "duel": {}}
    for v in SPECS:
        report["solve"][v] = solve(v)
        print(f"solve  {v:8} {report['solve'][v]}", flush=True)
    for style, lam in (("careful", 1.0), ("plain", 0.0)):
        report["duel"][style] = duel(lam, args.pairs)
        print(f"duel   {style:8} {report['duel'][style]}", flush=True)
    if args.out:
        with open(args.out, "w") as f:
            json.dump(report, f, indent=1)
            f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
