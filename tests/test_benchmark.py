"""Full 2,315-answer runs against the regression targets (pytest -m slow)."""

from __future__ import annotations

import pytest

from bench.report import OPTIMUM_TOTAL, build_results
from bench.runner import run_benchmark
from bot.factory import BotSpec

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def full(words):
    cache = {}

    def get(**kw):
        key = tuple(sorted(kw.items()))
        if key not in cache:
            games, _ = run_benchmark(BotSpec(**kw), list(words.answers), "b")
            cache[key] = build_results({}, games)
        return cache[key]

    return get


def test_all_pool_targets(full):
    s = full(pool="all")["summary"]
    assert s["opener"] == "soare"
    assert s["total_guesses"] == 8020  # avg 3.4644 (prototype reported 3.465)
    assert s["max"] == 6 and s["failures"] == [] and s["unsolved"] == []


def test_candidates_pool_targets(full):
    r = full(pool="candidates")
    s = r["summary"]
    assert s["opener"] == "raise"
    assert s["total_guesses"] == 8332  # avg 3.5991 (prototype: 3.599)
    assert s["max"] == 8 and len(s["failures"]) == 11
    watch = next(g for g in r["games"] if g["answer"] == "watch")
    assert watch["guesses"] == "raise tangy caput batch hatch latch match watch".split()


@pytest.mark.parametrize("kw", [{"pool": "all"}, {"pool": "candidates"},
                                {"kind": "random", "seed": 0}])
def test_floor(full, kw):
    assert full(**kw)["summary"]["total_guesses"] >= OPTIMUM_TOTAL


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_beats_baseline(full, seed):
    greedy = full(pool="all")["summary"]["total_guesses"]
    assert greedy < full(kind="random", seed=seed)["summary"]["total_guesses"]
