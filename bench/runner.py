"""Play benchmark games. Each game is a pure function of (spec, referee, answer)."""

from __future__ import annotations

import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from bench import referee as referee_mod
from bot.factory import BotSpec, make_bot
from bot.types import SOLVED, Player

from bench.referee import Feedback


@dataclass(frozen=True)
class GameResult:
    answer: str
    guesses: tuple[str, ...]
    solved: bool


def play_game(
    bot: Player,
    answer: str,
    feedback: Feedback,
    max_turns: int = 20,
    move_times: list[float] | None = None,
) -> GameResult:
    history: list[tuple[str, int]] = []
    while len(history) < max_turns:
        t0 = time.perf_counter()
        guess = bot.next_guess(history)
        if move_times is not None:
            move_times.append(time.perf_counter() - t0)
        pattern = feedback(guess, answer)
        history.append((guess, pattern))
        if pattern == SOLVED:
            return GameResult(answer, tuple(g for g, _ in history), True)
    return GameResult(answer, tuple(g for g, _ in history), False)


# ---- worker-process plumbing: each worker builds its own bot from the picklable spec


_worker: dict = {}


def _init_worker(spec: BotSpec, referee_name: str, max_turns: int) -> None:
    _worker["bot"] = make_bot(spec)
    _worker["feedback"] = referee_mod.resolve(referee_name)[1]
    _worker["max_turns"] = max_turns


def _play_chunk(answers: Sequence[str]) -> tuple[list[GameResult], list[float]]:
    times: list[float] = []
    results = [
        play_game(_worker["bot"], a, _worker["feedback"], _worker["max_turns"], times)
        for a in answers
    ]
    return results, times


def run_benchmark(
    spec: BotSpec,
    answers: Sequence[str],
    referee_name: str,
    *,
    workers: int = 1,
    max_turns: int = 20,
) -> tuple[list[GameResult], list[float]]:
    """Results in the same order as `answers`, plus per-move times (seconds)."""
    if workers <= 1:
        _init_worker(spec, referee_name, max_turns)
        return _play_chunk(answers)
    n_chunks = workers * 4
    size = -(-len(answers) // n_chunks)
    chunks = [answers[i : i + size] for i in range(0, len(answers), size)]  # contiguous
    results: list[GameResult] = []
    times: list[float] = []
    with ProcessPoolExecutor(
        workers, initializer=_init_worker, initargs=(spec, referee_name, max_turns)
    ) as ex:
        for part, part_times in ex.map(_play_chunk, chunks):  # map() keeps submission order
            results.extend(part)
            times.extend(part_times)
    return results, times
