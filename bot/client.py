"""BotClient: the bot joins a race over websockets, exactly like a human player.

Protocol (INTERFACES.md): send {"type": "join", "name": ..., "bot": true}; after "start",
send a guess, wait for its "feedback", think, send the next one; stop at a solve, at the
last allowed guess, or when "results" arrives.

The bot uses only its own (guess, pattern) history. It never reads the secret, with one
exception that every client shares: in the server's client-feedback mode ("feedback":
"client"), patterns are not sent, so each client colors its own guess with
rules.feedback(guess, secret), as the human client does.

Hard mode: candidates-pool bots only ever guess words consistent with every pattern so far,
which always satisfy the hard-mode rule, so a hard race uses `hard_bot`.

    python -m bot.client --server ws://localhost:8765 [--name bot] [--pool all]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from dataclasses import dataclass, field

from websockets.asyncio.client import connect

from bot.async_adapter import next_guess_async
from bot.types import SOLVED, Player

log = logging.getLogger(__name__)


class RaceRefused(RuntimeError):
    """The server sent an error (race full, name taken, ...)."""


@dataclass
class BotRaceResult:
    history: list[tuple[str, int]] = field(default_factory=list)
    ranking: list[dict] | None = None
    secret: str | None = None
    rejected: list[dict] = field(default_factory=list)  # "invalid" replies to our guesses
    gave_up: str | None = None  # why the bot stopped guessing early, if it did


class BotClient:
    def __init__(self, bot: Player, *, hard_bot: Player | None = None, name: str = "bot",
                 announce_bot: bool = True) -> None:
        self.bot = bot
        self.hard_bot = hard_bot
        self.name = name
        self.announce_bot = announce_bot  # False only for scripted stand-ins for humans (demos)

    async def play(self, url: str, result: BotRaceResult | None = None) -> BotRaceResult:
        """Play one race. Pass `result` to watch the history fill in while the race runs."""
        result = BotRaceResult() if result is None else result
        async with connect(url) as ws:
            await ws.send(json.dumps({"type": "join", "name": self.name, "bot": self.announce_bot}))
            joined = await self._expect(ws, "joined")
            max_guesses = joined["max_guesses"]
            player = self.bot
            if joined.get("hard"):
                if self.hard_bot is None:
                    raise RaceRefused("hard-mode race, but no hard_bot was given")
                player = self.hard_bot
            client_mode = joined.get("feedback") == "client"

            start = await self._expect(ws, "start")
            secret_for_coloring = start.get("secret") if client_mode else None

            done = False
            await self._send_guess(ws, player, result.history)
            async for raw in ws:
                msg = json.loads(raw)
                kind = msg.get("type")
                if kind == "feedback":
                    pattern = msg.get("pattern")
                    if pattern is None:  # client-feedback mode: color our own guess
                        from game import rules

                        pattern = rules.feedback(msg["guess"], secret_for_coloring)
                    result.history.append((msg["guess"], int(pattern)))
                    done = pattern == SOLVED or msg["guess_number"] >= max_guesses
                    if not done:
                        try:
                            await self._send_guess(ws, player, result.history)
                        except ValueError as e:
                            # No answer fits the colors: the secret is not one of the 2,315
                            # answers. Leave the race: the server drops the bot as a forfeit,
                            # so the race still ends when everyone else finishes.
                            log.warning("bot gives up: %s", e)
                            result.gave_up = str(e)
                            break
                elif kind == "invalid":
                    # Should not happen for a correct bot; stop rather than loop.
                    log.warning("guess rejected: %s", msg)
                    result.rejected.append(msg)
                elif kind == "results":
                    result.ranking = msg["ranking"]
                    result.secret = msg["secret"]
                    break
                elif kind == "error":
                    raise RaceRefused(msg.get("reason", "error"))
                # progress / left / deadline: nothing for the bot to do
        return result

    async def _send_guess(self, ws, player: Player, history: list[tuple[str, int]]) -> None:
        guess = await next_guess_async(player, history)
        await ws.send(json.dumps({"type": "guess", "word": guess}))

    @staticmethod
    async def _expect(ws, kind: str) -> dict:
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("type") == kind:
                return msg
            if msg.get("type") == "error":
                raise RaceRefused(msg.get("reason", "error"))


async def _main(args: argparse.Namespace) -> int:
    from bot.factory import BotSpec, make_bot

    # Warm up before joining: load the table and compute the openers off the event loop.
    bot = await asyncio.to_thread(make_bot, BotSpec(pool=args.pool))
    hard_bot = await asyncio.to_thread(make_bot, BotSpec(pool="candidates"))
    try:
        res = await BotClient(bot, hard_bot=hard_bot, name=args.name).play(args.server)
    except (OSError, RaceRefused) as e:
        print(f"bot: {e}", file=sys.stderr)
        return 1
    print(f"bot guesses: {' '.join(g for g, _ in res.history)}")
    if res.ranking is not None:
        print(f"word was {res.secret}; ranking: {res.ranking}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bot.client")
    ap.add_argument("--server", default="ws://localhost:8765")
    ap.add_argument("--name", default="bot")
    ap.add_argument("--pool", choices=["all", "candidates"], default="all")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    return asyncio.run(_main(ap.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
