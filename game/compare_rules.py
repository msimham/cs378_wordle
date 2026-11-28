"""Winner-rule comparison: fewest_guesses against first_to_solve (DECISIONS.md, D3).

    python -m game.compare_rules                      # the table, all 2,315 answers
    python -m game.compare_rules --human-seconds 1    # a faster opponent
    python -m game.compare_rules --live 25            # also time the real bot on the real server

Every answer is raced twice through the real Race class, once per rule: the bot against one
opponent. Nobody plays live. Each side's guesses are replayed from committed files, so the
result is the same on every run:

- the bot: results/greedy_all_entropy.json (its benchmark games)
- a perfect player: data/selby_salet_tree.txt (Selby's optimal strategy)
- a random player: results/random_seed0.json (a random still-possible word each turn)

The opponents stand in for people. Only the clock is made up: the bot sends a guess every
BOT_SECONDS and the opponent every --human-seconds.
"""

import argparse
import json
from pathlib import Path

from game.race import Race

ROOT = Path(__file__).resolve().parent.parent
RULES = ("fewest_guesses", "first_to_solve")
BOT_SECONDS = 0.05  # per guess; slower than the real bot ever was (see --live)


def _results(name: str) -> dict[str, list[str]]:
    games = json.loads((ROOT / "results" / name).read_text())["results"]["games"]
    return {g["answer"]: g["guesses"] for g in games}


def _selby() -> dict[str, list[str]]:
    """Selby's path for each answer. A line reuses the line above up to its indent."""
    paths, previous = {}, ""
    for line in (ROOT / "data" / "selby_salet_tree.txt").read_text().splitlines():
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        previous = previous[:indent] + line[indent:]
        words = previous.split()[0::2]
        paths[words[-1]] = words
    return paths


def bot_games() -> dict[str, list[str]]:
    return _results("greedy_all_entropy.json")


def opponents() -> dict[str, dict[str, list[str]]]:
    return {"perfect player (Selby)": _selby(),
            "random player (seed 0)": _results("random_seed0.json")}


def race_once(secret: str, rule: str, bot: list[str], opponent: list[str],
              human_seconds: float) -> str:
    """Who the server ranks first: "opponent", "bot" or "draw"."""
    race = Race(secret, ["opponent", "bot"], bots=["bot"], rule=rule)
    turns = [((i + 1) * BOT_SECONDS, "bot", w) for i, w in enumerate(bot)]
    turns += [((i + 1) * human_seconds, "opponent", w) for i, w in enumerate(opponent[:6])]
    for t, player, word in sorted(turns):
        race.guess(player, word, t)
    first = {s.player_id for s in race.ranking() if s.place == 1}
    return "draw" if len(first) == 2 else first.pop()


def compare(human_seconds: float = 5.0) -> list[dict]:
    """One row per opponent and rule, over every answer."""
    bot = bot_games()
    rows = []
    for name, games in opponents().items():
        for rule in RULES:
            row = {"name": name, "rule": rule, "opponent": 0, "draw": 0, "bot": 0,
                   "robbed": 0}
            for secret, bot_words in bot.items():
                theirs = games[secret]
                winner = race_once(secret, rule, bot_words, theirs, human_seconds)
                row[winner] += 1
                # "robbed": the opponent needed fewer guesses than the bot, and still lost
                if len(theirs) < len(bot_words) and winner == "bot":
                    row["robbed"] += 1
            rows.append(row)
    return rows


def table(rows: list[dict]) -> str:
    out = ["| opponent | rule | opponent wins | draws | bot wins | fewer guesses, still lost |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['name']} | {r['rule']} | {r['opponent']:,} | {r['draw']:,} "
                   f"| {r['bot']:,} | {r['robbed']:,} |")
    return "\n".join(out)


def live_bot_seconds(n: int) -> list[float]:
    """Seconds the real bot takes to solve, on the server's clock, for the first n answers:
    the real RaceServer, the real bot, real websockets."""
    import asyncio

    from websockets.asyncio.server import serve

    from bot.client import BotClient
    from bot.factory import BotSpec, make_bot
    from game.server import RaceServer

    player = make_bot(BotSpec())

    async def one(secret: str) -> float:
        server = RaceServer(secret, 1)
        async with serve(server.handler, "localhost", 0) as ws:
            port = ws.sockets[0].getsockname()[1]
            await BotClient(player).play(f"ws://localhost:{port}")
            await server.timer
        return server.race.ranking()[0].finish_time

    async def run() -> list[float]:
        return [await one(secret) for secret in list(bot_games())[:n]]

    return asyncio.run(run())


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m game.compare_rules")
    ap.add_argument("--human-seconds", type=float, default=5.0,
                    help="seconds the opponent takes per guess (default 5)")
    ap.add_argument("--live", type=int, default=0, metavar="N",
                    help="also time the real bot solving N races on the real server")
    args = ap.parse_args()
    print(f"bot: {BOT_SECONDS} s per guess; opponent: {args.human_seconds} s per guess; "
          f"{len(bot_games()):,} answers\n")
    print(table(compare(args.human_seconds)))
    if args.live:
        times = sorted(live_bot_seconds(args.live))
        print(f"\nreal bot, real server, {len(times)} races: whole solve took "
              f"min {times[0] * 1000:.1f} ms, median {times[len(times) // 2] * 1000:.1f} ms, "
              f"max {times[-1] * 1000:.1f} ms")


if __name__ == "__main__":
    main()
