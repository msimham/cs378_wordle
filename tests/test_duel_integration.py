"""DuelBot against DuelBot through the real game/duel_server.py, to `results` (design §I.6).

Skipped until Tony's server is merged (design §I.13.3). It is written against INTERFACES.md
§5-6: `DuelServer(seed, *, opponent, bot_style, games, max_guesses, clock_seconds,
bot_move_seconds, clock, start_bot)`, served through `DuelServer.handler`, and in bot mode
calling `start_bot` with the URL of the port the human connected to.

Every player here is a bot, so the clocks are charged a fixed bot_move_seconds and no game
depends on real time. The default 15 s fits 7 guesses into the 120 s clock.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest

duel_server = pytest.importorskip(
    "game.duel_server", reason="game/duel_server.py (Tony's half) is not merged yet")

from websockets.asyncio.server import serve  # noqa: E402

from bot.duel import STYLES  # noqa: E402
from bot.duel_client import DuelBotClient, run_duel_bot  # noqa: E402
from bot.factory import BotSpec, make_bot  # noqa: E402
from bot.patterns import feedback_b  # noqa: E402
from checks.ref_duel import Attempt, DuelSpec, RefDuel  # noqa: E402

pytestmark = pytest.mark.integration

BOT_MOVE_SECONDS = 15  # the spec default
TIMEOUT = 60
BOT_NAMES = {"plain", "careful", "mahitha"}  # the server ignores a client's bot:true; these get bot clocks


@asynccontextmanager
async def duel_server_at(seed, **kwargs):
    srv = duel_server.DuelServer(seed, bot_move_seconds=BOT_MOVE_SECONDS,
                                  bot_names=BOT_NAMES, **kwargs)
    async with serve(srv.handler, "localhost", 0) as server:
        yield f"ws://localhost:{server.sockets[0].getsockname()[1]}"


@pytest.fixture(scope="module")
def duel_bot(words, table):
    cache = {}

    def get(leak_weight):
        if leak_weight not in cache:
            cache[leak_weight] = make_bot(BotSpec(kind="duel", leak_weight=leak_weight),
                                          words, table)
        return cache[leak_weight]

    return get


def check_against_reference(res, me, words, table):
    """Each game: patterns match the revealed secrets; outcome and score match the reference."""
    for g in res.games:
        assert g.game_over is not None, f"game {g.game} never ended"
        secrets = g.game_over["secrets"]
        other = next(p for p in g.players if p != me)
        assert g.secret == secrets[me]
        for word, mine, theirs in g.history:  # None: smoked, so not shown
            assert mine in (None, feedback_b(word, secrets[me]))
            assert theirs in (None, feedback_b(word, secrets[other]))
        spec = DuelSpec({p: secrets[p] for p in g.players}, g.first, 7, 120.0,
                        tuple(g.players), BOT_MOVE_SECONDS)
        ref = RefDuel(spec, words, table.matrix)
        mover = g.first
        for i, (word, mine, theirs) in enumerate(g.history):
            # In my own view a missing pattern on my word means I smoked; on theirs, they did.
            if (mine is None and mover == me) or (theirs is None and mover != me):
                ref.attempt(Attempt(mover, "", float(i + 1), "smoke"))
            ref.attempt(Attempt(mover, word, float(i + 1)))
            mover = next(p for p in g.players if p != mover)
        assert ref.over
        assert g.game_over["outcome"] == {"winner": ref.winner, "reason": ref.reason}
        assert g.game_over["score"] == ref.score()
    assert res.match == {p: sum(g.game_over["score"][p]["total"] for g in res.games)
                         for p in res.games[0].players}


def test_plain_against_careful_through_the_real_server(duel_bot, words, table):
    async def run():
        async with duel_server_at(7, opponent="friend", games=2) as url:
            plain = DuelBotClient(duel_bot(0.0), name="plain", seed=1)
            careful = DuelBotClient(duel_bot(STYLES["careful"]), name="careful", seed=2)
            a = asyncio.create_task(plain.play(url))
            await asyncio.sleep(0.05)  # join order: plain is players[0]
            b = asyncio.create_task(careful.play(url))
            return await asyncio.wait_for(asyncio.gather(a, b), TIMEOUT)

    first = asyncio.run(run())
    for res, me in zip(first, ("plain", "careful")):
        assert res.invalid == [] and res.match is not None and len(res.games) == 2
        check_against_reference(res, me, words, table)
    p, c = first
    for gp, gc in zip(p.games, c.games):  # both saw the same game, from their own side
        assert gp.history == [(w, theirs, mine) for w, mine, theirs in gc.history]
    assert [g.first for g in p.games] == ["plain", "careful"]  # first move alternates
    assert any(g.smoked for g in c.games)  # careful smokes at least once
    assert not any(g.smoked for g in p.games)  # plain (λ = 0) never does
    # Same seeds, same moves.
    again = asyncio.run(run())
    assert [g.history for g in again[0].games] == [g.history for g in p.games]


def test_bot_mode_server_starts_run_duel_bot(duel_bot, words, table):
    async def run():
        async with duel_server_at(3, opponent="bot", bot_style="plain", games=1,
                                  start_bot=run_duel_bot) as url:
            me = DuelBotClient(duel_bot(1.0), name="mahitha", seed=5)
            return await asyncio.wait_for(me.play(url), TIMEOUT)

    res = asyncio.run(run())
    assert res.invalid == [] and res.match is not None
    assert "bot" in res.games[0].players
    check_against_reference(res, "mahitha", words, table)
