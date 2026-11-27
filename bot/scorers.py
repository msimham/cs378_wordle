"""Scorers: turn a (k, 243) block of group sizes into k scores, higher is better.

Adding a scorer = one class with `name` and `score`, plus one SCORERS entry.
"""

from __future__ import annotations

import math
from typing import Protocol

import numpy as np
from numpy.typing import NDArray


class Scorer(Protocol):
    name: str

    def score(self, counts: NDArray[np.int64], n: int) -> NDArray[np.float64]: ...


def _clogc_table(max_n: int) -> NDArray[np.float64]:
    c = np.arange(max_n + 1, dtype=np.float64)
    out = np.zeros(max_n + 1, dtype=np.float64)
    out[1:] = c[1:] * np.log2(c[1:])
    return out


class EntropyScorer:
    """Shannon entropy of the split, in bits: H = log2(n) - sum(c log2 c) / n.

    Each row's counts are sorted before summing, so two guesses whose groups have the same
    sizes (in different pattern bins) get bit-identical scores and tie exactly.
    """

    name = "entropy"

    def __init__(self) -> None:
        self._clogc = _clogc_table(1)

    def score(self, counts: NDArray[np.int64], n: int) -> NDArray[np.float64]:
        if len(self._clogc) <= n:
            self._clogc = _clogc_table(max(n, 2 * len(self._clogc)))
        s = self._clogc[np.sort(counts, axis=1)].sum(axis=1)
        return math.log2(n) - s / n


class WorstCaseScorer:
    """Minus the largest group: prefer guesses whose unluckiest outcome leaves fewest words.

    Implemented to show the extension point; not part of the graded evidence (design §0.2).
    """

    name = "worst_case"

    def score(self, counts: NDArray[np.int64], n: int) -> NDArray[np.float64]:
        return -counts.max(axis=1).astype(np.float64)


SCORERS: dict[str, type[Scorer]] = {
    "entropy": EntropyScorer,
    "worst_case": WorstCaseScorer,
}
