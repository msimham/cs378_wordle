"""A's feedback against B's table on every guess-answer pair (design §8.1a).

The proposal's claim: "a second, independently written feedback function must agree on all
30 million guess-answer pairs". Blocks of guess rows run in parallel; the report is sorted,
so it is identical for any number of workers.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np

from bot.patterns import PatternTable, decode
from bot.wordlists import WordLists

Feedback = Callable[[str, str], int]
PER_BLOCK_LIMIT = 20

_w: dict = {}


def _init(feedback: Feedback, words: WordLists | None) -> None:
    _w["feedback"] = feedback
    _w["words"] = words if words is not None else WordLists.load()
    _w["matrix"] = PatternTable.load(_w["words"]).matrix


def _block(bounds: tuple[int, int]) -> tuple[int, list[tuple[int, int, int, int]]]:
    lo, hi = bounds
    fb, words, m = _w["feedback"], _w["words"], _w["matrix"]
    answers = words.answers
    count, found = 0, []
    for r in range(lo, hi):
        g = words.guesses[r]
        row = m[r]
        a_vals = np.fromiter((fb(g, a) for a in answers), dtype=np.int16, count=len(answers))
        bad = np.flatnonzero(a_vals != row)
        count += len(bad)
        for c in bad[: max(0, PER_BLOCK_LIMIT - len(found))]:
            found.append((r, int(c), int(a_vals[c]), int(row[c])))
    return count, found


@dataclass
class AllPairsReport:
    pairs: int
    mismatches: int
    examples: list[str]

    @property
    def ok(self) -> bool:
        return self.mismatches == 0


def check(feedback: Feedback, words: WordLists | None = None, workers: int | None = None,
          n_blocks: int = 64) -> AllPairsReport:
    w = words if words is not None else WordLists.load()
    n_g = len(w.guesses)
    step = -(-n_g // n_blocks)
    blocks = [(lo, min(lo + step, n_g)) for lo in range(0, n_g, step)]
    workers = workers or os.cpu_count() or 1
    if workers == 1:
        _init(feedback, w)
        parts = [_block(b) for b in blocks]
    else:
        # pass words only for non-default lists; workers load the committed lists themselves
        with ProcessPoolExecutor(workers, initializer=_init,
                                 initargs=(feedback, words)) as ex:
            parts = list(ex.map(_block, blocks))
    total = sum(c for c, _ in parts)
    rows = sorted(x for _, found in parts for x in found)[:PER_BLOCK_LIMIT]
    examples = [
        f"{w.guesses[r]} {w.answers[c]}  A={decode(a)} ({a})  B={decode(b)} ({b})"
        for r, c, a, b in rows
    ]
    return AllPairsReport(pairs=n_g * len(w.answers), mismatches=total, examples=examples)
