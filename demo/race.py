"""Demo 1: one working path with a visible result.

Starts the real race server on localhost:8765 with the bot in it, then opens the game's
terminal UI so you race the bot on the same hidden word. After the race it prints the
bot's board and the server's final ranking.

    python -m demo.race                 # secret from seed 1124
    python -m demo.race --secret watch
    python -m demo.race --players 3     # a friend joins from another terminal
    python -m demo.race --scripted      # no live game: a scripted player stands in for you
"""

from __future__ import annotations

import argparse
import asyncio

from websockets.asyncio.server import serve

from bot.client import BotClient
from demo.common import banner, board, bot
from demo.live import add_live_args, play_live
from game import rules
from game.server import RaceServer


async def run_race(secret: str) -> dict:
    server = RaceServer(secret, n_players=2)
    async with serve(server.handler, "localhost", 0) as ws_server:
        url = f"ws://localhost:{ws_server.sockets[0].getsockname()[1]}"
        print(f"  race server on {url}   secret = {secret.upper()} (hidden from players)")
        # "alice" stands in for a human: she guesses a random still-possible word each turn
        alice = BotClient(bot(kind="random", seed=7), name="alice", announce_bot=False)
        greedy = BotClient(bot("all"), hard_bot=bot("candidates"), name="bot")
        a, b = await asyncio.gather(alice.play(url), greedy.play(url))
    return {"alice": a, "bot": b}


def scripted_guesses(secret: str) -> list[str]:
    """What "alice" (the scripted stand-in for you) guesses: a random still-possible word
    each turn, the same every run."""
    alice, history = bot(kind="random", seed=7), []
    while not history or history[-1][1] != rules.WIN:
        guess = alice.next_guess(history)
        history.append((guess, rules.feedback(guess, secret)))
    return [g for g, _ in history]


def live_config(secret: str) -> dict:
    """Demo 1's live race: what the browser shows, and the guesses the showcase plays."""
    return {"secret": secret, "title": "Demo 1: a real race on localhost", "feedback": None,
            "intro": ["The bot joins over websockets like any player, and you race it.",
                      "Fewest guesses wins. The bot is fast, so it'll be waiting for you."],
            "page": {}, "autoplay": scripted_guesses(secret)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m demo.race")
    ap.add_argument("--secret", default=None)
    ap.add_argument("--seed", type=int, default=1124)
    add_live_args(ap)
    args = ap.parse_args(argv)
    secret = args.secret or rules.pick_secret(args.seed)
    if secret not in rules.ANSWERS:
        ap.error(f"{secret!r} is not one of the 2,315 answers (see python -m demo.cannot_handle)")

    if not args.scripted:
        banner("DEMO 1: a real race on localhost: you vs. the bot")
        cfg = live_config(secret)
        live = play_live(cfg["secret"], name=args.name, players=args.players, host=args.host,
                         port=args.port, web=args.web, show_bot=args.show_bot,
                         title=cfg["title"], intro=cfg["intro"])
        return 0 if live else 1

    banner("DEMO 1: a real race: bot vs. a scripted player, over websockets")
    bot()  # warm up (table load + opener) before the race starts
    res = asyncio.run(run_race(secret))
    for name, r in res.items():
        print(f"\n  {name}:")
        print(board(r.history))
    print("\n  Server's final ranking (fewest guesses wins; equal guesses = draw):")
    for r in res["bot"].ranking:
        status = f"solved in {r['guesses']}" if r["solved"] else "did not solve"
        print(f"    place {r['place']}  {r['name']:<6} {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
