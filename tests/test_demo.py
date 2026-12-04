"""The four demo claims, as tests (run by pytest and ./check.sh)."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import threading

import pytest
from websockets.asyncio.server import serve

from bot.client import BotClient
from bot.patterns import decode
from checks.mutants import MUTANTS
from checks.selby_replay import TREE, parse, replay
from demo import catch_bug, race
from demo.common import bot, words_and_table
from demo.live import LiveRace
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
    # The injected bug is mutant M2, and it tells a player something false: both A's of
    # SCAPA are yellow, as if MACHO had two A's.
    assert all(catch_bug.buggy_feedback(g, a) == MUTANTS["M2 yellow supply never used up"](g, a)
               for g in words.guesses[::50] for a in words.answers[::25])
    assert decode(catch_bug.buggy_feedback("scapa", "macho")) == "-YY-Y"
    assert decode(rules.feedback("scapa", "macho")) == "-YY--"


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


def _join_live(live: LiveRace, name: str, *guesses: str) -> tuple[list[dict], dict]:
    """A websocket client standing in for the person at the TUI."""
    async def run():
        me = await Client.join(live.url, name)
        await me.wait_for("start")
        try:
            replies = [await me.guess(g) for g in guesses]
            return replies, await me.wait_for("results")
        finally:
            await me.ws.close()
    return asyncio.run(run())


def test_live_race_on_localhost_hosts_the_bot():
    live = LiveRace("axion", host="127.0.0.1", port=0)
    live.start()
    replies, results = _join_live(live, "you", "crane", "axion")
    assert live.wait(10)
    assert replies[-1]["pattern"] == rules.WIN
    assert [g for g, _ in live.bot_result.history] == ["soare", "cloot", "annoy", "axion"]
    assert {r["name"]: r["place"] for r in live.ranking()} == {"you": 1, "bot": 2}
    assert results["ranking"] == live.ranking()


def test_live_race_a_friend_can_join_from_another_terminal():
    live = LiveRace("axion", players=3, host="127.0.0.1", port=0)
    live.start()

    async def run():
        async def player(name, word):
            me = await Client.join(live.url, name)
            try:
                await me.wait_for("start")
                await me.guess(word)
                return await me.wait_for("results")
            finally:
                await me.ws.close()
        return await asyncio.gather(player("you", "axion"), player("bob", "axion"))

    asyncio.run(run())
    assert live.wait(10)
    assert {r["name"]: r["place"] for r in live.ranking()} == {"you": 1, "bob": 1, "bot": 3}


def test_live_race_with_the_injected_bug_shows_wrong_colors():
    live = LiveRace("macho", host="127.0.0.1", port=0, feedback=catch_bug.buggy_feedback)
    live.start()
    replies, _ = _join_live(live, "you", "scapa", "macho")
    assert live.wait(10)
    assert replies[0]["pattern"] == catch_bug.buggy_feedback("scapa", "macho")
    assert replies[0]["pattern"] != rules.feedback("scapa", "macho")  # restored after the race


def test_live_race_serves_the_browser_client_on_the_same_port():
    import urllib.error
    import urllib.request

    live = LiveRace("axion", host="127.0.0.1", port=0)
    live.start()
    with urllib.request.urlopen(live.web_url + "/?name=you", timeout=5) as page:
        assert page.headers["Content-Type"].startswith("text/html")
        html = page.read().decode()
    assert "new WebSocket(`ws://${location.host}`)" in html
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(live.web_url + "/nope", timeout=5)
    assert e.value.code == 404
    e.value.close()
    replies, _ = _join_live(live, "you", "axion")  # websocket play on the same port
    assert live.wait(10) and replies[0]["pattern"] == rules.WIN


def _bot_view_during_and_after(secret, my_words, bot_guesses, **kw):
    """/bot.json fetched mid-race (the bot has played, you haven't) and after the race."""
    import json
    import urllib.request

    live = LiveRace(secret, host="127.0.0.1", port=0, linger=2, **kw)
    live.start()

    def bot_view():
        with urllib.request.urlopen(live.web_url + "/bot.json", timeout=5) as r:
            return json.load(r)

    async def run():
        me = await Client.join(live.url, "you")
        try:
            await me.wait_for("start")
            for _ in range(100):  # the bot finishes in milliseconds; you haven't guessed yet
                if len(live.bot_live.history) == bot_guesses:
                    break
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.1)  # let a give-up be recorded too
            during = await asyncio.to_thread(bot_view)
            for w in my_words:
                await me.guess(w)
            await me.wait_for("results")
            return during, await asyncio.to_thread(bot_view)  # served for `linger` seconds
        finally:
            await me.ws.close()

    during, after = asyncio.run(run())
    assert live.wait(10)
    return during, after


