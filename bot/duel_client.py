"""The Double Edge bot as a websocket client (design §I.4.2, INTERFACES.md §5-6).

It joins like any player, with "bot": true, so the server can tell it apart only for the
bot clock charge (R6). For each game it sends a secret from `choose_secret`. On every
`turn` with to_move == its name, it sends `next_move(my_secret, history)`. It builds the
DuelHistory from `guessed` messages: (word, patterns[me], patterns[opponent]).

It reads its own secret only from `secret_set` (falling back to the word it sent). It never
reads the opponent's secret: that arrives only in `game_over`, which it just records.

Power-ups (R7): the careful bot may Smoke, once per game (`DuelBot.next_action`). Its own
smoked guesses go into the history with None as the pattern on its word, because the
opponent never saw it. The opponent's Smoke arrives as a None pattern on their word, and
their Probe and Swap change nothing the bot knows (a swap keeps every shown color true).

In bot mode, game/duel_server.py starts it in the same process:

    asyncio.create_task(run_duel_bot(url, name="bot", style="careful", seed=seed))

Standalone: python -m bot.duel_client --server ws://localhost:8765 [--style plain|careful]
            [--vocab scowl60|answers]

By default the bot plays with a person's vocabulary (vocab="scowl60", DECISIONS.md D7): it
treats every everyday English word (SCOWL 60 ∪ the answers) as a possible secret and guesses
only from them. vocab="answers" is the stronger bot that knows the exact answer list.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from dataclasses import dataclass, field
from typing import Any, Protocol

from bot.duel import STYLES, DuelPlayer
from bot.wordlists import VOCABS

log = logging.getLogger(__name__)


class DuelRefused(RuntimeError):
    """The server sent an error (duel full, name taken, ...)."""


class _Socket(Protocol):
    async def send(self, message: str) -> None: ...
    async def recv(self) -> Any: ...


@dataclass
class DuelGameRecord:
    game: int
    players: list[str]
    first: str
    secret: str | None = None  # the bot's own secret
    history: list[tuple[str, int | None, int | None]] = field(default_factory=list)
    smoked: bool = False  # the bot used its Smoke this game
    game_over: dict | None = None  # the server's message, as received


@dataclass
class DuelBotResult:
    player_id: str | None = None
    games: list[DuelGameRecord] = field(default_factory=list)
    match: dict[str, int] | None = None
    invalid: list[dict] = field(default_factory=list)  # should stay empty for a correct bot
    sent: list[dict] = field(default_factory=list)


class DuelBotClient:
    def __init__(self, bot: DuelPlayer, *, name: str = "bot", seed: int = 0,
                 power_ups: bool = True) -> None:
        self.bot = bot
        self.name = name
        self.seed = seed
        self.power_ups = power_ups and hasattr(bot, "next_action")

    def secret_seed(self, game: int) -> int:
        """Seed for game n's secret: different per game, fixed per (seed, game)."""
        return self.seed * 1000 + game

    async def play(self, url: str, result: DuelBotResult | None = None) -> DuelBotResult:
        from websockets.asyncio.client import connect

        async with connect(url) as ws:
            return await self.play_on(ws, result)

    async def play_on(self, ws: _Socket, result: DuelBotResult | None = None) -> DuelBotResult:
        """Run the protocol on an open socket (a real one, or a fake in tests) to `results`."""
        result = DuelBotResult() if result is None else result

        async def send(msg: dict) -> None:
            result.sent.append(msg)
            await ws.send(json.dumps(msg))

        await send({"type": "join", "name": self.name, "bot": True})
        chosen: str | None = None
        secret: str | None = None
        game: DuelGameRecord | None = None
        while True:
            msg = json.loads(await ws.recv())
            kind = msg.get("type")
            if kind == "joined":
                result.player_id = msg.get("player_id")
            elif kind == "choose_secret":
                chosen = self.bot.choose_secret(self.secret_seed(int(msg["game"])))
                secret = None
                await send({"type": "secret", "word": chosen})
            elif kind == "secret_set":
                secret = msg["word"]
                if game is not None:  # mid-game: a swap
                    game.secret = secret
            elif kind == "start":
                game = DuelGameRecord(int(msg["game"]), list(msg["players"]), msg["first"],
                                      secret if secret is not None else chosen)
                result.games.append(game)
            elif kind == "guessed":
                if game is None:
                    raise DuelRefused(f"'guessed' before 'start': {msg}")
                game.history.append(self._entry(game, msg))
            elif kind == "turn":
                if game is not None and msg.get("to_move") == self.name:
                    if self.power_ups:
                        move, smoke = await asyncio.to_thread(
                            self.bot.next_action, game.secret, tuple(game.history),
                            not game.smoked)
                    else:
                        move, smoke = await asyncio.to_thread(
                            self.bot.next_move, game.secret, tuple(game.history)), False
                    if smoke:
                        game.smoked = True
                        await send({"type": "smoke"})
                    await send({"type": "guess", "word": move})
            elif kind == "game_over":
                if game is not None:
                    game.game_over = msg
                game = None
            elif kind == "results":
                result.match = msg.get("match")
                return result
            elif kind == "invalid":
                log.warning("duel bot: rejected: %s", msg)
                result.invalid.append(msg)
            elif kind == "error":
                raise DuelRefused(msg.get("reason", "error"))
            # "left" and unknown types: nothing to do; game_over/results follow

    def _entry(self, game: DuelGameRecord, msg: dict) -> tuple[str, int | None, int | None]:
        opponent = next(p for p in game.players if p != self.name)
        pats = msg["patterns"]

        def pattern(owner: str) -> int | None:
            p = pats.get(owner)
            return None if p is None else int(p)

        mine = pattern(self.name)
        if msg.get("smoked") and msg.get("by") == self.name:
            mine = None  # our own smoked guess: the opponent never saw this pattern
        return (msg["word"], mine, pattern(opponent))


