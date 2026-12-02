"""python -m bench.duel: the D5 tournament. Does the defend term (λ) matter? (design §I.4.3)

Every λ in LAMBDAS plays every other λ. Each pairing plays the same `--pairs` pairs of
answer secrets (seeded), each twice with the first move swapped, through the real
`game.duel.Duel` core. Both players are bots, so each move is charged bot_move_seconds and
no game depends on real time. Power-ups are off, so only λ differs between the players.

A second, smaller experiment ("smoke") plays the chosen λ with Smoke against the same λ
without it, on the same pairs.

Decision rule (written before running, design §I.4.3): λ's points rate against λ = 0 is
(wins + ½ draws) / games, with the normal 95% interval rate ± 1.96·√(rate(1−rate)/games).
If no λ > 0 has an interval entirely above 0.5, the defend term is cosmetic. Otherwise the
λ with the highest rate becomes the careful style's default.

    python -m bench.duel --out results/duel_tournament.json        # full (~10 min, --workers)
    python -m bench.duel --verify results/duel_tournament.json     # replay a prefix (check.sh)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import combinations
from pathlib import Path

LAMBDAS = (0.0, 0.25, 0.5, 1.0, 2.0)
SEED = 2026
PAIRS = 200
VOCAB = "scowl60"  # the bot people play (DECISIONS.md D7)
BOT_MOVE_SECONDS = 15.0


@lru_cache(maxsize=None)
def _bot(leak_weight: float, vocab: str):
    from bot.factory import BotSpec, make_bot

    pool = "all" if vocab == "answers" else "vocab"
    return make_bot(BotSpec(kind="duel", leak_weight=leak_weight, vocab=vocab, pool=pool))


def secret_pairs(pairs: int, seed: int = SEED) -> list[tuple[str, str]]:
    from game import rules

    rng = random.Random(seed)
    return [tuple(rng.sample(rules.ANSWERS, 2)) for _ in range(pairs)]


def _view(duel, me: str) -> list[tuple[str, int | None, int | None]]:
    """me's DuelHistory: (word, pattern on my word as the opponent saw it, on theirs)."""
    other = next(p for p in ("a", "b") if p != me)
    return [(t.word, t.shown(me), t.shown(other)) for t in duel.turns if t.kind == "guess"]


def play_game(spec_a: tuple[float, bool], spec_b: tuple[float, bool], secrets: tuple[str, str],
              first: str, vocab: str) -> dict:
    """One game between player "a" (λ, smoke allowed) and "b", through game.duel.Duel."""
    from game.duel import Duel

    specs = {"a": spec_a, "b": spec_b}
    duel = Duel({"a": secrets[0], "b": secrets[1]}, first, bots=("a", "b"),
                bot_move_seconds=BOT_MOVE_SECONDS)
    moves: list[str] = []
    t = 0.0
    while not duel.done(t):
        t += 1.0
        p = duel.to_move
        lam, smoke_ok = specs[p]
        word, smoke = _bot(lam, vocab).next_action(duel.secret(p), _view(duel, p),
                                                   smoke_ok and "smoke" in duel.powers_left(p))
        if smoke:
            duel.smoke(p, t)
        r = duel.guess(p, word, t)
        assert r.legal, (p, word, r.reason)
        moves.append(("*" if smoke else "") + word)
    out = duel.outcome(t)
    score = duel.score(t)
    return {"first": first, "secrets": list(secrets), "moves": moves,
            "winner": out.winner, "reason": out.reason,
            "totals": {p: score[p]["total"] for p in ("a", "b")}}


def _job(args) -> list[dict]:
    spec_a, spec_b, pair, vocab = args
    return [play_game(spec_a, spec_b, pair, first, vocab) for first in ("a", "b")]


def run_pairing(spec_a, spec_b, pairs, vocab, pool) -> list[dict]:
    jobs = [(spec_a, spec_b, pair, vocab) for pair in pairs]
    results = pool.map(_job, jobs, chunksize=8) if pool else map(_job, jobs)
    return [g for two in results for g in two]


def summarize(games: list[dict]) -> dict:
    n = len(games)
    wins = Counter(g["winner"] or "draw" for g in games)
    reasons = Counter(g["reason"] for g in games)
    rate = (wins["a"] + 0.5 * wins["draw"]) / n
    half = 1.96 * math.sqrt(rate * (1 - rate) / n)
    return {"games": n, "a_wins": wins["a"], "b_wins": wins["b"], "draws": wins["draw"],
            "reasons": dict(sorted(reasons.items())),
            "a_points_rate": round(rate, 4), "a_ci95": [round(rate - half, 4), round(rate + half, 4)],
            "avg_game_length": round(sum(len(g["moves"]) for g in games) / n, 3),
            "avg_totals": {p: round(sum(g["totals"][p] for g in games) / n, 3) for p in ("a", "b")}}


def sha(games: list[dict]) -> str:
    return hashlib.sha256(json.dumps(games, sort_keys=True).encode()).hexdigest()


