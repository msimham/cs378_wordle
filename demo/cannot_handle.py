"""Demo 3: a specific case the bot cannot handle.

The bot assumes the secret is one of the 2,315 official answers. QAJAQ is a legal guess
(it is in the 12,972-word list) but not an answer, so after a few guesses no answer is
consistent with the colors and the bot stops with an error instead of guessing.

    python -m demo.cannot_handle [--secret qajaq]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from checks.selby_replay import TREE, parse
from demo.common import banner, board, bot
from game import rules

RESULTS = Path(__file__).resolve().parent.parent / "results" / "greedy_all_entropy.json"


def play_until_stuck(secret: str):
    history = []
    while True:
        try:
            guess = bot("all").next_guess(history)
        except ValueError as e:
            return history, e
        history.append((guess, rules.feedback(guess, secret)))
        if history[-1][1] == rules.WIN:
            return history, None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m demo.cannot_handle")
    ap.add_argument("--secret", default="qajaq")
    secret = ap.parse_args(argv).secret
    banner("DEMO 3: a case the bot cannot handle")
    print(f"  secret = {secret.upper()}: legal guess? {secret in rules.LEGAL}; "
          f"one of the 2,315 answers? {secret in rules.ANSWERS}\n")
    history, err = play_until_stuck(secret)
    print(board(history))
    if err:
        print(f"\n  bot stops: ValueError: {str(err)[:70]}...")
        print("  Why: the bot only considers the 2,315 answers. The game's pick_secret() only")
        print("  picks from those, so a real race never hits this; a server given any other")
        print("  secret (e.g. a newer NYT word) would leave the bot unable to continue.")
        print("  In a race, the bot leaves (a forfeit) and the others play on (tests/test_demo.py).")
    else:
        print("\n  (this secret is an answer, so the bot solved it)")

    # A second, softer limit: greedy one-step entropy is not optimal.
    games = {g["answer"]: g["guesses"] for g in json.loads(RESULTS.read_text())["results"]["games"]}
    selby = {p[-1][0]: p for p in parse(TREE.read_text().splitlines())}
    total = sum(len(g) for g in games.values())
    print(f"\n  Also: greedy is not optimal. Total {total} guesses vs. the proven optimum 7920.")
    for word in ("waver",):  # the bot's only 6-guess word
        print(f"    {word.upper()}: bot {len(games[word])} guesses ({' '.join(games[word])}), "
              f"Selby's tree {len(selby[word])} ({' '.join(g for g, _ in selby[word])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
