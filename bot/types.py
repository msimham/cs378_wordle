"""Shared types: the history a player sees, and the Player protocol."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

#: One (guess, feedback pattern 0..242) pair per turn, oldest first.
History = Sequence[tuple[str, int]]

#: Number of distinct feedback patterns (3 colors ** 5 positions).
NUM_PATTERNS = 243

#: Pattern meaning "all five letters green".
SOLVED = 242


class Player(Protocol):
    """Anything that can take a turn in a race: the greedy bot, the baseline, a scripted client."""

    def next_guess(self, history: History) -> str: ...
