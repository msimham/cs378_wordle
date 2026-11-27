"""The checks on A's code: they must pass on correct code and catch broken code."""

from __future__ import annotations

import random

import pytest

from bot.patterns import feedback_b
from checks import allpairs, ref_ranker, selby_replay, sums
from checks.mutants import MUTANTS
from checks.ref_ranker import PlayerResult as P
from tests.conftest import tiny


@pytest.fixture(scope="module")
def selby_paths():
    return selby_replay.parse(selby_replay.TREE.read_text().splitlines())


def test_selby_replay_passes_on_correct_feedback(selby_paths, words):
    r = selby_replay.replay(selby_paths, feedback_b, words.answers)
    assert r.ok and r.total_guesses == 7920 and r.answers == 2315


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_every_mutant_is_caught_by_both_checks(selby_paths, words, table, name):
    fb = MUTANTS[name]
    assert not selby_replay.replay(selby_paths, fb, words.answers).ok
    rng = random.Random(3)
    m = table.matrix
    pairs = [(rng.randrange(12972), rng.randrange(2315)) for _ in range(200_000)]
    assert any(fb(words.guesses[r], words.answers[c]) != m[r, c] for r, c in pairs)


def test_selby_replay_reports_missing_answers(selby_paths, words):
    r = selby_replay.replay(selby_paths[:-1], feedback_b, words.answers)
    assert not r.ok and any("missing" in p for p in r.problems)


@pytest.mark.parametrize("bad", ["salet BBBBB2", "salet BBBQB1 x GGGGG2", "salet BBBBB1 x YYYYY2"])
def test_selby_parser_rejects_malformed(bad):
    with pytest.raises(ValueError):
        selby_replay.parse([bad])


def test_allpairs_on_tiny_lists_and_worker_counts():
    words, _ = tiny(["speed", "eerie", "geese", "crane"], ["aaaaa", "lemma"])
    assert allpairs.check(feedback_b, words, workers=1).ok
    bad = MUTANTS["M3 yellows right to left"]
    one = allpairs.check(bad, words, workers=1)
    assert not one.ok and one.examples


def test_sums_are_current():
    assert sums.verify() == []


# ------------------------------------------------------------------ reference ranker


def test_draw_rule_examples():
    race = [P("alice", False, True, 4, 50.0), P("bot", True, True, 4, 0.2),
            P("bob", False, True, 5, 30.0), P("carol", False, False, 6, None)]
    assert ref_ranker.rank(race, "draw") == [["alice", "bot"], ["bob"], ["carol"]]
    assert ref_ranker.winners(race, "draw") == ["alice", "bot"]


def test_time_tiebreak_gives_bot_the_tie():
    race = [P("alice", False, True, 4, 50.0), P("bot", True, True, 4, 0.2)]
    assert ref_ranker.rank(race, "guesses_then_time") == [["bot"], ["alice"]]
    assert ref_ranker.rank(race, "draw") == [["alice", "bot"]]


def test_clock_rule_and_no_winner():
    race = [P("alice", False, True, 2, 90.0), P("bob", False, True, 5, 20.0)]
    assert ref_ranker.rank(race, "clock") == [["bob"], ["alice"]]
    assert ref_ranker.winners([P("a", False, False, 6, None)], "draw") == []


def test_disconnected_after_solving_keeps_solve():
    race = [P("alice", False, True, 3, 40.0, disconnected=True), P("bot", True, True, 4, 0.3)]
    assert ref_ranker.winners(race, "draw") == ["alice"]
