"""Demo 2: a test that catches a wrong result.

The check: replay Selby's published optimal SALET tree (7,920 guesses, an outside source)
through the game's feedback function, and compare that function with the bot's table.
First on the real code (passes), then with a realistic bug injected into the game's
feedback (fails, and says exactly where).

    python -m demo.catch_bug             # the check, then a live race on the buggy server
    python -m demo.catch_bug --scripted  # the check only
"""

from __future__ import annotations

import argparse
import random

from bot.patterns import decode
from checks.selby_replay import TREE, parse, replay
from demo.common import banner, words_and_table
from demo.live import add_live_args, play_live
from game import rules


def buggy_feedback(guess: str, answer: str) -> int:
    """game.rules.feedback with one plausible bug: a letter's supply is never used up.

    Every non-green copy of a letter that the answer still has turns yellow, however many
    copies the answer has. SCAPA vs MACHO shows both A's yellow, as if MACHO had two.
    (checks.mutants.m2_supply_never_used_up.)
    """
    unmatched = {a for g, a in zip(guess, answer) if g != a}
    colors = [2 if g == a else (1 if g in unmatched else 0) for g, a in zip(guess, answer)]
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


def live_config() -> dict:
    """Demo 2's live race on the buggy server: what the browser shows, and the guesses the
    showcase plays (SCAPA shows the bug, CHAMP is colored right, MACHO wins)."""
    return {"secret": "macho", "feedback": buggy_feedback,
            "title": "Demo 2: the injected bug in a real game",
            "page": {"check_secret": "macho", "outro": [
                "The check named this pair before the game started: "
                "SCAPA vs MACHO, feedback says -YY-Y, correct is -YY--.",
                "Selby replay: 93 mismatches. Bot's table: about 16,600 of 300,000 sampled pairs.",
                "Real game.rules.feedback: 0 mismatches. ./check.sh checks all 30,030,180 pairs."]},
            "intro": [
                "This server colors guesses with the buggy feedback. The secret is MACHO.",
                "Guess SCAPA: the buggy server shows -YY-Y (both A's yellow, as if MACHO had two),",
                "but the correct colors are -YY-- (MACHO has one A, so only the first is yellow).",
                "That's the pair the check above named. Then guess MACHO to finish.",
                "The bot gets wrong colors too, so it soon finds no answer fits and leaves."],
            "autoplay": ["scapa", "champ", "macho"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m demo.catch_bug")
    add_live_args(ap)
    args = ap.parse_args(argv)
    banner("DEMO 2: a test that catches a wrong result")
    good = run_checks("real game.rules.feedback", rules.feedback)
    broken = run_checks("feedback with an injected bug (extra copies of a letter also turn yellow)", buggy_feedback)
    print(f"\n  real code passes: {good};  buggy code caught: {not broken}")
    print("  (./check.sh runs the full version: all 30,030,180 pairs + the Selby replay)")
    ok = good and not broken
    if args.scripted or not ok:
        return 0 if ok else 1

    banner("DEMO 2, live: the same bug in a real game on localhost")
    cfg = live_config()
    live = play_live(cfg["secret"], name=args.name, players=args.players, host=args.host,
                     port=args.port, web=args.web, show_bot=args.show_bot, feedback=cfg["feedback"],
                     title=cfg["title"], page=cfg["page"], intro=cfg["intro"])
    return 0 if live else 1


if __name__ == "__main__":
    raise SystemExit(main())
