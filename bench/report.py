"""Benchmark report: canonical JSON with a hash over the deterministic part."""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from collections.abc import Sequence

import numpy as np

from bench.runner import GameResult

OPTIMUM_TOTAL = 7920  # Selby / SALET: 7,920 guesses over 2,315 answers (3.4212 avg)
FULL_GAMES = 2315
MAX_GUESSES = 6


def canonical_json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=True) + "\n"


def results_sha256(results: dict) -> str:
    return hashlib.sha256(canonical_json(results).encode()).hexdigest()


def summarize(games: Sequence[GameResult]) -> dict:
    solved = [g for g in games if g.solved]
    lengths = [len(g.guesses) for g in solved]
    longest = max(lengths, default=0)
    distribution = [0] * (longest + 1)
    for n in lengths:
        distribution[n] += 1
    total = sum(len(g.guesses) for g in games)
    full = len(games) == FULL_GAMES
    return {
        "games": len(games),
        "solved": len(solved),
        "total_guesses": total,
        "average": round(total / len(games), 4) if games else None,
        "max": longest,
        "distribution": distribution,
        "failures": sorted(g.answer for g in solved if len(g.guesses) > MAX_GUESSES),
        "unsolved": sorted(g.answer for g in games if not g.solved),
        "opener": games[0].guesses[0] if games else None,
        "below_optimum": (total < OPTIMUM_TOTAL) if full else None,
    }


def build_results(config: dict, games: Sequence[GameResult]) -> dict:
    ordered = sorted(games, key=lambda g: g.answer)
    return {
        "config": config,
        "summary": summarize(ordered),
        "games": [{"answer": g.answer, "guesses": list(g.guesses)} for g in ordered],
    }


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def build_meta(runtime_s: float, move_times: Sequence[float], extra: dict) -> dict:
    ms = np.array(move_times) * 1000 if move_times else np.array([0.0])
    status = _git("status", "--porcelain", "--untracked-files=no")
    return {
        "commit": _git("rev-parse", "HEAD") or "unknown",
        "dirty": bool(status) if status is not None else None,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "runtime_seconds": round(runtime_s, 2),
        "move_ms_p50": round(float(np.percentile(ms, 50)), 3),
        "move_ms_p95": round(float(np.percentile(ms, 95)), 3),
        "move_ms_max": round(float(ms.max()), 3),
        **extra,
    }


def build_report(config: dict, games: Sequence[GameResult], meta: dict) -> dict:
    results = build_results(config, games)
    return {"meta": meta, "results_sha256": results_sha256(results), "results": results}
