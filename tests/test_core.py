"""CandidateFilter, partition_counts, scorers, pick_best."""

from __future__ import annotations

import random
from collections import Counter

import numpy as np
import pytest

from bot.candidates import CandidateFilter
from bot.partition import partition_counts
from bot.patterns import feedback_b
from bot.scorers import SCORERS, EntropyScorer, WorstCaseScorer
from bot.selection import pick_best


# ------------------------------------------------------------------ CandidateFilter


def test_true_answer_never_eliminated(words, table):
    f = CandidateFilter(words, table)
    rng = random.Random(1234)
    for _ in range(300):
        answer = rng.choice(words.answers)
        history = []
        for _ in range(rng.randrange(1, 5)):
            g = rng.choice(words.guesses)
            history.append((g, feedback_b(g, answer)))
            if history[-1][1] == 242:
                break
        cols = f.filter(history)
        assert answer in {words.answers[c] for c in cols}
        assert np.all(np.diff(cols) > 0)


def test_filter_matches_brute_force(words, table):
    f = CandidateFilter(words, table)
    history = [("soare", feedback_b("soare", "watch")), ("clint", feedback_b("clint", "watch"))]
    expected = [a for a in words.answers if all(feedback_b(g, a) == p for g, p in history)]
    assert [words.answers[c] for c in f.filter(history)] == expected


@pytest.mark.parametrize(
    "history,match",
    [
        ([("zzzzz", 0)], "not a valid guess"),
        ([("soare", 243)], "0..242"),
        ([("soare", -1)], "0..242"),
        ([("soare", "3")], "0..242"),
        ([("crane", 242), ("soare", 0)], "already solved"),
        ([("soare", 0), ("soare", 1)], "no answer is consistent"),
    ],
)
def test_filter_rejects_bad_history(words, table, history, match):
    with pytest.raises(ValueError, match=match):
        CandidateFilter(words, table).filter(history)


# ------------------------------------------------------------------ partition_counts


def test_partition_counts_match_counter(words, table):
    rng = np.random.default_rng(0)
    cols = np.sort(rng.choice(len(words.answers), 50, replace=False)).astype(np.int32)
    rows = np.sort(rng.choice(len(words.guesses), 300, replace=False)).astype(np.int32)
    blocks = list(partition_counts(table, rows, cols, chunk_rows=64))
    counts = np.concatenate(blocks)
    assert counts.shape == (300, 243)
    assert np.all(counts.sum(axis=1) == 50)
    for i in (0, 77, 299):
        ref = Counter(feedback_b(words.guesses[rows[i]], words.answers[c]) for c in cols)
        assert {p: n for p, n in enumerate(counts[i]) if n} == dict(ref)


@pytest.mark.parametrize("chunk", [1, 7, 2048])
def test_partition_independent_of_chunk(words, table, chunk):
    cols = np.arange(0, 2315, 37, dtype=np.int32)
    rows = np.arange(0, 12972, 101, dtype=np.int32)
    ref = np.concatenate(list(partition_counts(table, rows, cols, chunk_rows=4096)))
    got = np.concatenate(list(partition_counts(table, rows, cols, chunk_rows=chunk)))
    assert np.array_equal(ref, got)


def test_partition_shape_when_high_patterns_absent(words, table):
    # one candidate that the guess shares no letters with -> only pattern 0 occurs
    cols = np.array([words.answers.index("lucky")], dtype=np.int32)
    rows = np.array([words.row_of("soare")], dtype=np.int32)
    (block,) = partition_counts(table, rows, cols)
    assert block.shape == (1, 243) and block[0, 0] == 1


# ------------------------------------------------------------------ scorers


def test_entropy_values():
    s = EntropyScorer()
    counts = np.zeros((3, 243), dtype=np.int64)
    counts[0, :4] = 1  # four singletons: 2 bits
    counts[1, 0] = 4  # one group: 0 bits
    counts[2, [0, 1]] = 2  # two pairs: 1 bit
    assert list(s.score(counts, 4)) == [2.0, 0.0, 1.0]


def test_entropy_bit_identical_under_permutation():
    rng = np.random.default_rng(5)
    s = EntropyScorer()
    for _ in range(200):
        row = np.zeros(243, dtype=np.int64)
        idx = rng.choice(243, size=rng.integers(2, 30), replace=False)
        row[idx] = rng.integers(1, 40, size=len(idx))
        perm = rng.permutation(row)
        a, b = s.score(np.stack([row, perm]), int(row.sum()))
        assert a == b  # exact, not approximate


def test_worst_case_values():
    counts = np.zeros((1, 243), dtype=np.int64)
    counts[0, [5, 9]] = [3, 1]
    assert WorstCaseScorer().score(counts, 4)[0] == -3.0


@pytest.mark.parametrize("name", sorted(SCORERS))
def test_scorer_contract(name):
    s = SCORERS[name]()
    assert s.name == name
    even = np.zeros((1, 243), dtype=np.int64)
    even[0, :6] = 1
    lumpy = np.zeros((1, 243), dtype=np.int64)
    lumpy[0, 0] = 6
    out = s.score(np.concatenate([even, lumpy]), 6)
    assert out.dtype == np.float64 and out.shape == (2,)
    assert out[0] > out[1]  # a perfect split beats no split, for any sensible scorer


# ------------------------------------------------------------------ pick_best


def test_pick_best_prefers_candidate_on_tie():
    rows = np.array([3, 5, 8], dtype=np.int32)
    assert pick_best(rows, np.array([1.0, 2.0, 2.0]), np.array([False, False, True])) == 8


def test_pick_best_lowest_row_among_tied_candidates():
    rows = np.array([3, 5, 8], dtype=np.int32)
    assert pick_best(rows, np.array([2.0, 2.0, 2.0]), np.array([False, True, True])) == 5


def test_pick_best_lowest_tied_row_without_candidates():
    rows = np.array([3, 5, 8], dtype=np.int32)
    assert pick_best(rows, np.array([1.0, 2.0, 2.0]), np.array([True, False, False])) == 5


def test_pick_best_higher_score_beats_candidate():
    rows = np.array([3, 5], dtype=np.int32)
    assert pick_best(rows, np.array([2.0, 1.0]), np.array([False, True])) == 3
