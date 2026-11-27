"""Demo 3: a specific case the bot cannot handle.

The bot assumes the secret is one of the 2,315 official answers. QAJAQ is a legal guess
(it is in the 12,972-word list) but not an answer, so after a few guesses no answer is
consistent with the colors and the bot stops with an error instead of guessing.

    python -m demo.cannot_handle            # live: you and the bot race on QAJAQ on localhost
    python -m demo.cannot_handle --scripted # just print the bot's game
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from checks.selby_replay import TREE, parse
from demo.common import banner, board, bot
from demo.live import add_live_args, play_live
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


def live_config(secret: str = "qajaq") -> dict:
    """Demo 3's live race: what the browser shows, and the guesses the showcase plays."""
    s = secret.upper()
    return {"secret": secret, "feedback": None, "title": "Demo 3: a case the bot cannot handle",
            "page": {"outro": [
                f"{s} is a legal guess but not one of the 2,315 answers. "
                "The bot only considers those, so once no answer fits the colors it "
                "stops (ValueError) and leaves instead of guessing nonsense.",
                "pick_secret() only picks real answers, so this needs a hand-set "
                "secret, such as a newer NYT word.",
                *softer_limit_lines()]},
            "intro": [
                f"The server's secret is {s}, which isn't one of the answers.",
                "Watch the bot's row in the race panel: after a few guesses it leaves (a forfeit).",
                f"You can still win by guessing {s}."],
            "autoplay": ["train", "kappa", "cocoa", secret]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m demo.cannot_handle")
    ap.add_argument("--secret", default="qajaq")
    add_live_args(ap)
    args = ap.parse_args(argv)
    secret = args.secret
    banner("DEMO 3: a case the bot cannot handle")
    print(f"  secret = {secret.upper()}: legal guess? {secret in rules.LEGAL}; "
          f"one of the 2,315 answers? {secret in rules.ANSWERS}\n")
    if not args.scripted:
        cfg = live_config(secret)
        live = play_live(cfg["secret"], name=args.name, players=args.players, host=args.host,
                         port=args.port, web=args.web, show_bot=args.show_bot,
                         title=cfg["title"], page=cfg["page"], intro=cfg["intro"])
        if live is None:
            return 1
        print_softer_limit()
        return 0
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
    print_softer_limit()
    return 0


def softer_limit_lines() -> list[str]:
    # A second, softer limit: greedy one-step entropy is not optimal.
    games = {g["answer"]: g["guesses"] for g in json.loads(RESULTS.read_text())["results"]["games"]}
    selby = {p[-1][0]: p for p in parse(TREE.read_text().splitlines())}
    total = sum(len(g) for g in games.values())
    lines = [f"Also: greedy is not optimal. Total {total} guesses vs. the proven optimum 7920."]
    for word in ("waver",):  # the bot's only 6-guess word
        lines.append(f"{word.upper()}: bot {len(games[word])} guesses ({' '.join(games[word])}), "
                     f"Selby's tree {len(selby[word])} ({' '.join(g for g, _ in selby[word])})")
    return lines


def print_softer_limit() -> None:
    first, *rest = softer_limit_lines()
    print(f"\n  {first}")
    for line in rest:
        print(f"    {line}")


if __name__ == "__main__":
    raise SystemExit(main())