def test_browser_cannot_read_the_secret_from_the_bot_during_the_race():
    """Regression (commit 08788c9): /bot.json used to serve the bot's colors live. The bot is
    deterministic, so replaying it on those colors gives its words, and its last word is the
    secret: a player could win in 1 guess. Mid-race the server must give neither."""
    import json

    words = ["soare", "cloot", "annoy", "axion"]
    during, after = _bot_view_during_and_after("axion", ["axion"], 4)
    assert not during["visible"]
    assert "patterns" not in during and "history" not in during
    codes = [rules.feedback(w, "axion") for w in words]
    text = json.dumps(during)
    assert not any(w in text for w in words) and str(codes)[1:-1] not in text
    assert after["visible"] and [list(h) for h in after["history"]] == [list(h) for h in zip(words, codes)]


def test_browser_cannot_read_the_bots_words_when_it_gives_up():
    """The bot's give-up error lists its whole history; mid-race only the reason is served."""
    import json

    words = ["soare", "clint", "midgy", "kappa"]
    during, after = _bot_view_during_and_after("qajaq", ["qajaq"], 4)
    assert during["gave_up"] == "no answer is consistent with this history"
    assert not any(w in json.dumps(during) for w in words) and "history" not in during
    assert [w for w, _ in after["history"]] == words


def test_show_bot_is_the_only_way_to_see_the_bot_live():
    during, _ = _bot_view_during_and_after("axion", ["axion"], 4, show_bot=True)
    assert during["visible"] and [w for w, _ in during["history"]] == ["soare", "cloot", "annoy", "axion"]


def test_browser_gets_the_demo_page_info():
    import json
    import urllib.request

    page = {"title": "Demo 2", "intro": ["guess SCAPA"], "check_secret": "macho", "outro": ["x"]}
    live = LiveRace("macho", host="127.0.0.1", port=0, feedback=catch_bug.buggy_feedback, page=page)
    live.start()
    with urllib.request.urlopen(live.web_url + "/demo.json", timeout=5) as r:
        assert json.load(r) == page
    live.stop()
    plain = LiveRace("axion", host="127.0.0.1", port=0)
    plain.start()
    with urllib.request.urlopen(plain.web_url + "/demo.json", timeout=5) as r:
        assert json.load(r) == {}  # no secret leaks for a plain race
    plain.stop()


def test_demo3_page_explains_the_forfeit():
    from demo import cannot_handle
    lines = cannot_handle.softer_limit_lines()
    assert "8020" in lines[0] and lines[1].startswith("WAVER: bot 6 guesses")


def test_live_race_reports_a_busy_port():
    first = LiveRace("axion", host="127.0.0.1", port=0)
    first.start()
    with pytest.raises(OSError, match="could not start"):
        LiveRace("axion", host="127.0.0.1", port=first.port).start()
    first.stop()


