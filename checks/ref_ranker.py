"""Reference ranking for race results (design §8.1c, §9.1).

Deliberately simple: each rule is a sort key. A's generated and scripted races compare the
server's standings against rank(results, rule="draw").
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Literal

Rule = Literal["draw", "guesses_then_time", "clock"]
UNSOLVED = 7  # unsolved players rank after anyone who solved in 1..6


@dataclass(frozen=True)
class PlayerResult:
    name: str
    is_bot: bool
    solved: bool
    guesses: int
    finish_time: float | None  # seconds since race start, when they solved
    disconnected: bool = False


def _score(p: PlayerResult) -> int:
    return p.guesses if p.solved else UNSOLVED


def rank(results: Sequence[PlayerResult], rule: Rule = "draw") -> list[list[str]]:
    """Standings as groups of names, best first. A group of 2+ names is a tie (a draw).

    draw               fewest guesses; equal guesses share a place; time never compared
    guesses_then_time  fewest guesses, then earliest finish (the proposal's original rule)
    clock              earliest finish among solvers; unsolved last
    """
    if rule == "draw":
        key = lambda p: (_score(p),)  # noqa: E731
    elif rule == "guesses_then_time":
        key = lambda p: (_score(p), p.finish_time if p.solved else float("inf"))  # noqa: E731
    elif rule == "clock":
        key = lambda p: (0, p.finish_time) if p.solved else (1, 0.0)  # noqa: E731
    else:
        raise ValueError(f"unknown rule {rule!r}")
    ordered = sorted(results, key=lambda p: (key(p), p.name))
    return [sorted(p.name for p in grp) for _, grp in groupby(ordered, key=key)]


def winners(results: Sequence[PlayerResult], rule: Rule = "draw") -> list[str]:
    """Everyone in first place; empty if nobody solved."""
    if not any(p.solved for p in results):
        return []
    return rank(results, rule)[0]
