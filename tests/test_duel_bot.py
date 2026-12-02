"""DuelBot (design §I.4.1, tests §I.6): λ = 0 is GreedyBot, the leak is exact, both endgame
rules, determinism. The client half (fixture through a fake websocket) is further down."""

from __future__ import annotations

import asyncio
import inspect
import json
import math
import random
from pathlib import Path

import numpy as np
import pytest

from bot.duel import STYLES, DuelBot
from bot.duel_client import DuelBotClient, DuelRefused, run_duel_bot
from bot.factory import BotSpec, make_bot
from bot.patterns import feedback_b
from bot.pools import AllWordsPool
from bot.scorers import EntropyScorer
from tests.conftest import play

# The worked example (design §I.1): alice hides CRANE and moves first, bob hides WHELP.
EXAMPLE = [("moist", "alice"), ("slate", "bob"), ("dough", "alice"), ("pinch", "bob")]
SECRETS = {"alice": "crane", "bob": "whelp"}
# public candidates after each guess, from the fixture: (CRANE's, WHELP's)
EXAMPLE_PUBLIC = [(448, 448), (24, 28), (11, 2), (1, 1)]


def duel_history(guesses, mine, theirs):
    return [(g, feedback_b(g, mine), feedback_b(g, theirs)) for g in guesses]


@pytest.fixture(scope="module")
def duel_bots(words, table):
    cache = {}

    def get(leak_weight=0.0, memo=True):
        key = (leak_weight, memo)
        if key not in cache:
            spec = BotSpec(kind="duel", leak_weight=leak_weight, memo=memo)
            cache[key] = make_bot(spec, words, table)
        return cache[key]

    return get


# ------------------------------------------------------------------ λ = 0 is GreedyBot