# ------------------------------------------------------------------ the server's entry point

DEFAULT_VOCAB = "scowl60"
_BOTS: dict[tuple[str, str], DuelPlayer] = {}  # one warmed-up bot per (style, vocab); stateless


def _build(style: str, vocab: str = DEFAULT_VOCAB) -> DuelPlayer:
    if (style, vocab) not in _BOTS:
        from bot.factory import BotSpec, make_bot

        pool = "all" if vocab == "answers" else "vocab"
        bot = make_bot(BotSpec(kind="duel", leak_weight=STYLES[style], vocab=vocab, pool=pool))
        bot.next_move(bot.choose_secret(0), [])  # warm up: the opening gains, ~1 s
        _BOTS[style, vocab] = bot
    return _BOTS[style, vocab]


async def run_duel_bot(url: str, *, name: str = "bot", style: str = "careful",
                       seed: int = 0, vocab: str = DEFAULT_VOCAB) -> None:
    """Join the duel server at `url` as a bot and play until `results` (INTERFACES.md §5)."""
    if style not in STYLES:
        raise ValueError(f"unknown style {style!r}; choose from {sorted(STYLES)}")
    if vocab not in VOCABS:
        raise ValueError(f"unknown vocab {vocab!r}; choose from {list(VOCABS)}")
    bot = await asyncio.to_thread(_build, style, vocab)
    await DuelBotClient(bot, name=name, seed=seed).play(url)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bot.duel_client")
    ap.add_argument("--server", default="ws://localhost:8765")
    ap.add_argument("--name", default="bot")
    ap.add_argument("--style", choices=sorted(STYLES), default="careful")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--vocab", choices=list(VOCABS), default=DEFAULT_VOCAB,
                    help="scowl60: a person's vocabulary (default); answers: knows the answer list")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        asyncio.run(run_duel_bot(args.server, name=args.name, style=args.style, seed=args.seed,
                                 vocab=args.vocab))
    except (OSError, DuelRefused) as e:
        print(f"duel bot: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
