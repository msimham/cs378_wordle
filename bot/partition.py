"""partition_counts: for each guess row, how many candidates fall in each feedback group."""

from __future__ import annotations

from collections.abc import Iterator

import numpy as np
from numpy.typing import NDArray

from bot.patterns import PatternTable
from bot.types import NUM_PATTERNS


def partition_counts(
    table: PatternTable,
    rows: NDArray[np.int32],
    cols: NDArray[np.int32],
    chunk_rows: int = 2048,
) -> Iterator[NDArray[np.int64]]:
    """Yield (k, 243) int64 count blocks for consecutive chunks of `rows`, in order.

    Uses one bincount per chunk: each row's patterns are offset by 243 * (row within chunk).
    Values are cast to int32 *before* adding the offset (uint8 would wrap around), and
    minlength guarantees the reshape even when the last row lacks high patterns.
    """
    matrix = table.matrix
    full_cols = len(cols) == matrix.shape[1]
    for start in range(0, len(rows), chunk_rows):
        r = rows[start : start + chunk_rows]
        k = len(r)
        sub = matrix[r] if full_cols else matrix[np.ix_(r, cols)]
        offsets = (np.arange(k, dtype=np.int32) * NUM_PATTERNS)[:, None]
        flat = sub.astype(np.int32) + offsets
        counts = np.bincount(flat.ravel(), minlength=NUM_PATTERNS * k)
        yield counts.reshape(k, NUM_PATTERNS)
