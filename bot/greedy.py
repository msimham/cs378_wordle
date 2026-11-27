"""GreedyBot: one-step lookahead. Score every guess in the pool, pick the best.

The bot stores no per-game state: every call rebuilds the candidates from the history it is
given. The memo caches results of that pure function, so it can never change a result.
"""

from __future__ import annotations

import numpy as np

from bot.candidates import CandidateFilter
from bot.partition import partition_counts
from bot.patterns import PatternTable
from bot.pools import GuessPool
from bot.scorers import Scorer
from bot.selection import pick_best
from bot.types import History
from bot.wordlists import WordLists


class GreedyBot:
    def __init__(
        self,
        words: WordLists,
        table: PatternTable,
        pool: GuessPool,
        scorer: Scorer,
        *,
        memo_size: int = 50_000,
    ) -> None:
        self._words = words
        self._table = table
        self._filter = CandidateFilter(words, table)
        self._pool = pool
        self._scorer = scorer
        self._memo_size = memo_size
        self._memo: dict[tuple[tuple[str, int], ...], str] = {}
        self._opener = self._choose(np.arange(len(words.answers), dtype=np.int32))

    @property
    def opener(self) -> str:
        return self._opener

    def next_guess(self, history: History) -> str:
        key = tuple((g, int(p)) for g, p in history)
        if not key:
            return self._opener
        hit = self._memo.get(key)
        if hit is not None:
            return hit
        guess = self._choose(self._filter.filter(key))
        if self._memo_size > 0:
            if len(self._memo) >= self._memo_size:
                self._memo.clear()
            self._memo[key] = guess
        return guess

    def _choose(self, cols: np.ndarray) -> str:
        answers = self._words.answers
        if len(cols) <= 2:  # same result as the general rule (design §4.6), without the work
            return answers[cols[0]]
        rows = self._pool.rows(cols)
        is_cand_row = np.zeros(len(self._words.guesses), dtype=bool)
        is_cand_row[self._words.answer_rows[cols]] = True
        n = len(cols)
        scores = np.concatenate(
            [self._scorer.score(block, n) for block in partition_counts(self._table, rows, cols)]
        )
        return self._words.guesses[pick_best(rows, scores, is_cand_row[rows])]
