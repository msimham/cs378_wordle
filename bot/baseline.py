"""RandomCandidateBot: guesses a "random" still-possible word, reproducibly.

The choice is SHA-256 of (seed, history), not a random generator, so the same history always
gives the same guess regardless of game order, process, or Python/NumPy version.
"""

from __future__ import annotations

import hashlib

from bot.candidates import CandidateFilter
from bot.patterns import PatternTable
from bot.types import History
from bot.wordlists import WordLists


def _index(seed: int, history: History, n: int) -> int:
    key = f"{seed}|" + "|".join(f"{g}:{int(p)}" for g, p in history)
    digest = hashlib.sha256(key.encode()).digest()
    return int.from_bytes(digest[:8], "big") % n


class RandomCandidateBot:
    def __init__(self, words: WordLists, table: PatternTable, seed: int) -> None:
        self._words = words
        self._filter = CandidateFilter(words, table)
        self._seed = seed

    def next_guess(self, history: History) -> str:
        cols = self._filter.filter(history)
        return self._words.answers[cols[_index(self._seed, history, len(cols))]]
