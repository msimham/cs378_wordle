from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot.factory import BotSpec, make_bot  # noqa: E402
from bot.patterns import PatternTable  # noqa: E402
from bot.wordlists import WordLists  # noqa: E402


@pytest.fixture(scope="session")
def words() -> WordLists:
    return WordLists.load()


@pytest.fixture(scope="session")
def table(words) -> PatternTable:
    return PatternTable.load(words)


@pytest.fixture(scope="session")
def bots(words, table):
    """Bots are expensive to build (the `all` opener takes ~2 s), so build each once."""
    cache = {}

    def get(pool="all", scorer="entropy", kind="greedy", seed=0, memo=True):
        key = (pool, scorer, kind, seed, memo)
        if key not in cache:
            spec = BotSpec(kind=kind, pool=pool, scorer=scorer, seed=seed, memo=memo)
            cache[key] = make_bot(spec, words, table)
        return cache[key]

    return get


def tiny(answers, extra_guesses=()):
    w = WordLists.from_words(answers, extra_guesses)
    return w, PatternTable.build(w)


def play(bot, answer, feedback, max_turns=20):
    history = []
    while len(history) < max_turns:
        g = bot.next_guess(history)
        p = feedback(g, answer)
        history.append((g, p))
        if p == 242:
            break
    return history
