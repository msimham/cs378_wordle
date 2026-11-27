"""GreedyBot and RandomCandidateBot: properties and determinism."""

from __future__ import annotations

import random
import subprocess
import sys

import numpy as np
import pytest

from bot.candidates import CandidateFilter
from bot.greedy import GreedyBot
from bot.partition import partition_counts
from bot.pools import POOLS
from bot.scorers import SCORERS
from bot.selection import pick_best
from bot.patterns import feedback_b
from tests.conftest import ROOT, play

SAMPLE = sorted(random.Random(1234).sample(range(2315), 120))
CONFIGS = [(p, s) for p in sorted(POOLS) for s in sorted(SCORERS)]


@pytest.mark.parametrize("pool,scorer", CONFIGS)
def test_greedy_properties(words, table, bots, pool, scorer):
    bot = bots(pool, scorer)
    f = CandidateFilter(words, table)
    for c in SAMPLE:
        answer = words.answers[c]
        history = play(bot, answer, feedback_b)
        guesses = [g for g, _ in history]
        assert history[-1][1] == 242 and len(history) <= 20
        assert len(set(guesses)) == len(guesses), f"repeated guess for {answer}: {guesses}"
        sizes = [len(f.filter(history[:i])) for i in range(len(history))]
        for i, g in enumerate(guesses):
            remaining = {words.answers[x] for x in f.filter(history[:i])}
            if pool == "candidates":
                assert g in remaining
        for a, b in zip(sizes, sizes[1:]):
            assert b < a if pool == "candidates" else b <= a


def _general_path(words, table, pool, scorer, cols):
    rows = pool.rows(cols)
    is_cand = np.zeros(len(words.guesses), dtype=bool)
    is_cand[words.answer_rows[cols]] = True
    scores = np.concatenate([scorer.score(b, len(cols)) for b in partition_counts(table, rows, cols)])
    return words.guesses[pick_best(rows, scores, is_cand[rows])]


@pytest.mark.parametrize("pool,scorer", CONFIGS)
def test_endgame_shortcut_equals_general_path(words, table, pool, scorer):
    p, s = POOLS[pool](words), SCORERS[scorer]()
    rng = random.Random(7)
    for _ in range(40):
        cols = np.array(sorted(rng.sample(range(2315), rng.choice([1, 2]))), dtype=np.int32)
        shortcut = words.answers[cols[0]]
        assert _general_path(words, table, p, s, cols) == shortcut


def test_same_history_same_guess(words, table, bots):
    a = bots("all")
    fresh = GreedyBot(words, table, POOLS["all"](words), SCORERS["entropy"]())
    no_memo = bots("all", memo=False)
    histories = [play(a, words.answers[c], feedback_b) for c in SAMPLE[:30]]
    for h in histories:
        for i in range(len(h)):
            prefix = h[:i]
            expected = a.next_guess(prefix)
            assert a.next_guess(prefix) == expected  # repeated call (memo hit)
            assert fresh.next_guess(prefix) == expected
            assert no_memo.next_guess(prefix) == expected


def test_game_order_does_not_matter(words, table):
    answers = [words.answers[c] for c in SAMPLE[:20]]
    b1 = GreedyBot(words, table, POOLS["all"](words), SCORERS["entropy"]())
    b2 = GreedyBot(words, table, POOLS["all"](words), SCORERS["entropy"]())
    forward = {a: play(b1, a, feedback_b) for a in answers}
    backward = {a: play(b2, a, feedback_b) for a in reversed(answers)}
    assert forward == backward


def test_interleaved_games_on_one_bot(bots):
    bot = bots("all")
    solo = {a: play(bot, a, feedback_b) for a in ("watch", "crane", "geese")}
    # interleave three games move by move on the same instance
    hist = {a: [] for a in solo}
    while any(not h or h[-1][1] != 242 for h in hist.values()):
        for a, h in hist.items():
            if not h or h[-1][1] != 242:
                g = bot.next_guess(h)
                h.append((g, feedback_b(g, a)))
    assert hist == solo


# ------------------------------------------------------------------ baseline


def test_baseline_guesses_are_candidates_and_deterministic(words, table, bots):
    bot = bots(kind="random", seed=0)
    f = CandidateFilter(words, table)
    for c in SAMPLE[:60]:
        h = play(bot, words.answers[c], feedback_b)
        for i, (g, _) in enumerate(h):
            assert g in {words.answers[x] for x in f.filter(h[:i])}
        assert play(bot, words.answers[c], feedback_b) == h


def test_baseline_seeds_differ(bots):
    assert len({bots(kind="random", seed=s).next_guess([]) for s in range(5)}) > 1


def test_baseline_independent_of_python_hash_seed():
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from bot import BotSpec, make_bot; from bot.patterns import feedback_b;"
        "b = make_bot(BotSpec(kind='random', seed=3)); out = [];"
        "[out.append(b.next_guess([(g, feedback_b(g, a)) for g in ['soare', 'clint']])) "
        " for a in ['watch', 'crane', 'pinch', 'bloom']];"
        "print(b.next_guess([]), out)"
    )
    outs = {
        subprocess.run(
            [sys.executable, "-c", code, str(ROOT)],
            env={"PYTHONHASHSEED": seed, "PATH": "/usr/bin:/bin"},
            capture_output=True, text=True, check=True,
        ).stdout
        for seed in ("0", "1", "12345")
    }
    assert len(outs) == 1
