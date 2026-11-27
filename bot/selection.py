"""pick_best: the tie-break rule, in one place."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def pick_best(
    rows: NDArray[np.int32], scores: NDArray[np.float64], is_candidate: NDArray[np.bool_]
) -> int:
    """Highest score; among exact ties prefer a still-possible answer; then the lowest row.

    `rows` must be sorted ascending (row order is alphabetical order), so the first tied
    index is the alphabetically first word. Exact `==` is safe because scorers produce
    bit-identical scores for equal splits.
    """
    tied = scores == scores.max()
    preferred = tied & is_candidate
    pick = preferred if preferred.any() else tied
    return int(rows[np.flatnonzero(pick)[0]])
