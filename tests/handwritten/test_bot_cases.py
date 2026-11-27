"""Hand-written cases. Agents may not edit this file (checked by `python -m checks sums`)."""

from __future__ import annotations

import numpy as np
import pytest

from bot.greedy import GreedyBot
from bot.partition import partition_counts
from bot.patterns import feedback_b
from bot.pools import AllWordsPool, CandidatesPool
from bot.scorers import EntropyScorer, WorstCaseScorer
from tests.conftest import play, tiny

G, Y, X = 2, 1, 0


def pat(*colors: int) -> int:
    return sum(c * 3 ** (4 - i) for i, c in enumerate(colors))


# (guess, answer, colors) worked out by hand from the rules
HAND_CASES = [
    ("crane", "crane", (G, G, G, G, G)),
    ("soare", "watch", (X, X, Y, X, X)),
    ("speed", "abide", (X, X, Y, X, Y)),   # second e: answer has only one e
    ("eerie", "their", (Y, X, Y, G, X)),   # green i; one e yellow, one r yellow
    ("geese", "eerie", (X, G, Y, X, G)),   # e at 1 and 4 green, one e left -> pos 2 yellow
    ("llama", "hello", (Y, Y, X, X, X)),   # two l's in answer, both unmatched
    ("mamma", "maxim", (G, G, Y, X, X)),   # one m left after the green m: first spare m takes it
    ("abbey", "kebab", (Y, Y, G, Y, X)),
    ("aaaaa", "abaca", (G, X, G, X, G)),   # all a's already matched by greens
]


@pytest.mark.parametrize("guess,answer,colors", HAND_CASES)
def test_feedback_b_hand_cases(guess, answer, colors):
    assert feedback_b(guess, answer) == pat(*colors)


ATCH = ["batch", "catch", "hatch", "latch", "match", "patch", "watch"]


def test_atch_tie_candidates_pool_picks_alphabetical_first():
    words, table = tiny(ATCH, ["blimp", "chomp", "plumb"])
    bot = GreedyBot(words, table, CandidatesPool(words), EntropyScorer())
    # every candidate splits the 7 words into {1, 6}: an exact tie -> alphabetical first
    assert bot.opener == "batch"


def test_atch_all_pool_picks_strictly_better_non_candidate():
    words, table = tiny(ATCH, ["blimp", "chomp", "plumb"])
    bot = GreedyBot(words, table, AllWordsPool(words), EntropyScorer())
    assert bot.opener not in ATCH
    scorer = EntropyScorer()
    cols = np.arange(len(words.answers), dtype=np.int32)
    rows = np.arange(len(words.guesses), dtype=np.int32)
    scores = np.concatenate([scorer.score(b, len(cols)) for b in partition_counts(table, rows, cols)])
    best_candidate = max(scores[words.row_of(w)] for w in ATCH)
    assert scores[words.row_of(bot.opener)] > best_candidate


def test_openers(bots):
    assert bots("all").opener == "soare"
    assert bots("candidates").opener == "raise"


def test_watch_sequence_candidates_pool(bots):
    history = play(bots("candidates"), "watch", feedback_b)
    assert [g for g, _ in history] == "raise tangy caput batch hatch latch match watch".split()


@pytest.mark.parametrize("scorer", [EntropyScorer, WorstCaseScorer])
@pytest.mark.parametrize("pool", [CandidatesPool, AllWordsPool])
def test_endgame_one_and_two_candidates(pool, scorer):
    words, table = tiny(["fjord", "gawky", "zesty"], ["vozhd"])
    bot = GreedyBot(words, table, pool(words), scorer())
    # after a guess that leaves exactly 2 candidates, the bot guesses the alphabetical first
    for guess in words.guesses:
        groups = {}
        for a in words.answers:
            groups.setdefault(feedback_b(guess, a), []).append(a)
        for p, members in groups.items():
            if p != 242 and len(members) in (1, 2):
                assert bot.next_guess([(guess, p)]) == min(members)
