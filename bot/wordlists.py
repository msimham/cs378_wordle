"""WordLists: the canonical vocabulary and the integer index space everything else uses.

Rows are guesses and columns are answers, both in alphabetical order, so "lowest index"
always means "alphabetically first". Nothing in the bot iterates a set or a dict to make
a choice; it only uses these sorted tuples and arrays.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

_WORD = re.compile(r"[a-z]{5}")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
# The game's files (shared with game/rules.py). allowed.txt excludes the answers;
# from_words() takes the union, giving the 12,972 legal guesses.
ANSWERS_FILE = "answers.txt"
GUESSES_FILE = "allowed.txt"

#: SHA-256 of the committed files (see data/SOURCES.md).
EXPECTED_SHA256 = {
    ANSWERS_FILE: "f40e47975cf360ff9febe7d49c8e285054d8fa3fb9644cea575922060951d6ee",
    GUESSES_FILE: "f012ef5ecdbeb94274186abcbbd5388d92bb86fe8ae0635fffcc5e9be4aa3d33",
}


def _normalize(words: Iterable[str]) -> tuple[str, ...]:
    out = set()
    for raw in words:
        w = raw.strip().lower()
        if not w:
            continue
        if not _WORD.fullmatch(w):
            raise ValueError(f"not a five-letter a-z word: {raw!r}")
        out.add(w)
    return tuple(sorted(out))


@dataclass(frozen=True)
class WordLists:
    guesses: tuple[str, ...]
    answers: tuple[str, ...]
    answer_rows: NDArray[np.int32] = field(repr=False, compare=False)
    _row: dict[str, int] = field(repr=False, compare=False)

    @classmethod
    def from_words(cls, answers: Iterable[str], guesses: Iterable[str]) -> WordLists:
        """Normalize, sort, dedupe; the guess list becomes guesses ∪ answers."""
        ans = _normalize(answers)
        if not ans:
            raise ValueError("answer list is empty")
        gss = _normalize([*guesses, *ans])
        row = {w: i for i, w in enumerate(gss)}
        answer_rows = np.array([row[w] for w in ans], dtype=np.int32)
        return cls(guesses=gss, answers=ans, answer_rows=answer_rows, _row=row)

    @classmethod
    def load(cls, data_dir: Path = DATA_DIR, *, check_hashes: bool = True) -> WordLists:
        """Load the committed lists. With check_hashes, refuse files that differ from SOURCES.md."""
        texts = {}
        for name in (ANSWERS_FILE, GUESSES_FILE):
            raw = (data_dir / name).read_bytes()
            if check_hashes and hashlib.sha256(raw).hexdigest() != EXPECTED_SHA256[name]:
                raise ValueError(f"{name} does not match the SHA-256 in data/SOURCES.md")
            texts[name] = raw.decode("ascii").splitlines()
        return cls.from_words(texts[ANSWERS_FILE], texts[GUESSES_FILE])

    def row_of(self, word: str) -> int:
        try:
            return self._row[word]
        except KeyError:
            raise ValueError(f"not a valid guess: {word!r}") from None

    def fingerprint(self) -> str:
        h = hashlib.sha256()
        h.update("\n".join(self.answers).encode())
        h.update(b"\x00")
        h.update("\n".join(self.guesses).encode())
        return h.hexdigest()