@pytest.mark.parametrize("script", ["demo.race", "demo.catch_bug", "demo.cannot_handle"])
def test_demo_scripts_run(script):
    out = subprocess.run([sys.executable, "-m", script, "--scripted"], cwd=ROOT, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "DEMO" in out.stdout


def _showcase():
    from demo.showcase import Showcase

    show = Showcase("127.0.0.1", 0)
    show.serve()
    threading.Thread(target=show.http.serve_forever, daemon=True).start()
    return show


def _open_demo(show, n):
    import json
    import urllib.request

    with urllib.request.urlopen(f"{show.url}/duel/demo/{n}", timeout=30) as r:
        url = json.load(r)["url"]
    assert url.endswith(f"&auto=1&demo={n}")
    return f"ws://127.0.0.1:{show.current.port}"


async def _play_as_page(ws_url, secret, guesses):
    """Join and play `guesses` in order, as the demo page would (no power-ups needed here).
    Returns every message received, until game_over or the bot leaves."""
    import asyncio
    import json

    from websockets.asyncio.client import connect

    got = []
    async with connect(ws_url) as ws:
        await ws.send(json.dumps({"type": "join", "name": "you", "bot": False}))
        words = iter(guesses)
        while True:
            m = json.loads(await asyncio.wait_for(ws.recv(), 60))
            got.append(m)
            if m["type"] == "choose_secret":
                await ws.send(json.dumps({"type": "secret", "word": secret}))
            elif m["type"] == "turn" and m["to_move"] == "you":
                await ws.send(json.dumps({"type": "guess", "word": next(words)}))
            elif m["type"] in ("game_over", "left"):
                return got


def test_showcase_demo_2_server_colors_with_the_bug_and_puts_the_rules_back():
    """Demo 2: the duel server colors with catch_bug's injected bug (the page's check catches
    SCAPA on MACHO), the bot's colors stop making sense and it leaves, and stopping the demo
    puts game.rules.feedback back."""
    import asyncio

    show = _showcase()
    try:
        ws = _open_demo(show, 2)
        got = asyncio.run(_play_as_page(ws, "macho", ["scapa", "plier", "champ", "dying", "round"]))
        scapa = next(m for m in got if m["type"] == "guessed" and m["word"] == "scapa")
        assert scapa["patterns"]["you"] == catch_bug.buggy_feedback("scapa", "macho")
        right = 0 * 81 + 1 * 27 + 1 * 9 + 0 * 3 + 0  # -YY--: MACHO has one A, so only one is yellow
        assert scapa["patterns"]["you"] != right
        assert got[-1]["type"] in ("left", "game_over")
        if got[-1]["type"] == "game_over":
            assert got[-1]["outcome"] == {"winner": "you", "reason": "forfeit"}
    finally:
        show.close()
    assert rules.feedback("scapa", "macho") != catch_bug.buggy_feedback("scapa", "macho")


def test_showcase_demo_3_accepts_qajaq_and_the_bot_gives_up():
    """Demo 3: for this demo only, a legal non-answer is a valid secret; the bot (which knows
    only its vocabulary) runs out of words that fit, and leaves."""
    import asyncio

    show = _showcase()
    try:
        ws = _open_demo(show, 3)
        got = asyncio.run(_play_as_page(ws, "qajaq", ["slate", "round", "croup", "pluck",
                                                       "dying", "fjord", "whomp"]))
        assert {"type": "secret_set", "word": "qajaq"} in got
        assert not any(m["type"] == "invalid" for m in got)
        end = got[-1]
        assert end["type"] == "left" or end["outcome"] == {"winner": "you", "reason": "forfeit"}
    finally:
        show.close()


def test_normal_duels_still_require_an_answer_as_the_secret():
    from game.duel_server import DuelServer

    assert DuelServer(0).any_legal_secret is False
    assert "qajaq" not in rules.ANSWERS and rules.check_guess("qajaq", [], False) is None


@pytest.mark.parametrize("mode", ["bot", "friend", "demo/1"])
def test_showcase_double_edge_buttons_start_the_real_duel_server(mode, words, table):
    """python -m demo.showcase: a Double Edge button starts game/duel_server.py on a free port
    (bot mode starts the DuelBot), the link serves the duel page, and a match plays to the end."""
    import asyncio
    import json
    import urllib.request

    from bot.duel_client import DuelBotClient
    from bot.factory import BotSpec, make_bot
    from demo.showcase import DUEL_GAMES, Showcase

    show = Showcase("127.0.0.1", 0)
    show.serve()
    threading.Thread(target=show.http.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(show.url, timeout=5) as r:
            hub = r.read().decode()
        assert 'data-play="bot"' in hub and 'data-play="friend"' in hub
        assert all(f'data-demo="{n}"' in hub for n in (1, 2, 3)) and "data-race" not in hub
        with urllib.request.urlopen(f"{show.url}/duel/{mode}", timeout=30) as r:
            url = json.load(r)["url"]
        live = show.current
        # host of the hub link; demo 4 asks the page to play itself, one game against the bot
        auto = "&auto=1&demo=1" if mode == "demo/1" else ""
        assert url == f"http://localhost:{live.port}/duel?hub={show.url}{auto}"
        with urllib.request.urlopen(url, timeout=5) as r:
            assert "DOUBLE EDGE" in r.read().decode()

        player = make_bot(BotSpec(kind="duel", leak_weight=1.0), words, table)
        ws = f"ws://127.0.0.1:{live.port}"

        async def play():
            me = DuelBotClient(player, name="you", seed=5)
            if mode in ("bot", "demo/1"):
                return [await asyncio.wait_for(me.play(ws), 60)]
            friend = DuelBotClient(player, name="friend", seed=6)
            a = asyncio.create_task(me.play(ws))
            await asyncio.sleep(0.05)
            return await asyncio.wait_for(asyncio.gather(a, friend.play(ws)), 60)

        for res in asyncio.run(play()):
            assert res.invalid == [] and res.match is not None
            assert len(res.games) == (1 if mode == "demo/1" else DUEL_GAMES)
            if mode in ("bot", "demo/1"):
                assert "bot" in res.games[0].players
    finally:
        show.close()


def test_showcase_second_play_vs_friend_joins_the_waiting_game():
    """Two people each clicking Play vs friend land in the same game: the second click must
    not replace (and so kick out of) a friend game that is still waiting for its second player."""
    import asyncio
    import json

    from websockets.asyncio.client import connect

    show = _showcase()
    try:
        first = show.start_duel("friend")

        async def both_join():
            async with connect(f"ws://127.0.0.1:{first.port}") as a:
                await a.send(json.dumps({"type": "join", "name": "tony"}))
                assert json.loads(await a.recv())["type"] == "joined"
                second = show.start_duel("friend")  # the friend clicks Play vs friend
                assert second is first
                async with connect(f"ws://127.0.0.1:{second.port}") as b:
                    await b.send(json.dumps({"type": "join", "name": "friend"}))
                    assert json.loads(await b.recv())["type"] == "joined"
                    assert json.loads(await a.recv())["type"] == "choose_secret"

        asyncio.run(both_join())
        third = show.start_duel("friend")  # the game is full now: a new one starts
        assert third is not first
    finally:
        show.close()
