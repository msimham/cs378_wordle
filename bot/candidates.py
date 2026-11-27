"""CandidateFilter: turn a history into the sorted answer columns still possible."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from bot.patterns import PatternTable
from bot.types import NUM_PATTERNS, SOLVED, History
from bot.wordlists import WordLists


class CandidateFilter:
    def __init__(self, words: WordLists, table: PatternTable) -> None:
        self._words = words
        self._matrix = table.matrix
        self._all = np.arange(len(words.answers), dtype=np.int32)

    def filter(self, history: History) -> NDArray[np.int32]:
        """Answer columns consistent with every (guess, pattern); sorted ascending.

        Raises ValueError for an unknown guess, a pattern outside 0..242, a move after the
        game was solved, or a history no answer is consistent with.
        """
        cols = self._all
        for turn, (guess, pattern) in enumerate(history):
            row = self._words.row_of(guess)
            if not isinstance(pattern, (int, np.integer)) or not 0 <= pattern < NUM_PATTERNS:
                raise ValueError(f"turn {turn + 1}: pattern {pattern!r} is not an int in 0..242")
            if turn > 0 and history[turn - 1][1] == SOLVED:
                raise ValueError(f"turn {turn + 1}: the game was already solved")
            cols = cols[self._matrix[row, cols] == pattern]
        if len(cols) == 0:
            raise ValueError(f"no answer is consistent with this history: {list(history)!r}")
        return cols
