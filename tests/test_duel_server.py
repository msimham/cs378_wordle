"""Double Edge websocket server (INTERFACES.md section 6, design I.2 / I.3.2), over real websockets.

The server's only time source is the injected `clock`, so every test freezes a fake clock and
sets it before each message it sends. Written from the contract, not from the server's code.
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from game import rules
from game.duel_server import DuelServer
from tests.conftest import ROOT

FIXTURE = ROOT / "tests" / "fixtures" / "duel_example.jsonl"
PAGE = ROOT / "demo" / "web" / "duel.html"
TIMEOUT = 3


class FakeClock:
    """Frozen until a test moves it. `base` is the clock reading at game start (t = 0)."""

    def __init__(self):
        self.now = 1000.0
        self.base = 1000.0

    def __call__(self):
        return self.now

    def start(self):
        self.base = self.now

    def at(self, t):
        self.now = self.base + t


class Player:
    def __init__(self, name, ws):
        self.name, self.ws = name, ws
        self.queue: asyncio.Queue = asyncio.Queue()
        self.log: list[dict] = []          # every message handed out by recv()
        self.reader = asyncio.create_task(self._read())

    @classmethod
    async def connect(cls, url, name):
        return cls(name, await connect(url))

    async def _read(self):
        try:
            async for raw in self.ws:
                await self.queue.put(json.loads(raw))
        except ConnectionClosed:
            pass
        finally:
            await self.queue.put(None)

    async def send(self, **msg):
        await self.ws.send(json.dumps(msg))

    async def recv(self, timeout=TIMEOUT):
        msg = await asyncio.wait_for(self.queue.get(), timeout)
        assert msg is not None, f"{self.name}: connection closed while expecting a message"
        self.log.append(msg)
        return msg

    async def until(self, type_):
        """Read messages up to and including the first of `type_`; return them all."""
        got = []
        while True:
            got.append(await self.recv())
            if got[-1]["type"] == type_:
                return got

    async def quiet(self, wait=0.3):
        """No further message arrives (a closed connection counts as quiet)."""
        try:
            msg = await asyncio.wait_for(self.queue.get(), wait)
        except asyncio.TimeoutError:
            return
        assert msg is None, f"{self.name}: unexpected message {msg}"

    async def closed(self):
        """Wait for the server to close this connection (messages still in flight are skipped)."""
        while (await asyncio.wait_for(self.queue.get(), TIMEOUT)) is not None:
            pass

    async def close(self):
        await self.ws.close()
        self.reader.cancel()


def run(coro, timeout=30):
    return asyncio.run(asyncio.wait_for(coro, timeout))


def make_server(clock, **kw):
    kw.setdefault("games", 1)
    return DuelServer(kw.pop("seed", 1), clock=clock, **kw)


async def join_both(url):
    alice = await Player.connect(url, "alice")
    await alice.send(type="join", name="alice", bot=False)
    assert (await alice.recv())["type"] == "joined"
    bob = await Player.connect(url, "bob")
    await bob.send(type="join", name="bob", bot=False)
    assert (await bob.recv())["type"] == "joined"
    return alice, bob


async def pick_secrets(clock, alice, bob, a_word, b_word):
    for p in (alice, bob):
        await p.until("choose_secret")
    await alice.send(type="secret", word=a_word)
    assert (await alice.recv()) == {"type": "secret_set", "word": a_word}
    clock.start()                          # the second secret starts the game
    await bob.send(type="secret", word=b_word)
    assert (await bob.recv()) == {"type": "secret_set", "word": b_word}
    for p in (alice, bob):
        await p.until("start")
        await p.until("turn")


async def guess(clock, player, word, t):
    clock.at(t)
    await player.send(type="guess", word=word)


async def both_see_guess(alice, bob, expect_game_over=False):
    out = []
    for p in (alice, bob):
        g = await p.until("guessed")
        out.append(g[-1])
        if not expect_game_over:
            await p.until("turn")
    return out


def read_fixture():
    return [json.loads(line) for line in FIXTURE.read_text().splitlines() if line.strip()]


# 1. fixture replay -------------------------------------------------------------------------

def test_fixture_replay_matches_exactly():
    lines = read_fixture()

    async def main():
        clock = FakeClock()
        players: dict[str, Player] = {}
        pending: dict[str, list] = {}

        async def flush():
            for who, expected in pending.items():
                for want in expected:
                    got = await players[who].recv()
                    assert got == want, f"{who}: expected {want}, got {got}"
            pending.clear()

        async with make_server(clock).serving(host="localhost", port=0) as url:
            for line in lines:
                if line["dir"] == "out":
                    pending.setdefault(line["who"], []).append(line["msg"])
                    continue
                await flush()
                who = line["who"]
                if who not in players:
                    players[who] = await Player.connect(url, who)
                if line["t"] is not None:
                    clock.at(line["t"])
                await players[who].ws.send(json.dumps(line["msg"]))
            await flush()
            for p in players.values():
                await p.quiet()
                await p.close()

    # The clock stays at its initial reading until the first timed `in` line, so the game
    # starts at t = 0; each timed line then sets clock = base + t.
    run(main())


# 2. leak invariant -------------------------------------------------------------------------

def leak_check(log, own, opp):
    """Before game_over: opponent secret absent; own secret only in secret_set."""
    for m in log:
        if m["type"] == "game_over":
            break
        shown = dict(m)
        if m["type"] == "guessed":
            shown.pop("word")              # a guess word is public by definition
        text = json.dumps(shown)
        assert opp not in text, f"opponent secret leaked in {m}"
        if m["type"] != "secret_set":
            assert own not in text, f"own secret appears outside secret_set in {m}"


def test_no_secret_leaks_before_game_over():
    async def main():
        # the fixture game
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            await pick_secrets(clock, alice, bob, "crane", "whelp")
            for p, w, t in ((alice, "moist", 10), (bob, "slate", 25), (alice, "dough", 40),
                            (bob, "pinch", 60)):
                await guess(clock, p, w, t)
                await both_see_guess(alice, bob)
            await guess(clock, alice, "whelp", 72)
            await asyncio.gather(alice.until("game_over"), bob.until("game_over"))
            assert alice.log[-1]["secrets"] == {"alice": "crane", "bob": "whelp"}
            leak_check(alice.log, "crane", "whelp")
            leak_check(bob.log, "whelp", "crane")
            await alice.close(); await bob.close()

        # a different game: bob wins
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            await pick_secrets(clock, alice, bob, "slate", "pinch")
            await guess(clock, alice, "moist", 5)
            await both_see_guess(alice, bob)
            await guess(clock, bob, "slate", 9)
            await asyncio.gather(alice.until("game_over"), bob.until("game_over"))
            assert alice.log[-1]["outcome"]["winner"] == "bob"
            leak_check(alice.log, "slate", "pinch")
            leak_check(bob.log, "pinch", "slate")
            await alice.close(); await bob.close()

    run(main())


def test_player_view_does_not_depend_on_opponent_secret():
    """Two different bob secrets that give the same patterns -> alice sees identical messages."""
    f = rules.feedback
    alts = [w for w in rules.ANSWERS if w != "whelp"
            and f("moist", w) == f("moist", "whelp") and f("slate", w) == f("slate", "whelp")]
    assert alts, "scratch search found none"
    other = alts[0]

    async def play(b_word):
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            await pick_secrets(clock, alice, bob, "crane", b_word)
            await guess(clock, alice, "moist", 10)
            await both_see_guess(alice, bob)
            await guess(clock, bob, "slate", 25)
            await both_see_guess(alice, bob)
            views = (list(alice.log), [m for m in bob.log if m["type"] != "secret_set"])
            await alice.close(); await bob.close()
            return views

    a1, b1 = run(play("whelp"))
    a2, b2 = run(play(other))
    assert a1 == a2
    assert b1 == b2


# 3. patterns -------------------------------------------------------------------------------

def test_patterns_keyed_by_owner_and_equal_to_feedback():
    secrets = {"alice": "crane", "bob": "whelp"}

    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            await pick_secrets(clock, alice, bob, secrets["alice"], secrets["bob"])
            seen = []
            for p, w, t in ((alice, "moist", 10), (bob, "slate", 25), (alice, "dough", 40),
                            (bob, "pinch", 60)):
                await guess(clock, p, w, t)
                seen.append((p.name, w, await both_see_guess(alice, bob)))
            await alice.close(); await bob.close()
            return seen

    for by, word, (ga, gb) in run(main()):
        assert ga == gb
        assert ga["by"] == by and ga["word"] == word
        assert ga["patterns"] == {o: rules.feedback(word, s) for o, s in secrets.items()}
        assert set(ga["public_candidates"]) == {"alice", "bob"}


# 4. join errors ----------------------------------------------------------------------------

def test_third_join_is_refused_and_closed():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            for p in (alice, bob):
                await p.until("choose_secret")
            carol = await Player.connect(url, "carol")
            await carol.send(type="join", name="carol", bot=False)
            assert await carol.recv() == {"type": "error", "reason": "duel full"}
            await carol.closed()
            await alice.quiet(); await bob.quiet()      # the refusal goes to carol only
            for p in (alice, bob, carol):
                await p.close()

    run(main())


def test_first_message_must_be_join():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            p = await Player.connect(url, "x")
            await p.send(type="guess", word="moist")
            assert await p.recv() == {"type": "error", "reason": "expected join"}
            await p.closed()
            await p.close()

    run(main())


def test_duplicate_name_is_refused_and_closed():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice = await Player.connect(url, "alice")
            await alice.send(type="join", name="alice", bot=False)
            assert (await alice.recv())["type"] == "joined"
            dup = await Player.connect(url, "alice2")
            await dup.send(type="join", name="alice", bot=False)
            assert await dup.recv() == {"type": "error", "reason": "name taken"}
            await dup.closed()
            await alice.quiet()
            await alice.close(); await dup.close()

    run(main())


# 5. invalid messages go only to the sender -------------------------------------------------

def test_invalid_secret_goes_only_to_the_sender():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            for p in (alice, bob):
                await p.until("choose_secret")
            for bad in ("xxxxx", "zzzzz"):
                await alice.send(type="secret", word=bad)
                assert await alice.recv() == {"type": "invalid", "reason": "not an answer"}
            await bob.quiet()
            await alice.send(type="secret", word="crane")   # still allowed to choose afterwards
            assert await alice.recv() == {"type": "secret_set", "word": "crane"}
            await alice.close(); await bob.close()

    run(main())


def test_invalid_guesses_go_only_to_the_sender():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            await pick_secrets(clock, alice, bob, "crane", "whelp")
            # bob moves out of turn, with a legal word
            await guess(clock, bob, "moist", 3)
            assert await bob.recv() == {"type": "invalid", "reason": "not your turn"}
            await alice.quiet()
            # alice's bad words get rules.check_guess reasons; bob hears nothing
            for bad in ("xxxxx", "abc"):
                await guess(clock, alice, bad, 6)
                assert await alice.recv() == {
                    "type": "invalid", "reason": rules.check_guess(bad, [], False)}
            await bob.quiet()
            # the turn is still alice's: a legal word now works
            await guess(clock, alice, "moist", 10)
            assert (await alice.until("guessed"))[-1]["by"] == "alice"
            await alice.close(); await bob.close()

    run(main())


# 6. disconnect -----------------------------------------------------------------------------

def test_mid_game_disconnect_is_a_forfeit():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            await pick_secrets(clock, alice, bob, "crane", "whelp")
            await guess(clock, alice, "moist", 10)
            await both_see_guess(alice, bob)
            clock.at(20)
            await alice.close()
            got = []
            while not any(m["type"] == "game_over" for m in got) or not any(
                    m["type"] == "left" for m in got):
                got.append(await bob.recv())
            left = next(m for m in got if m["type"] == "left")
            over = next(m for m in got if m["type"] == "game_over")
            assert left == {"type": "left", "name": "alice"}
            assert over["outcome"] == {"winner": "bob", "reason": "forfeit"}
            assert over["secrets"] == {"alice": "crane", "bob": "whelp"}
            await bob.close()

    run(main())


# 7. bot mode with a fake bot ---------------------------------------------------------------

def test_bot_mode_starts_bot_and_charges_fixed_move_time():
    calls = []
    release: asyncio.Queue = asyncio.Queue()

    async def main():
        joined = asyncio.Event()
        clock = FakeClock()

        async def fake_bot(url, *, name, style, seed):
            calls.append((url, name, style, seed))
            await joined.wait()                         # let the human take the first seat
            ws = await connect(url)
            await ws.send(json.dumps({"type": "join", "name": name, "bot": True}))
            moves = iter(["slate", "pinch"])
            try:
                async for raw in ws:
                    m = json.loads(raw)
                    if m["type"] == "choose_secret":
                        await ws.send(json.dumps({"type": "secret", "word": "whelp"}))
                    elif m["type"] == "turn" and m["to_move"] == name:
                        await release.get()
                        await ws.send(json.dumps({"type": "guess", "word": next(moves)}))
                    elif m["type"] == "game_over":
                        break
            finally:
                await ws.close()

        server = make_server(clock, seed=77, opponent="bot", bot_style="plain",
                             bot_move_seconds=15, start_bot=fake_bot)
        async with server.serving(host="localhost", port=0) as url:
            alice = await Player.connect(url, "alice")
            await alice.send(type="join", name="alice", bot=False)
            joined_msg = await alice.recv()
            joined.set()
            assert joined_msg["type"] == "joined" and joined_msg["opponent"] == "bot"
            await alice.until("choose_secret")
            clock.start()
            await alice.send(type="secret", word="crane")
            await alice.until("start")
            first = (await alice.until("turn"))[-1]
            assert first["to_move"] == "alice"
            await guess(clock, alice, "moist", 10)
            await alice.until("guessed")
            t1 = (await alice.until("turn"))[-1]
            assert t1["to_move"] == "bot"
            clock.at(10)
            release.put_nowait(None)                    # bot guesses 0 s after alice
            await alice.until("guessed")
            t2 = (await alice.until("turn"))[-1]
            assert t2["clocks"]["bot"] == 105.0 and t2["clocks"]["alice"] == 110.0
            await guess(clock, alice, "dough", 40)
            await alice.until("guessed")
            t3 = (await alice.until("turn"))[-1]
            assert t3["to_move"] == "bot" and t3["clocks"]["bot"] == 105.0
            clock.at(100)                               # 60 s pass: still charged 15, not 60
            release.put_nowait(None)
            await alice.until("guessed")
            t4 = (await alice.until("turn"))[-1]
            assert t4["clocks"] == {"alice": 80.0, "bot": 90.0}
            await guess(clock, alice, "whelp", 100)
            over = (await alice.until("game_over"))[-1]
            assert over["outcome"] == {"winner": "alice", "reason": "solved"}
            await alice.close()
        return url

    url = run(main())
    assert len(calls) == 1 and calls[0][0].startswith(url) and calls[0][1:] == ("bot", "plain", 77)


# 7b. only the server-started bot gets bot clocks --------------------------------------------

async def _idle_bot(url, *, name, style, seed):
    await asyncio.sleep(30)


def test_a_human_claiming_bot_true_still_flags_on_the_real_clock():
    async def main():
        clock = FakeClock()
        async with make_server(clock, clock_seconds=2).serving(host="localhost", port=0) as url:
            alice = await Player.connect(url, "alice")
            await alice.send(type="join", name="alice", bot=True)   # the claim must be ignored
            await alice.recv()
            bob = await Player.connect(url, "bob")
            await bob.send(type="join", name="bob", bot=False)
            await bob.recv()
            await pick_secrets(clock, alice, bob, "crane", "whelp")
            clock.at(5)                                             # alice stalls past her 2 s
            over = (await bob.until("game_over"))[-1]
            assert over["outcome"] == {"winner": "bob", "reason": "flag"}

    run(main())


def test_bot_mode_refuses_a_human_named_bot():
    async def main():
        clock = FakeClock()
        async with make_server(clock, opponent="bot", start_bot=_idle_bot).serving(
                host="localhost", port=0) as url:
            ws = await Player.connect(url, "bot")
            await ws.send(type="join", name="bot", bot=False)
            assert await ws.recv() == {"type": "error", "reason": "name taken"}

    run(main())


def test_bot_mode_second_human_is_refused_and_the_real_bot_gets_the_seat():
    seated = []

    async def real_bot(url, *, name, style, seed):
        await asyncio.sleep(0.2)                    # the second human gets there first
        ws = await connect(url)
        await ws.send(json.dumps({"type": "join", "name": name, "bot": True}))
        seated.append(json.loads(await ws.recv())["type"])
        await ws.close()

    async def main():
        clock = FakeClock()
        server = make_server(clock, opponent="bot", start_bot=real_bot)
        async with server.serving(host="localhost", port=0) as url:
            alice = await Player.connect(url, "alice")
            await alice.send(type="join", name="alice", bot=False)
            await alice.recv()
            carol = await Player.connect(url, "carol")
            await carol.send(type="join", name="carol", bot=False)
            assert await carol.recv() == {"type": "error", "reason": "duel full"}
            await asyncio.sleep(0.5)
            assert seated == ["joined"]

    run(main())


# 8. a two-game match -----------------------------------------------------------------------

def test_two_game_match_alternates_first_and_sums_totals():
    async def main():
        clock = FakeClock()
        async with make_server(clock, games=2).serving(host="localhost", port=0) as url:
            alice, bob = await join_both(url)
            assert alice.log[0]["games"] == 2
            starts, overs = [], []
            for game, (first, mover, target) in enumerate(
                    [("alice", alice, "whelp"), ("bob", bob, "crane")], start=1):
                for p in (alice, bob):
                    cs = (await p.until("choose_secret"))[-1]
                    assert cs["game"] == game
                await alice.send(type="secret", word="crane")
                await alice.until("secret_set")
                clock.start()
                await bob.send(type="secret", word="whelp")
                await bob.until("secret_set")
                st = [(await p.until("start"))[-1] for p in (alice, bob)]
                for s in st:
                    assert s["game"] == game and s["players"] == ["alice", "bob"]
                starts.append(st[0]["first"])
                turn = (await alice.until("turn"))[-1]
                await bob.until("turn")
                assert turn["to_move"] == first
                await guess(clock, mover, target, 5)
                overs.append([(await p.until("game_over"))[-1] for p in (alice, bob)])
            res = [(await p.until("results"))[-1] for p in (alice, bob)]
            await alice.closed(); await bob.closed()
            return starts, overs, res

    starts, overs, res = run(main())
    assert starts == ["alice", "bob"]
    assert [o[0]["outcome"]["winner"] for o in overs] == ["alice", "bob"]
    assert overs[0][0] == overs[0][1] and overs[1][0] == overs[1][1]
    totals = {n: sum(o[0]["score"][n]["total"] for o in overs) for n in ("alice", "bob")}
    assert res[0] == res[1] == {"type": "results", "match": totals}


# 9. process_request ------------------------------------------------------------------------

def test_process_request_duel_page_and_websocket_passthrough():
    def fetch(url):
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            ws = await connect(url)                      # a websocket on "/" is let through
            await ws.send(json.dumps({"type": "join", "name": "alice", "bot": False}))
            assert json.loads(await asyncio.wait_for(ws.recv(), TIMEOUT))["type"] == "joined"
            await ws.close()
            return await asyncio.to_thread(fetch, url.replace("ws://", "http://") + "/duel")

    status, body = run(main())
    if PAGE.exists():
        assert status == 200 and body == PAGE.read_bytes()
    else:
        assert status == 404


# power-ups (design R7) ----------------------------------------------------------------------

async def started(url, clock, a_word="crane", b_word="whelp"):
    alice, bob = await join_both(url)
    await pick_secrets(clock, alice, bob, a_word, b_word)
    return alice, bob


def test_smoke_hides_the_pattern_from_the_opponent_only():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await started(url, clock)
            clock.at(2)
            await alice.send(type="smoke")
            assert await alice.recv() == {"type": "smoke_set"}
            await bob.quiet()  # bob learns of the smoke only with the guess
            await guess(clock, alice, "slate", 10)
            mine, theirs = await both_see_guess(alice, bob)
            assert mine["smoked"] and theirs["smoked"]
            assert mine["patterns"] == {"alice": rules.feedback("slate", "crane"),
                                        "bob": rules.feedback("slate", "whelp")}
            assert theirs["patterns"] == {"alice": None, "bob": rules.feedback("slate", "whelp")}
            assert mine["public_candidates"] == theirs["public_candidates"]
            assert theirs["public_candidates"]["alice"] == len(rules.ANSWERS)
            await guess(clock, bob, "moist", 20)
            assert not (await both_see_guess(alice, bob))[0]["smoked"]  # only one guess
            clock.at(21)
            await alice.send(type="smoke")
            assert await alice.recv() == {"type": "invalid", "reason": "power-up used"}
            await bob.quiet()
            await alice.close(); await bob.close()

    run(main())


def test_a_smoked_guess_tells_the_opponent_nothing_about_your_word():
    """Leak invariant (design I.2): bob's view is the same for two alice secrets that differ
    only on the smoked guess."""
    f = rules.feedback
    alt = next(w for w in rules.ANSWERS
               if f("moist", w) == f("moist", "crane") and f("slate", w) != f("slate", "crane"))

    async def play(a_word):
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await started(url, clock, a_word, "whelp")
            await guess(clock, alice, "moist", 5)
            await both_see_guess(alice, bob)
            await guess(clock, bob, "dough", 9)
            await both_see_guess(alice, bob)
            clock.at(10)
            await alice.send(type="smoke")
            await alice.recv()
            await guess(clock, alice, "slate", 12)
            await both_see_guess(alice, bob)
            view = [m for m in bob.log if m["type"] != "secret_set"]
            await alice.close(); await bob.close()
            return view

    assert run(play("crane")) == run(play(alt))


def test_probe_result_goes_to_the_prober_only():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await started(url, clock)
            clock.at(4)
            await alice.send(type="probe", letter="E")
            a = await alice.until("turn")
            b = await bob.until("turn")
            assert {"type": "probed", "by": "alice", "letter": "e"} in a
            assert {"type": "probe_result", "letter": "e", "present": True} in a
            assert [m["type"] for m in b] == ["probed", "turn"]
            assert b[-1]["to_move"] == "bob" and b[-1]["clocks"]["alice"] == pytest.approx(116)
            clock.at(5)
            await bob.send(type="probe", letter="1")
            assert await bob.recv() == {"type": "invalid", "reason": "not a letter"}
            await alice.quiet()
            await alice.close(); await bob.close()

    run(main())


def test_swap_tells_only_the_swapper_the_new_word():
    async def main():
        clock = FakeClock()
        async with make_server(clock).serving(host="localhost", port=0) as url:
            alice, bob = await started(url, clock)
            await guess(clock, alice, "moist", 5)
            await both_see_guess(alice, bob)
            await guess(clock, bob, "slate", 9)
            await both_see_guess(alice, bob)
            clock.at(10)
            await alice.send(type="swap", word="crown")  # SLATE on CROWN isn't --G-G
            assert await alice.recv() == {"type": "invalid",
                                          "reason": "doesn't fit the colors they've seen"}
            await bob.quiet()
            await alice.send(type="swap", word="grace")
            a = await alice.until("turn")
            b = await bob.until("turn")
            assert {"type": "secret_set", "word": "grace"} in a
            assert [m["type"] for m in b] == ["swapped", "turn"] and b[0]["by"] == "alice"
            await guess(clock, bob, "grace", 20)
            await asyncio.gather(alice.until("game_over"), bob.until("game_over"))
            over = bob.log[-1]
            assert over["outcome"] == {"winner": "bob", "reason": "solved"}
            assert over["secrets"] == {"alice": "grace", "bob": "whelp"}
            leak_check(bob.log, "whelp", "grace")
            leak_check(bob.log, "whelp", "crane")
            await alice.close(); await bob.close()

    run(main())
