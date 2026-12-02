"""Guess pools: which words the bot may guess, given the current candidates."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from bot.wordlists import WordLists


class GuessPool(Protocol):
    name: str

    def rows(self, candidate_cols: NDArray[np.int32]) -> NDArray[np.int32]: ...


class CandidatesPool:
    """Only words that could still be the answer."""

    name = "candidates"

    def __init__(self, words: WordLists) -> None:
        self._answer_rows = words.answer_rows

    def rows(self, candidate_cols: NDArray[np.int32]) -> NDArray[np.int32]:
        return self._answer_rows[candidate_cols]  # sorted, because both lists are sorted


class AllWordsPool:
    """Any of the allowed guesses."""

    name = "all"

    def __init__(self, words: WordLists) -> None:
        self._rows = np.arange(len(words.guesses), dtype=np.int32)

    def rows(self, candidate_cols: NDArray[np.int32]) -> NDArray[np.int32]:
        return self._rows


class VocabPool:
    """Any word in the bot's vocabulary (`words.answers`), whether or not it still fits.

    With vocab="scowl60" that is the everyday words a person would guess with: the bot
    never opens with SOARE or ROILY. Every remaining candidate is in it, so the bot can
    always type the word it has narrowed down to."""

    name = "vocab"

    def __init__(self, words: WordLists) -> None:
        self._rows = words.answer_rows  # sorted, because both lists are sorted

    def rows(self, candidate_cols: NDArray[np.int32]) -> NDArray[np.int32]:
        return self._rows


POOLS: dict[str, Callable[[WordLists], GuessPool]] = {
    "candidates": CandidatesPool,
    "all": AllWordsPool,
    "vocab": VocabPool,
}
