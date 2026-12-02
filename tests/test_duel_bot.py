"""DuelBot (design §I.4.1, tests §I.6): λ = 0 is GreedyBot, the leak is exact, both endgame
rules, determinism. The client half (fixture through a fake websocket) is further down."""

from __future__ import annotations

import math
import random

import numpy as np
import pytest

from bot.duel import STYLES, DuelBot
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
