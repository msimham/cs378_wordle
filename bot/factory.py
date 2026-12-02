"""BotSpec and make_bot: the only place that maps names and paths to concrete objects."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from bot.baseline import RandomCandidateBot
from bot.duel import DuelBot, DuelPlayer
from bot.greedy import GreedyBot
from bot.patterns import DEFAULT_CACHE_DIR, PatternTable
from bot.pools import POOLS
from bot.scorers import SCORERS
from bot.types import Player
from bot.wordlists import DATA_DIR, VOCABS, WordLists


@dataclass(frozen=True)
class BotSpec:
    kind: Literal["greedy", "random", "duel"] = "greedy"
    pool: str = "all"
    scorer: str = "entropy"
    seed: int = 0
    memo: bool = True  # results are identical either way; off only to time real moves
    data_dir: Path = DATA_DIR
    cache_dir: Path = DEFAULT_CACHE_DIR
    leak_weight: float = 0.0  # Double Edge only (kind="duel"): score = gain - leak_weight * leak
    # Double Edge only: "scowl60" = the bot doesn't know the answer list. Its possible secrets
    # are SCOWL 60 ∪ answers, and it guesses only from them (pool="vocab").
    vocab: str = "answers"

    def __post_init__(self) -> None:
        if self.kind not in ("greedy", "random", "duel"):
            raise ValueError(f"unknown bot kind {self.kind!r}")
        if not (math.isfinite(self.leak_weight) and self.leak_weight >= 0):
            raise ValueError(f"leak_weight must be a finite number >= 0, got {self.leak_weight!r}")
        if self.leak_weight != 0 and self.kind != "duel":
            raise ValueError("leak_weight applies only to kind='duel'")
        if self.vocab not in VOCABS:
            raise ValueError(f"unknown vocab {self.vocab!r}; choose from {list(VOCABS)}")
        if self.vocab != "answers" and self.kind != "duel":
            raise ValueError("vocab applies only to kind='duel'")
        if self.vocab != "answers" and self.pool == "all":
            raise ValueError("vocab='scowl60' with pool='all' would guess words like SOARE; "
                             "use pool='vocab'")
        if self.pool not in POOLS:
            raise ValueError(f"unknown pool {self.pool!r}; choose from {sorted(POOLS)}")
        if self.scorer not in SCORERS:
            raise ValueError(f"unknown scorer {self.scorer!r}; choose from {sorted(SCORERS)}")


def make_bot(
    spec: BotSpec, words: WordLists | None = None, table: PatternTable | None = None
) -> Player | DuelPlayer:
    """A race Player for kind greedy/random; a DuelPlayer (DuelBot) for kind duel.

    For vocab != "answers", words/table built for the default lists are replaced by the
    vocabulary's own (its table is a different, larger matrix)."""
    secret_words = None
    if spec.vocab != "answers":
        game = WordLists.load(spec.data_dir)
        secret_words = game.answers
        mine = WordLists.load(spec.data_dir, vocab=spec.vocab)
        if words is None or words.fingerprint() != mine.fingerprint():
            words, table = mine, None
    words = words if words is not None else WordLists.load(spec.data_dir)
    table = table if table is not None else PatternTable.load(words, spec.cache_dir)
    if spec.kind == "random":
        return RandomCandidateBot(words, table, spec.seed)
    if spec.kind == "duel":
        return DuelBot(
            words, table, POOLS[spec.pool](words), SCORERS[spec.scorer](),
            leak_weight=spec.leak_weight, memo_size=50_000 if spec.memo else 0,
            secret_words=secret_words,
        )
    return GreedyBot(
        words, table, POOLS[spec.pool](words), SCORERS[spec.scorer](),
        memo_size=50_000 if spec.memo else 0,
    )