def test_spec_builds_a_duel_bot_and_validates(words, table):
    bot = make_bot(BotSpec(kind="duel", leak_weight=0.5), words, table)
    assert isinstance(bot, DuelBot) and bot.leak_weight == 0.5
    for bad in (-1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            BotSpec(kind="duel", leak_weight=bad)
    with pytest.raises(ValueError):
        BotSpec(kind="greedy", leak_weight=1.0)  # λ means nothing to a race bot
    assert BotSpec().leak_weight == 0.0 and STYLES["plain"] == 0.0 and STYLES["careful"] > 0


def test_plain_opener_is_greedys_opener(duel_bots, bots):
    for secret in ("crane", "whelp", "zesty"):
        assert duel_bots(0.0).next_move(secret, []) == bots("all").opener


def test_plain_duel_bot_picks_greedys_guess_on_the_same_candidates(duel_bots, bots, words):
    """For every state with more than one public candidate on its own word, λ = 0 gives
    exactly GreedyBot's guess for the history of patterns on the opponent's word."""
    greedy, duel = bots("all"), duel_bots(0.0)
    rng = random.Random(1234)
    checked = 0
    for theirs in rng.sample(words.answers, 40):
        mine = rng.choice(words.answers)
        guesses = [g for g, _ in play(greedy, theirs, feedback_b)]
        for k in range(len(guesses)):
            h = duel_history(guesses[:k], mine, theirs)
            cols_m, _ = duel.candidates(h)
            if len(cols_m) == 1:
                continue  # endgame rule 2 applies instead (tested below)
            race_history = [(g, t) for g, _, t in h]
            assert duel.next_move(mine, h) == greedy.next_guess(race_history), (theirs, mine, k)
            checked += 1
    assert checked >= 100


# ------------------------------------------------------------------ the leak is exact


def test_leak_on_the_example_equals_the_drop_in_public_candidates(duel_bots, words):
    """Each example guess's leak on the guesser's own word is exactly
    log2(public candidates before) - log2(after), with the counts from the fixture."""
    bot = duel_bots(1.0)
    row = np.array([words.row_of(g) for g, _ in EXAMPLE], dtype=np.int32)
    before = {"alice": len(words.answers), "bob": len(words.answers)}
    for i, (guess, who) in enumerate(EXAMPLE):
        other = "bob" if who == "alice" else "alice"
        prior = [g for g, _ in EXAMPLE[:i]]
        h = duel_history(prior, SECRETS[who], SECRETS[other])
        leak = bot.leak(SECRETS[who], h, row[i : i + 1])[0]
        after = EXAMPLE_PUBLIC[i][0 if who == "alice" else 1]
        assert leak == math.log2(before[who]) - math.log2(after), guess
        assert len(bot.candidates(duel_history(prior + [guess], SECRETS[who], "aback"))[0]) == after
        before = {"alice": EXAMPLE_PUBLIC[i][0], "bob": EXAMPLE_PUBLIC[i][1]}


def test_leak_matches_plain_python_counting(duel_bots, words):
    bot = duel_bots(1.0)
    rng = random.Random(7)
    for _ in range(5):
        mine, theirs = rng.sample(words.answers, 2)
        h = duel_history(rng.sample(words.guesses, 1), mine, theirs)
        rows = np.array(sorted(rng.sample(range(len(words.guesses)), 30)), dtype=np.int32)
        got = bot.leak(mine, h, rows, chunk_rows=7)
        cm = [w for w in words.answers if all(feedback_b(g, w) == p for g, p, _ in h)]
        for r, value in zip(rows, got):
            g = words.guesses[r]
            same = sum(feedback_b(g, w) == feedback_b(g, mine) for w in cm)
            assert value == math.log2(len(cm)) - math.log2(same)


def test_careful_never_leaks_more_than_plain(duel_bots, bots, words):
    """gain_plain >= gain_careful, and careful's score is at least plain's, so its leak is
    at most plain's (outside the endgame rules)."""
    plain, careful = duel_bots(0.0), duel_bots(1.0)
    rng = random.Random(99)
    differs = 0
    for theirs in rng.sample(words.answers, 12):
        mine = rng.choice(words.answers)
        guesses = [g for g, _ in play(bots("all"), theirs, feedback_b)]
        for k in range(len(guesses)):
            h = duel_history(guesses[:k], mine, theirs)
            cm, ct = plain.candidates(h)
            if len(cm) == 1 or len(ct) <= 2:
                continue
            a, b = plain.next_move(mine, h), careful.next_move(mine, h)
            rows = np.array([words.row_of(a), words.row_of(b)], dtype=np.int32)
            leak_plain, leak_careful = careful.leak(mine, h, rows)
            assert leak_careful <= leak_plain
            differs += a != b
    assert differs > 0  # the leak term does change some moves


# ------------------------------------------------------------------ endgame rules


def test_one_answer_left_on_theirs_guesses_it_even_when_careful(duel_bots):
    # The example after PINCH: WHELP is the only answer left. CRANE is also down to 1.
    h = duel_history([g for g, _ in EXAMPLE], "crane", "whelp")
    for lam in (0.0, 1.0, 100.0):
        assert duel_bots(lam).next_move("crane", h) == "whelp"
    # Same with plenty of candidates left on the bot's own word.
    h2 = duel_history([g for g, _ in EXAMPLE], "aback", "whelp")
    cm, ct = duel_bots(0.0).candidates(h2)
    assert len(cm) > 1 and len(ct) == 1
    assert duel_bots(100.0).next_move("aback", h2) == "whelp"


def test_own_word_exposed_guesses_the_best_candidate(duel_bots, words):
    """Rule 2: |C_mine| == 1, |C_theirs| > 1: ignore the leak, guess the candidate in
    C_theirs with the highest gain (ties: alphabetical), whatever λ is."""
    scorer = EntropyScorer()
    rng = random.Random(5)
    found = 0
    while found < 6:
        mine, theirs = rng.sample(words.answers, 2)
        h = duel_history(rng.sample(words.guesses, 3), mine, theirs)
        cm, ct = duel_bots(0.0).candidates(h)
        if len(cm) != 1 or len(ct) < 3:
            continue
        found += 1
        cands = [words.answers[c] for c in ct]  # sorted
        # Reference: count the groups in plain Python; the scorer sorts them, so equal
        # splits tie exactly; max() keeps the first (alphabetical) of tied candidates.
        def gain(g):
            counts = np.zeros((1, 243), dtype=np.int64)
            for w in cands:
                counts[0, feedback_b(g, w)] += 1
            return scorer.score(counts, len(cands))[0]
        gains = [gain(g) for g in cands]
        expected = cands[gains.index(max(gains))]
        for lam in (0.0, 1.0, 100.0):
            assert duel_bots(lam).next_move(mine, h) == expected


def test_own_all_green_does_not_stop_the_bot(duel_bots):
    """Guessing your own word isn't a win (R5), so the game goes on after a 242 on mine."""
    h = duel_history(["crane", "moist"], "crane", "whelp")
    assert h[0][1] == 242
    move = duel_bots(1.0).next_move("crane", h)
    assert move != "crane"


def test_hidden_patterns_are_skipped(duel_bots):
    full = duel_history(["moist", "slate"], "crane", "whelp")
    hidden = [full[0], (full[1][0], None, full[1][2])]  # phase 2 Smoke hides mine
    cm_full, ct_full = duel_bots(0.0).candidates(full)
    cm_hidden, ct_hidden = duel_bots(0.0).candidates(hidden)
    assert len(cm_hidden) > len(cm_full) and np.array_equal(ct_full, ct_hidden)


def test_never_repeats_a_word_even_when_very_careful(duel_bots, words):
    """With a large λ, an old word (score exactly 0) would beat every useful guess. Before
    the no-repeat rule, λ = 10 repeated 399 times in 40 self-play games."""
    bot = duel_bots(10.0)
    rng = random.Random(4)
    for _ in range(10):
        s = {"a": rng.choice(words.answers), "b": rng.choice(words.answers)}
        mover, played = "a", []
        for _ in range(14):
            other = "b" if mover == "a" else "a"
            h = [(g, feedback_b(g, s[mover]), feedback_b(g, s[other])) for g in played]
            g = bot.next_move(s[mover], h)
            assert g not in played
            played.append(g)
            if g == s[other]:
                break
            mover = other


# ------------------------------------------------------------------ determinism


def test_same_state_same_move_memo_on_off_fresh_bots_any_order(words, table, duel_bots):
    rng = random.Random(11)
    states = []
    for _ in range(8):
        mine, theirs = rng.sample(words.answers, 2)
        states.append((mine, duel_history(rng.sample(words.guesses, rng.randrange(0, 3)),
                                          mine, theirs)))
    for lam in (0.0, 1.0):
        a = [duel_bots(lam).next_move(m, h) for m, h in states]
        fresh = DuelBot(words, table, AllWordsPool(words), EntropyScorer(),
                        leak_weight=lam, memo_size=0)
        b = [fresh.next_move(m, h) for m, h in reversed(states)][::-1]
        c = [duel_bots(lam).next_move(m, h) for m, h in states]  # memo hits
        assert a == b == c


def test_choose_secret_is_seeded_and_an_answer(duel_bots, words, table):
    bot = duel_bots(0.0)
    picks = [bot.choose_secret(s) for s in range(20)]
    assert all(p in words.answers for p in picks) and len(set(picks)) > 15
    other = DuelBot(words, table, AllWordsPool(words), EntropyScorer())
    assert picks == [other.choose_secret(s) for s in range(20)]


def test_unknown_secret_is_rejected(duel_bots):
    with pytest.raises(ValueError):
        duel_bots(0.0).next_move("xxxxx", [])


# ------------------------------------------------------------------ the client, on the fixture

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "duel_example.jsonl"

# bob's DuelHistory in the example: (word, pattern on WHELP, pattern on CRANE)
BOB_HISTORY = [("moist", 0, 0), ("slate", 28, 20), ("dough", 1, 0), ("pinch", 82, 12),
               ("whelp", 242, 9)]


class FakeSocket:
    """Plays back a list of server messages; records what the client sends."""

    def __init__(self, messages):
        self._inbox = [json.dumps(m) for m in messages]
        self.sent = []

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def recv(self):
        if not self._inbox:
            raise ConnectionError("fake socket closed: the client wanted more messages")
        return self._inbox.pop(0)


def fixture_messages(who):
    lines = [json.loads(line) for line in FIXTURE.read_text().splitlines() if line.strip()]
    return [x["msg"] for x in lines if x["dir"] == "out" and x["who"] == who]


def run_client(bot, messages, name, **kw):
    ws = FakeSocket(messages)
    res = asyncio.run(asyncio.wait_for(DuelBotClient(bot, name=name, **kw).play_on(ws), 10))
    return ws, res


def test_fixture_through_the_client_builds_bobs_duel_history(duel_bots):
    bot = duel_bots(STYLES["careful"])
    ws, res = run_client(bot, fixture_messages("bob"), "bob", power_ups=False)  # phase 1
    assert ws.sent[0] == {"type": "join", "name": "bob", "bot": True}
    assert ws.sent[1] == {"type": "secret", "word": bot.choose_secret(1)}
    [game] = res.games
    assert game.secret == "whelp"  # from secret_set, not from what the bot sent
    assert game.history == BOB_HISTORY
    assert game.players == ["alice", "bob"] and game.first == "alice"
    assert game.game_over["outcome"] == {"winner": "alice", "reason": "solved"}
    assert res.match == {"alice": 23, "bob": 5} and res.invalid == []
    # It moved on exactly bob's two turns, with next_move on the history at that point.
    guesses = [m["word"] for m in ws.sent if m["type"] == "guess"]
    assert guesses == [bot.next_move("whelp", BOB_HISTORY[:1]),
                       bot.next_move("whelp", BOB_HISTORY[:3])]
    assert all(m["type"] in ("join", "secret", "guess") for m in ws.sent)


def test_fixture_as_alice_swaps_the_pattern_order(duel_bots):
    _, res = run_client(duel_bots(0.0), fixture_messages("alice"), "alice")
    assert res.games[0].secret == "crane"
    assert res.games[0].history == [(w, theirs, mine) for w, mine, theirs in BOB_HISTORY]


def test_client_keeps_hidden_patterns_as_none_and_raises_on_error(duel_bots):
    """Alice smoked DOUGH: bob's copy has None for the pattern on alice's word."""
    msgs = fixture_messages("bob")
    i = next(k for k, m in enumerate(msgs) if m["type"] == "guessed" and m["word"] == "dough")
    msgs[i] = {**msgs[i], "patterns": {"alice": None, "bob": 1}, "smoked": True}
    _, res = run_client(duel_bots(0.0), msgs, "bob")
    assert res.games[0].history[2] == ("dough", 1, None)
    with pytest.raises(DuelRefused, match="duel full"):
        run_client(duel_bots(0.0), [{"type": "error", "reason": "duel full"}], "bob")


def test_own_smoked_guess_counts_as_unseen_on_the_bots_word(duel_bots):
    """Bob smoked SLATE: bob's own copy has both patterns, but alice never saw the one on
    WHELP, so it must not narrow the bot's view of its own exposure (C_mine)."""
    msgs = fixture_messages("bob")
    i = next(k for k, m in enumerate(msgs) if m["type"] == "guessed" and m["word"] == "slate")
    msgs[i] = {**msgs[i], "smoked": True}
    _, res = run_client(duel_bots(0.0), msgs, "bob")
    assert res.games[0].history[1] == ("slate", None, 20)


def test_careful_bot_smokes_once_when_hiding_a_guess_is_worth_a_bit(duel_bots, words):
    from bot.duel import SMOKE_MIN_BITS
    from bot.patterns import feedback_b

    bot = duel_bots(STYLES["careful"])
    plain = duel_bots(0.0)
    hist = [("moist", feedback_b("moist", "whelp"), feedback_b("moist", "crane"))]
    word, smoke = bot.next_action("whelp", hist, can_smoke=True)
    assert bot.next_action("whelp", hist, can_smoke=False) == (bot.next_move("whelp", hist), False)
    if smoke:  # then it plays the leak-free best guess, the one plain picks
        assert word == plain.next_move("whelp", hist)
    assert duel_bots(0.0).next_action("whelp", hist, can_smoke=True)[1] is False  # λ = 0 never
    assert SMOKE_MIN_BITS > 0


def test_client_sends_smoke_before_the_guess_at_most_once_per_game(duel_bots):
    bot = duel_bots(STYLES["careful"])
    ws, res = run_client(bot, fixture_messages("bob"), "bob")
    kinds = [m["type"] for m in ws.sent]
    assert kinds.count("smoke") <= 1
    if "smoke" in kinds:
        assert kinds[kinds.index("smoke") + 1] == "guess"
        assert res.games[0].smoked


def test_run_duel_bot_has_the_agreed_signature():
    sig = inspect.signature(run_duel_bot)
    # vocab was added after the server was written; it has a default, so the server's call
    # start_bot(url, name=, style=, seed=) still works (INTERFACES.md §5, DECISIONS.md D7)
    assert list(sig.parameters) == ["url", "name", "style", "seed", "vocab"]
    assert {k: p.default for k, p in sig.parameters.items() if k != "url"} == {
        "name": "bot", "style": "careful", "seed": 0, "vocab": "scowl60"}
    assert all(p.kind is p.KEYWORD_ONLY for k, p in sig.parameters.items() if k != "url")
    assert inspect.iscoroutinefunction(run_duel_bot)
