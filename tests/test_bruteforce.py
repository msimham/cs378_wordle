"""Tiny word lists: compare the bot with plain-Python references (design §11.5)."""

from __future__ import annotations

import math
import random
from collections import Counter
from functools import lru_cache

import pytest

from bot.greedy import GreedyBot
from bot.patterns import feedback_b
from bot.pools import POOLS
from bot.scorers import SCORERS
from tests.conftest import play, tiny


def _cases(n_cases=12, seed=99):
    from bot.wordlists import WordLists

    real = WordLists.load()
    rng = random.Random(seed)
    for _ in range(n_cases):
        answers = rng.sample(real.answers, rng.randrange(6, 13))
        extra = rng.sample(real.guesses, 15)
        yield answers, extra


CASES = list(_cases())


def ref_choice(words, candidates, pool, scorer):
    """Plain-Python greedy step with the written tie rule; no NumPy, no table."""
    if len(candidates) <= 2:
        return min(candidates)
    pool_words = sorted(candidates) if pool == "candidates" else list(words.guesses)
    n = len(candidates)
    best = None
    for g in pool_words:  # alphabetical
        sizes = sorted(Counter(feedback_b(g, a) for a in candidates).values())
        if scorer == "entropy":
            score = math.log2(n) - math.fsum(c * math.log2(c) for c in sizes) / n
        else:
            score = -max(sizes)
        key = (score, g in candidates)  # higher score, then candidate; ties keep earliest
        if best is None or key > best[0]:
            best = (key, g)
    return best[1]


@pytest.mark.parametrize("answers,extra", CASES)
@pytest.mark.parametrize("pool", sorted(POOLS))
@pytest.mark.parametrize("scorer", sorted(SCORERS))
def test_bot_matches_python_reference(answers, extra, pool, scorer):
    words, table = tiny(answers, extra)
    bot = GreedyBot(words, table, POOLS[pool](words), SCORERS[scorer]())
    for answer in words.answers:
        history = []
        candidates = list(words.answers)
        while True:
            g = bot.next_guess(history)
            assert g == ref_choice(words, candidates, pool, scorer), (answer, history)
            p = feedback_b(g, answer)
            history.append((g, p))
            if p == 242:
                break
            candidates = [a for a in candidates if feedback_b(g, a) == p]


def optimal_total(words) -> int:
    """Exhaustive minimum total guesses to solve every answer (any allowed guess)."""

    @lru_cache(maxsize=None)
    def cost(cands: frozenset[str]) -> int:
        if len(cands) == 1:
            return 1
        best = math.inf
        for g in words.guesses:
            groups: dict[int, list[str]] = {}
            for a in cands:
                groups.setdefault(feedback_b(g, a), []).append(a)
            if len(groups) == 1 and g not in cands:
                continue  # no progress
            total = len(cands) + sum(
                cost(frozenset(m)) for p, m in groups.items() if p != 242
            )
            best = min(best, total)
        return best

    return cost(frozenset(words.answers))


@pytest.mark.parametrize("answers,extra", CASES[:8])
def test_greedy_never_beats_exhaustive_optimum(answers, extra):
    words, table = tiny(answers, extra)
    opt = optimal_total(words)
    for pool in sorted(POOLS):
        bot = GreedyBot(words, table, POOLS[pool](words), SCORERS["entropy"]())
        total = sum(len(play(bot, a, feedback_b)) for a in words.answers)
        assert total >= opt, (pool, total, opt)
