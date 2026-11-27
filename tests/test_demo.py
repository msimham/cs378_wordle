"""The four demo claims, as tests (run by pytest and ./check.sh)."""

from __future__ import annotations

import asyncio
import subprocess
import sys

import pytest
from websockets.asyncio.server import serve

from bot.client import BotClient
from checks.selby_replay import TREE, parse, replay
from demo import catch_bug, race
from demo.common import bot, words_and_table
from game import rules
from game.server import RaceServer
from tests.conftest import ROOT
from tests.harness import Client


def test_working_path_real_race_has_a_result():
    res = asyncio.run(race.run_race("axion"))
    for r in res.values():
        assert r.history[-1][1] == rules.WIN
    assert [g for g, _ in res["bot"].history] == ["soare", "cloot", "annoy", "axion"]
    places = {r["name"]: r["place"] for r in res["bot"].ranking}
    assert places == {"alice": 1, "bot": 1}  # 4 guesses each: a draw


def test_check_catches_wrong_feedback():
    words, _ = words_and_table()
    paths = parse(TREE.read_text().splitlines())
    assert replay(paths, rules.feedback, words.answers).ok
    report = replay(paths, catch_bug.buggy_feedback, words.answers)
    assert not report.ok and len(report.mismatches) == 93


def test_cannot_handle_secret_outside_answer_list():
    assert "qajaq" in rules.LEGAL and "qajaq" not in rules.ANSWERS
    history = []
    with pytest.raises(ValueError, match="no answer is consistent"):
        for _ in range(6):
            g = bot("all").next_guess(history)
            history.append((g, rules.feedback(g, "qajaq")))


def test_in_a_race_the_bot_gives_up_and_others_finish():
    async def run():
        server = RaceServer("qajaq", n_players=2)
        async with serve(server.handler, "localhost", 0) as s:
            url = f"ws://localhost:{s.sockets[0].getsockname()[1]}"
            bot_task = asyncio.create_task(BotClient(bot("all")).play(url))
            await asyncio.sleep(0.05)
            alice = await Client.join(url, "alice")
            await alice.wait_for("start")
            bot_res = await asyncio.wait_for(bot_task, 10)  # bot plays until stuck, then leaves
            assert (await alice.wait_for("left"))["name"] == "bot"
            assert (await alice.guess("qajaq"))["pattern"] == rules.WIN
            results = await alice.wait_for("results")
        assert bot_res.gave_up and "no answer is consistent" in bot_res.gave_up
        rows = {r["name"]: r for r in results["ranking"]}
        assert rows["alice"]["place"] == 1 and rows["alice"]["solved"]
        assert rows["bot"]["dropped"] and not rows["bot"]["solved"]

    asyncio.run(run())


@pytest.mark.parametrize("script", ["demo.race", "demo.catch_bug", "demo.cannot_handle"])
def test_demo_scripts_run(script):
    out = subprocess.run([sys.executable, "-m", script], cwd=ROOT, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "DEMO" in out.stdout
