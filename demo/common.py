"""Shared helpers for the demo scripts: colored boards and a one-time bot build."""

from __future__ import annotations

from functools import lru_cache

from bot.factory import BotSpec, make_bot
from bot.patterns import PatternTable
from bot.wordlists import WordLists
from game import rules

TILE = {rules.GRAY: "⬛", rules.YELLOW: "🟨", rules.GREEN: "🟩"}


def row(word: str, pattern: int) -> str:
    return "".join(TILE[c] for c in rules.colors(pattern)) + "  " + word.upper()


def board(history) -> str:
    return "\n".join("    " + row(w, p) for w, p in history)


@lru_cache(maxsize=None)
def words_and_table():
    words = WordLists.load()
    return words, PatternTable.load(words)


@lru_cache(maxsize=None)
def bot(pool: str = "all", kind: str = "greedy", seed: int = 0):
    words, table = words_and_table()
    return make_bot(BotSpec(kind=kind, pool=pool, seed=seed), words, table)


def banner(title: str) -> None:
    print(f"\n{'=' * 64}\n  {title}\n{'=' * 64}")
