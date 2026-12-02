"""DuelBot: the Double Edge player (docs/double_edge_design.md §I.4.1).

Each guess is scored on both secrets. For every guess g in the pool:

    gain(g)  = entropy of the split of C_theirs by g           (partition_counts + Scorer)
    leak(g)  = log2|C_mine| - log2|{w in C_mine : table[g, w] == table[g, my_secret]}|
    score(g) = gain(g) - leak_weight * leak(g)                  (pick_best breaks ties)

C_theirs / C_mine are the answers consistent with every shown pattern on the opponent's /
the bot's own word (C_mine is the bot's public candidates, R8). The leak is exact, not
expected: the bot knows its own secret, so it knows which group the opponent will see.

Endgame rules, applied first and in this order:
  1. |C_theirs| == 1: guess it (that wins now).
  2. |C_mine| == 1 (the opponent can win next turn): ignore the leak and guess the candidate
     in C_theirs with the highest gain, the best chance of winning this turn.

With leak_weight == 0 and |C_mine| > 1 the bot picks exactly what GreedyBot picks on the
same candidates: the same pool, partition, scorer and tie-break, and no leak term at all
(not "0 * leak", so the scores are bit-identical).

The bot never guesses a word already played (design §I.4.1), nor, when some guess would
tell it something about the opponent's word, a guess that tells it nothing (gain 0). With
λ > 0 such a "blank" guess scores exactly 0 and leaks nothing, so it beat every useful
guess once each useful one leaked more than it gained: the bot stalled, playing ABBEY,
ABIDE, ABLED… with DONUT/DONGS left (found with vocab="scowl60"; tests/test_vocab.py).

Vocabulary: C_theirs and C_mine range over `words.answers`. With the default lists that is
the game's 2,315 answers. With vocab="scowl60" it is SCOWL 60 ∪ the answers (about 5,100
everyday words): the bot treats every one as a possible secret and, with pool="vocab",
guesses only from them, like a regular player who doesn't know the answer list. The game's
own rules are unchanged; only `secret_words` (the bot's own secret) must be real answers.

Stateless like GreedyBot: every call rebuilds both candidate sets from the history. The memo
is keyed by (my_secret, history) and caches a pure function.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from bot.candidates import CandidateFilter
from bot.partition import partition_counts
from bot.patterns import PatternTable
from bot.pools import GuessPool
from bot.scorers import Scorer
from bot.selection import pick_best
from bot.types import SOLVED
from bot.wordlists import WordLists

#: One entry per legal guess, oldest first: (word, pattern on MY secret, pattern on THEIR
#: secret). A pattern is None only when it was hidden from this player (phase 2 Smoke).
DuelHistory = Sequence[tuple[str, int | None, int | None]]

#: λ for the "careful" style, chosen by D5's tournament (DECISIONS.md D5, python -m bench.duel):
#: the highest points rate against λ = 0 (0.797, 95% interval 0.758–0.837).
CAREFUL_LEAK_WEIGHT = 2.0
#: Smoke (R7) when hiding this guess's colors on its own word is worth at least this many
#: bits: the leak-free best guess's gain minus the careful choice's score.
SMOKE_MIN_BITS = 1.0
STYLES: dict[str, float] = {"plain": 0.0, "careful": CAREFUL_LEAK_WEIGHT}


class DuelPlayer(Protocol):
    def choose_secret(self, seed: int) -> str: ...

    def next_move(self, my_secret: str, history: DuelHistory) -> str: ...


def _shown(history: DuelHistory, side: int) -> list[tuple[str, int]]:
    """The (guess, pattern) pairs shown for one secret (side 1 = mine, 2 = theirs).

    Hidden (None) patterns are skipped. Only guesses up to the first all-green are kept: on
    the bot's own word a later guess can follow it (guessing your own word isn't a win), and
    after an all-green that word is the only candidate anyway.
    """
    out: list[tuple[str, int]] = []
    for entry in history:
        p = entry[side]
        if p is None:
            continue
        out.append((entry[0], int(p)))
        if p == SOLVED:
            break
    return out


class DuelBot:
    def __init__(
        self,
        words: WordLists,
        table: PatternTable,
        pool: GuessPool,
        scorer: Scorer,
        *,
        leak_weight: float = 0.0,
        memo_size: int = 50_000,
        secret_words: Sequence[str] | None = None,
    ) -> None:
        if not (math.isfinite(leak_weight) and leak_weight >= 0):
            raise ValueError(f"leak_weight must be a finite number >= 0, got {leak_weight!r}")
        self._words = words
        self._matrix = table.matrix
        self._table = table
        self._filter = CandidateFilter(words, table)
        self._pool = pool
        self._scorer = scorer
        self.leak_weight = float(leak_weight)
        self._col = {a: i for i, a in enumerate(words.answers)}
        # The game's answers: what the bot may hide. Default: its own candidate list.
        self._secret_words = tuple(sorted(secret_words)) if secret_words else words.answers
        if missing := [w for w in self._secret_words if w not in self._col]:
            raise ValueError(f"secret words outside the bot's vocabulary: {missing[:5]}")
        self._memo_size = memo_size
        self._memo: dict[tuple, str] = {}
        self._opening_gain: NDArray[np.float64] | None = None  # gain with nothing shown

    # ------------------------------------------------------------------ protocol

    def choose_secret(self, seed: int) -> str:
        """A seeded pick from the answers: SHA-256 of the seed, no random generator."""
        digest = hashlib.sha256(f"duel-secret|{seed}".encode()).digest()
        answers = self._secret_words
        return answers[int.from_bytes(digest[:8], "big") % len(answers)]

    def next_move(self, my_secret: str, history: DuelHistory) -> str:
        return self.next_action(my_secret, history)[0]

    def next_action(self, my_secret: str, history: DuelHistory,
                    can_smoke: bool = False) -> tuple[str, bool]:
        """(guess, smoke first?). With can_smoke and λ > 0 the bot may Smoke (R7): then its
        guess's colors on its own word are hidden, so it plays the best guess ignoring the leak.
        It smokes when that beats the careful choice by SMOKE_MIN_BITS. History entries for
        its own smoked guesses must carry None as the pattern on its word (it wasn't shown)."""
        if my_secret not in self._col:
            raise ValueError(f"secret {my_secret!r} is not one of the answers")
        key = (my_secret, tuple((g, m, t) for g, m, t in history), can_smoke)
        hit = self._memo.get(key)
        if hit is not None:
            return hit
        action = self._choose(my_secret, key[1], can_smoke)
        if self._memo_size > 0:
            if len(self._memo) >= self._memo_size:
                self._memo.clear()
            self._memo[key] = action
        return action

    # ------------------------------------------------------------------ the pure function

    def candidates(self, history: DuelHistory) -> tuple[NDArray[np.int32], NDArray[np.int32]]:
        """(C_mine, C_theirs) as sorted answer columns."""
        return (self._filter.filter(_shown(history, 1)), self._filter.filter(_shown(history, 2)))

    def leak(self, my_secret: str, history: DuelHistory, rows: NDArray[np.int32],
             chunk_rows: int = 2048) -> NDArray[np.float64]:
        """Exact bits each guess row would reveal about my_secret, given the history."""
        cols_m, _ = self.candidates(history)
        return self._leak(self._col[my_secret], cols_m, rows, chunk_rows)

    def _choose(self, my_secret: str, history: DuelHistory,
                can_smoke: bool = False) -> tuple[str, bool]:
        words = self._words
        cols_m, cols_t = self.candidates(history)
        if len(cols_t) == 1:  # endgame rule 1: it wins now
            return words.answers[cols_t[0]], False
        if len(cols_m) == 1:  # endgame rule 2: the opponent can win next turn
            return self._best_candidate(cols_t), False
        if self.leak_weight == 0 and len(cols_t) <= 2:
            # GreedyBot's shortcut; equals the general rule
            return words.answers[cols_t[0]], False
        rows = self._pool.rows(cols_t)
        gain = self._gain(rows, cols_t, opening=not _shown(history, 2))
        scores = gain
        if self.leak_weight != 0:
            scores = scores - self.leak_weight * self._leak(
                self._col[my_secret], cols_m, rows)
        # Never repeat a word: it shows nothing new, scores exactly 0, and with λ > 0 it could
        # beat every useful guess (a stall). With λ = 0 a useful guess always scores above 0,
        # so this never changes a plain move.
        played = np.array([words.row_of(g) for g, _, _ in history], dtype=np.int32)
        if len(played):
            scores = np.where(np.isin(rows, played), -np.inf, scores)
        # Never a blank guess while a useful one exists. With λ = 0 a blank scores 0 and a
        # useful guess more, so this never changes a plain move.
        if self.leak_weight != 0:
            useful = gain > 0
            if useful.any():
                scores = np.where(useful, scores, -np.inf)
        is_cand_row = np.zeros(len(words.guesses), dtype=bool)
        is_cand_row[words.answer_rows[cols_t]] = True
        best = pick_best(rows, scores, is_cand_row[rows])  # a guess row, not an index
        if can_smoke and self.leak_weight != 0:
            plain = gain if not len(played) else np.where(np.isin(rows, played), -np.inf, gain)
            free = pick_best(rows, plain, is_cand_row[rows])
            at = np.searchsorted(rows, [free, best])  # rows is sorted
            if plain[at[0]] - scores[at[1]] >= SMOKE_MIN_BITS:
                return words.guesses[free], True
        return words.guesses[best], False

    def _best_candidate(self, cols_t: NDArray[np.int32]) -> str:
        """The candidate in C_theirs with the highest gain; ties by pick_best (alphabetical)."""
        rows = self._words.answer_rows[cols_t]
        scores = self._gain(rows, cols_t, opening=False)
        return self._words.guesses[pick_best(rows, scores, np.ones(len(rows), dtype=bool))]

    def _gain(self, rows: NDArray[np.int32], cols_t: NDArray[np.int32],
              *, opening: bool) -> NDArray[np.float64]:
        if opening:
            # Nothing shown on their word yet: the candidates are all answers and the rows are
            # the pool's, the same for every secret and every call. Compute it once.
            if self._opening_gain is None:
                self._opening_gain = self._gain(rows, cols_t, opening=False)
            return self._opening_gain
        n = len(cols_t)
        return np.concatenate(
            [self._scorer.score(b, n) for b in partition_counts(self._table, rows, cols_t)]
        )

    def _leak(self, secret_col: int, cols_m: NDArray[np.int32], rows: NDArray[np.int32],
              chunk_rows: int = 2048) -> NDArray[np.float64]:
        m = self._matrix
        n = len(cols_m)
        full = n == m.shape[1]
        same = np.empty(len(rows), dtype=np.int64)
        for start in range(0, len(rows), chunk_rows):
            r = rows[start : start + chunk_rows]
            sub = m[r] if full else m[np.ix_(r, cols_m)]
            same[start : start + len(r)] = (sub == m[r, secret_col][:, None]).sum(axis=1)
        # my_secret is in C_mine, so same >= 1 and the log is finite.
        return math.log2(n) - np.log2(same.astype(np.float64))
