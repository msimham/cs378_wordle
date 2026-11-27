"""Demo 2: a test that catches a wrong result.

The check: replay Selby's published optimal SALET tree (7,920 guesses, an outside source)
through the game's feedback function, and compare that function with the bot's table.
First on the real code (passes), then with a realistic bug injected into the game's
feedback (fails, and says exactly where).

    python -m demo.catch_bug
"""

from __future__ import annotations

import random
from collections import Counter

from bot.patterns import decode
from checks.selby_replay import TREE, parse, replay
from demo.common import banner, words_and_table
from game import rules


def buggy_feedback(guess: str, answer: str) -> int:
    """game.rules.feedback with one plausible bug: yellows assigned right to left."""
    colors = [2 if g == a else 0 for g, a in zip(guess, answer)]
    unmatched = Counter(a for a, c in zip(answer, colors) if c != 2)
    for i in reversed(range(5)):  # BUG: should be left to right
        if colors[i] == 0 and unmatched[guess[i]] > 0:
            colors[i] = 1
            unmatched[guess[i]] -= 1
    return sum(c * 3 ** (4 - i) for i, c in enumerate(colors))


def run_checks(label: str, feedback) -> bool:
    words, table = words_and_table()
    paths = parse(TREE.read_text().splitlines())
    sel = replay(paths, feedback, words.answers)
    rng = random.Random(0)
    m = table.matrix
    pairs = [(rng.randrange(len(words.guesses)), rng.randrange(len(words.answers)))
             for _ in range(300_000)]
    bad = [(words.guesses[r], words.answers[c], feedback(words.guesses[r], words.answers[c]),
            int(m[r, c])) for r, c in pairs
           if feedback(words.guesses[r], words.answers[c]) != m[r, c]]
    ok = sel.ok and not bad
    print(f"\n  [{label}]")
    print(f"    Selby SALET replay : {sel.total_guesses} guesses, {len(sel.mismatches)} mismatches"
          f"  -> {'PASS' if sel.ok else 'FAIL'}")
    print(f"    vs bot's table     : 300,000 pairs, {len(bad):,} mismatches"
          f"  -> {'PASS' if not bad else 'FAIL'}")
    for g, a, got, want in bad[:3]:
        print(f"      {g.upper()} vs {a.upper()}: feedback says {decode(got)}, correct is {decode(want)}")
    return ok


def main() -> int:
    banner("DEMO 2: a test that catches a wrong result")
    good = run_checks("real game.rules.feedback", rules.feedback)
    broken = run_checks("feedback with an injected bug (yellows right to left)", buggy_feedback)
    print(f"\n  real code passes: {good};  buggy code caught: {not broken}")
    print("  (./check.sh runs the full version: all 30,030,180 pairs + the Selby replay)")
    return 0 if good and not broken else 1


if __name__ == "__main__":
    raise SystemExit(main())
