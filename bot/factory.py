"""BotSpec and make_bot: the only place that maps names and paths to concrete objects."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from bot.baseline import RandomCandidateBot
from bot.greedy import GreedyBot
from bot.patterns import DEFAULT_CACHE_DIR, PatternTable
from bot.pools import POOLS
from bot.scorers import SCORERS
from bot.types import Player
from bot.wordlists import DATA_DIR, WordLists


@dataclass(frozen=True)
class BotSpec:
    kind: Literal["greedy", "random"] = "greedy"
    pool: str = "all"
    scorer: str = "entropy"
    seed: int = 0
    memo: bool = True  # results are identical either way; off only to time real moves
    data_dir: Path = DATA_DIR
    cache_dir: Path = DEFAULT_CACHE_DIR

    def __post_init__(self) -> None:
        if self.kind not in ("greedy", "random"):
            raise ValueError(f"unknown bot kind {self.kind!r}")
        if self.pool not in POOLS:
            raise ValueError(f"unknown pool {self.pool!r}; choose from {sorted(POOLS)}")
        if self.scorer not in SCORERS:
            raise ValueError(f"unknown scorer {self.scorer!r}; choose from {sorted(SCORERS)}")


def make_bot(
    spec: BotSpec, words: WordLists | None = None, table: PatternTable | None = None
) -> Player:
    words = words if words is not None else WordLists.load(spec.data_dir)
    table = table if table is not None else PatternTable.load(words, spec.cache_dir)
    if spec.kind == "random":
        return RandomCandidateBot(words, table, spec.seed)
    return GreedyBot(
        words, table, POOLS[spec.pool](words), SCORERS[spec.scorer](),
        memo_size=50_000 if spec.memo else 0,
    )
