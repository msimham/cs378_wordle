"""python -m checks [--referee partner|b] COMMAND...

  sums       hand-written tests match tests/handwritten/SHA256SUMS   (--update rewrites it)
  allpairs   A's feedback == B's table on all 30.0 M pairs
  selby      Selby's SALET tree replays exactly (7,920 guesses), through A's feedback
             and through B's table
  ranker     the reference ranker agrees with the worked examples
  mutation   D4 study: which check catches each broken feedback (slow; not in check.sh)
"""

from __future__ import annotations

import argparse
import sys
import time

from bench import referee
from bot.patterns import PatternTable
from bot.wordlists import WordLists
from checks import allpairs, mutants, ref_ranker, selby_replay, sums


def _sums(args) -> bool:
    if args.update:
        sums.update()
        print("sums: SHA256SUMS rewritten")
        return True
    errors = sums.verify()
    for e in errors:
        print(f"sums: FAIL {e}")
    if not errors:
        print("sums: hand-written tests unchanged")
    return not errors


def _allpairs(args) -> bool:
    label, fb = referee.resolve(args.referee)
    t0 = time.perf_counter()
    r = allpairs.check(fb, workers=args.workers)
    print(f"allpairs [{label}]: {r.pairs:,} pairs, {r.mismatches:,} mismatches "
          f"({time.perf_counter() - t0:.1f}s)")
    for e in r.examples:
        print(f"  {e}")
    return r.ok


def _selby(args) -> bool:
    words = WordLists.load()
    paths = selby_replay.parse(selby_replay.TREE.read_text().splitlines())
    m = PatternTable.load(words).matrix
    col = {a: i for i, a in enumerate(words.answers)}
    table_fb = lambda g, a: int(m[words.row_of(g), col[a]])  # noqa: E731
    label, fb = referee.resolve(args.referee)
    ok = True
    for name, f in ((label, fb), ("B's table", table_fb)):
        r = selby_replay.replay(paths, f, words.answers)
        print(f"selby [{name}]: {r.answers} answers, {r.total_guesses} guesses, "
              f"{len(r.mismatches)} mismatches")
        for e in (r.problems + r.mismatches)[:10]:
            print(f"  {e}")
        ok &= r.ok
    return ok


RANKER_EXAMPLES = [
    # (players as name:guesses or name:DNF, expected winners under "draw")
    ("alice:3 bot:4 bob:5", ["alice"]),
    ("alice:4 bot:4 bob:5", ["alice", "bot"]),
    ("alice:4 bob:4 bot:4", ["alice", "bob", "bot"]),
    ("alice:DNF bob:DNF bot:6", ["bot"]),
    ("alice:DNF bob:DNF bot:DNF", []),
]


def _ranker(args) -> bool:
    ok = True
    for spec, expected in RANKER_EXAMPLES:
        players = []
        for i, tok in enumerate(spec.split()):
            name, g = tok.split(":")
            solved = g != "DNF"
            players.append(ref_ranker.PlayerResult(
                name, name == "bot", solved, int(g) if solved else 6,
                finish_time=(10.0 - i) if solved else None))
        got = ref_ranker.winners(players, "draw")
        good = got == expected
        ok &= good
        print(f"ranker: {spec:28s} -> {got} {'ok' if good else f'FAIL expected {expected}'}")
    return ok


def _mutation(args) -> bool:
    words = WordLists.load()
    paths = selby_replay.parse(selby_replay.TREE.read_text().splitlines())
    print("| Mutant | All-pairs mismatches | Selby mismatches | all-pairs time | Selby time |")
    print("|---|---|---|---|---|")
    for name, fb in mutants.MUTANTS.items():
        t0 = time.perf_counter()
        ap = allpairs.check(fb, workers=args.workers)
        t1 = time.perf_counter()
        sr = selby_replay.replay(paths, fb, words.answers)
        t2 = time.perf_counter()
        print(f"| {name} | {ap.mismatches:,} | {len(sr.mismatches):,} | {t1 - t0:.1f} s "
              f"| {t2 - t1:.2f} s |", flush=True)
    return True


COMMANDS = {"sums": _sums, "allpairs": _allpairs, "selby": _selby, "ranker": _ranker,
            "mutation": _mutation}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m checks", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("commands", nargs="+", choices=sorted(COMMANDS))
    ap.add_argument("--referee", choices=["partner", "b"], default="partner")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--update", action="store_true", help="sums: rewrite SHA256SUMS")
    args = ap.parse_args(argv)
    ok = True
    for cmd in args.commands:
        try:
            ok &= COMMANDS[cmd](args)
        except RuntimeError as e:  # e.g. A's feedback function is not importable yet
            print(f"{cmd}: FAIL {e}")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