def tournament(pairs: int, seed: int, vocab: str, workers: int, smoke: bool = True) -> dict:
    sp = secret_pairs(pairs, seed)
    pool = ProcessPoolExecutor(workers) if workers > 1 else None
    try:
        pairings = []
        for la, lb in combinations(LAMBDAS, 2):
            # a = the larger λ, so a_points_rate reads "how the more careful bot did"
            games = run_pairing((lb, False), (la, False), sp, vocab, pool)
            pairings.append({"a": {"lambda": lb, "smoke": False}, "b": {"lambda": la, "smoke": False},
                             "summary": summarize(games), "games": games})
        versus0 = {str(p["a"]["lambda"]): p["summary"] for p in pairings if p["b"]["lambda"] == 0.0}
        above = {k: v for k, v in versus0.items() if v["a_ci95"][0] > 0.5}
        best = max(above, key=lambda k: versus0[k]["a_points_rate"]) if above else None
        decision = {"cosmetic": best is None, "chosen_lambda": float(best) if best else None,
                    "rule": "points rate vs λ=0 with its 95% interval entirely above 0.5"}
        smoke_exp = None
        if smoke and best is not None:
            lam = float(best)
            games = run_pairing((lam, True), (lam, False), sp, vocab, pool)
            smoke_exp = {"a": {"lambda": lam, "smoke": True}, "b": {"lambda": lam, "smoke": False},
                         "summary": summarize(games),
                         "smoked_games": sum(any(m.startswith("*") for m in g["moves"]) for g in games),
                         "games": games}
    finally:
        if pool:
            pool.shutdown()
    all_games = [g for p in pairings for g in p["games"]] + (smoke_exp["games"] if smoke_exp else [])
    reasons = Counter(g["reason"] for p in pairings for g in p["games"])
    return {"meta": {"lambdas": list(LAMBDAS), "pairs": pairs, "seed": seed, "vocab": vocab,
                     "bot_move_seconds": BOT_MOVE_SECONDS, "power_ups": "off (smoke experiment separate)"},
            "decision": decision, "versus_lambda_0": versus0,
            "endings": dict(sorted(reasons.items())),
            "pairings": pairings, "smoke": smoke_exp, "games_sha256": sha(all_games)}


def verify(path: Path, prefix: int, workers: int) -> list[str]:
    """Replay the first `prefix` pairs of every pairing; each game must match the file."""
    committed = json.loads(path.read_text())
    m = committed["meta"]
    sp = secret_pairs(m["pairs"], m["seed"])[:prefix]
    errors = []
    pool = ProcessPoolExecutor(workers) if workers > 1 else None
    try:
        runs = list(committed["pairings"])
        if committed.get("smoke"):
            runs.append(committed["smoke"])
        for p in runs:
            a = (p["a"]["lambda"], p["a"]["smoke"])
            b = (p["b"]["lambda"], p["b"]["smoke"])
            got = run_pairing(a, b, sp, m["vocab"], pool)
            want = p["games"][: 2 * prefix]
            if got != want:
                i = next(i for i, (x, y) in enumerate(zip(got, want)) if x != y)
                errors.append(f"λ {a} vs {b}: game {i} differs: {got[i]} != {want[i]}")
    finally:
        if pool:
            pool.shutdown()
    if sha([g for p in committed["pairings"] for g in p["games"]]
           + (committed["smoke"]["games"] if committed.get("smoke") else [])) != committed["games_sha256"]:
        errors.append("games_sha256 doesn't match the games in the file")
    return errors


def report(t: dict) -> str:
    lines = [f"Double Edge tournament: {t['meta']['pairs']} pairs x 2 orders per pairing, "
             f"vocab={t['meta']['vocab']}, seed={t['meta']['seed']}",
             "", "| λ vs λ=0 | games | wins | draws | losses | points rate | 95% interval |",
             "|---|---|---|---|---|---|---|"]
    for lam, s in t["versus_lambda_0"].items():
        lines.append(f"| {lam} | {s['games']} | {s['a_wins']} | {s['draws']} | {s['b_wins']} | "
                     f"{s['a_points_rate']:.3f} | {s['a_ci95'][0]:.3f}–{s['a_ci95'][1]:.3f} |")
    lines += ["", "| pairing (a vs b) | a rate | 95% interval | avg game length (guesses, both players) | endings |", "|---|---|---|---|---|"]
    for p in t["pairings"]:
        s = p["summary"]
        lines.append(f"| {p['a']['lambda']} vs {p['b']['lambda']} | {s['a_points_rate']:.3f} | "
                     f"{s['a_ci95'][0]:.3f}–{s['a_ci95'][1]:.3f} | {s['avg_game_length']} | {s['reasons']} |")
    d = t["decision"]
    lines += ["", f"Endings over all pairings: {t['endings']}",
              "Decision: " + ("the defend term is cosmetic (no λ > 0 beats λ = 0 with confidence)"
                              if d["cosmetic"] else f"λ = {d['chosen_lambda']}")]
    if t.get("smoke"):
        s = t["smoke"]["summary"]
        lines.append(f"Smoke: λ={t['smoke']['a']['lambda']} with Smoke vs without: rate "
                     f"{s['a_points_rate']:.3f} ({s['a_ci95'][0]:.3f}–{s['a_ci95'][1]:.3f}), "
                     f"smoked in {t['smoke']['smoked_games']} of {s['games']} games")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bench.duel", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pairs", type=int, default=PAIRS)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--vocab", choices=["scowl60", "answers"], default=VOCAB)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--out", type=Path)
    ap.add_argument("--verify", type=Path, help="replay a prefix of this committed tournament")
    ap.add_argument("--prefix", type=int, default=5, help="--verify: pairs replayed per pairing")
    args = ap.parse_args(argv)
    if args.verify:
        errors = verify(args.verify, args.prefix, args.workers)
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        print("bench.duel --verify: " + ("FAILED" if errors else
              f"first {args.prefix} pairs of every pairing replay exactly"), file=sys.stderr)
        return 1 if errors else 0
    t0 = time.time()
    t = tournament(args.pairs, args.seed, args.vocab, args.workers)
    print(report(t))
    print(f"\n({time.time() - t0:.0f} s, {args.workers} workers)", file=sys.stderr)
    if args.out:
        args.out.write_text(json.dumps(t, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
