"""The bot against the real race server (design §9.5), using Tony's harness."""

from __future__ import annotations

import asyncio
import json
import random
import time
from pathlib import Path

import pytest

from bot.client import BotClient
from game import rules
from tests.harness import Client, race_server

pytestmark = pytest.mark.integration

RESULTS = Path(__file__).resolve().parent.parent / "results"


@pytest.fixture(scope="module")
def offline():
    """The committed offline benchmark: answer -> the bot's guesses."""
    games = json.loads((RESULTS / "greedy_all_entropy.json").read_text())["results"]["games"]
    return {g["answer"]: g["guesses"] for g in games}


def secrets(n, seed=2026):
    return random.Random(seed).sample(rules.ANSWERS, n)


async def _solo(bot_client, secret, **kw):
    async with race_server(secret=secret, players=1, **kw) as url:
        return await asyncio.wait_for(bot_client.play(url), 10)


def test_bot_through_server_matches_offline_benchmark(bots, offline):
    """Same guesses through the server as offline: proves the server's feedback, the message
    format, BotClient, and that the bot never used the secret."""
    client = BotClient(bots("all"), hard_bot=bots("candidates"))

    async def run():
        for secret in secrets(20):
            res = await _solo(client, secret)
            assert [g for g, _ in res.history] == offline[secret], secret
            assert res.history[-1][1] == rules.WIN and not res.rejected
            assert res.ranking[0]["name"] == "bot" and res.ranking[0]["solved"]

    asyncio.run(run())


def test_bot_and_human_with_equal_guesses_draw(bots, offline):
    secret = "watch"
    n = len(offline[secret])  # bot's guess count for this word
    misses = [w for w in ("pious", "audio", "sound", "slate", "eerie") if w != secret][: n - 1]

    async def run():
        async with race_server(secret=secret, players=2) as url:
            bot_task = asyncio.create_task(BotClient(bots("all")).play(url))
            await asyncio.sleep(0.05)
            alice = await Client.join(url, "alice")
            await alice.wait_for("start")
            for w in misses:
                assert (await alice.guess(w))["type"] == "feedback"
            assert (await alice.guess(secret))["pattern"] == rules.WIN
            results = await alice.wait_for("results")
            bot_res = await asyncio.wait_for(bot_task, 5)
        places = {r["name"]: r["place"] for r in results["ranking"]}
        assert places == {"alice": 1, "bot": 1}  # equal guesses: a draw, bot's speed ignored
        assert bot_res.ranking == results["ranking"]

    asyncio.run(run())


def test_bot_finishes_when_human_disconnects(bots, offline):
    secret = secrets(1, seed=7)[0]

    async def run():
        async with race_server(secret=secret, players=2) as url:
            bot_task = asyncio.create_task(BotClient(bots("all")).play(url))
            await asyncio.sleep(0.05)
            bob = await Client.join(url, "bob")
            await bob.wait_for("start")
            await bob.guess("slate")
            bob.cut_network()
            res = await asyncio.wait_for(bot_task, 5)
        assert [g for g, _ in res.history] == offline[secret]
        bob_row = next(r for r in res.ranking if r["name"] == "bob")
        assert bob_row["dropped"] and not bob_row["solved"]

    asyncio.run(run())


def test_hard_mode_bot_is_never_rejected(bots):
    client = BotClient(bots("all"), hard_bot=bots("candidates"))

    async def run():
        for secret in secrets(15, seed=11):
            res = await _solo(client, secret, hard=True)
            assert not res.rejected, (secret, res.rejected)
            assert len(res.history) <= rules.MAX_GUESSES

    asyncio.run(run())


def test_client_feedback_mode_gives_same_guesses(bots, offline):
    client = BotClient(bots("all"))

    async def run():
        for secret in secrets(5, seed=3):
            res = await _solo(client, secret, feedback="client")
            assert [g for g, _ in res.history] == offline[secret]

    asyncio.run(run())


def test_bot_thinking_does_not_stall_the_server(bots):
    """The server and the bot share this event loop; the bot thinks in a worker thread."""
    client = BotClient(bots("all", memo=False))

    async def run():
        gaps, done = [], False

        async def heartbeat():
            last = time.perf_counter()
            while not done:
                await asyncio.sleep(0.005)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now

        hb = asyncio.create_task(heartbeat())
        for secret in secrets(5, seed=5):
            await _solo(client, secret)
        done = True
        await hb
        return max(gaps)

    assert asyncio.run(run()) < 0.1
