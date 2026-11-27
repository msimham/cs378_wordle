"""Benchmark report, verify gates, and determinism across workers."""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from bench import verify
from bench.report import build_report, build_results, canonical_json, summarize
from bench.runner import GameResult, run_benchmark
from bot.async_adapter import next_guess_async
from bot.factory import BotSpec


def g(answer, n, solved=True):
    return GameResult(answer, tuple(["x"] * (n - 1) + [answer]), solved)


def test_summary_counts():
    s = summarize([g("aaaaa", 3), g("bbbbb", 8), g("ccccc", 20, solved=False)])
    assert s["total_guesses"] == 31 and s["max"] == 8
    assert s["distribution"][3] == 1 and s["distribution"][8] == 1
    assert s["failures"] == ["bbbbb"] and s["unsolved"] == ["ccccc"]
    assert s["below_optimum"] is None  # not a full run


def test_floor_is_integer_comparison():
    perfect = [g(f"w{i:04d}"[:5], 3) for i in range(2315)]
    s = summarize(perfect)  # 6945 < 7920 -> must be flagged
    assert s["below_optimum"] is True
    # exactly the optimum (avg 3.42116..., which is < 3.4212) must NOT be flagged
    games = [g(f"w{i:04d}"[:5], 3) for i in range(2315 - 975)] + [
        g(f"v{i:04d}"[:5], 4) for i in range(975)
    ]
    s = summarize(games)
    assert s["total_guesses"] == 7920 and s["average"] == 3.4212 and s["below_optimum"] is False


def test_results_hash_ignores_meta_and_order():
    games = [g("bbbbb", 3), g("aaaaa", 4)]
    a = build_report({"k": 1}, games, {"commit": "x", "runtime_seconds": 1})
    b = build_report({"k": 1}, list(reversed(games)), {"commit": "y", "runtime_seconds": 9})
    assert a["results_sha256"] == b["results_sha256"]
    assert canonical_json(a["results"]) == canonical_json(b["results"])


def test_workers_give_identical_results(words):
    answers = list(words.answers[:150])
    spec = BotSpec(pool="all")
    one, _ = run_benchmark(spec, answers, "b", workers=1)
    two, _ = run_benchmark(spec, answers, "b", workers=2)
    assert canonical_json(build_results({}, one)) == canonical_json(build_results({}, two))


def _run(dir_, name, total, max_, unsolved=(), sha="h"):
    s = {"total_guesses": total, "max": max_, "unsolved": list(unsolved),
         "below_optimum": total < 7920, "failures": []}
    (dir_ / name).write_text(json.dumps({"results_sha256": sha, "results": {"summary": s}}))


def _good(d):
    _run(d, "greedy_all_entropy.json", 8020, 6)
    _run(d, "greedy_all_entropy.run2.json", 8020, 6)
    _run(d, "random_seed0.json", 9113, 11)


def test_verify_passes_and_catches_each_gate(tmp_path):
    runs, committed = tmp_path / "runs", tmp_path / "committed"
    runs.mkdir(), committed.mkdir()
    _good(runs), _good(committed)
    assert verify.check(runs, committed) == []

    _run(runs, "greedy_all_entropy.run2.json", 8020, 6, sha="other")
    assert any("not deterministic" in e for e in verify.check(runs, committed))
    _good(runs)

    _run(committed, "random_seed0.json", 9113, 11, sha="old")
    assert any("differs from committed" in e for e in verify.check(runs, committed))
    _good(committed)

    _run(runs, "greedy_all_entropy.json", 7919, 6)
    _run(committed, "greedy_all_entropy.json", 7919, 6)
    assert any("optimum" in e for e in verify.check(runs, committed))
    _good(runs), _good(committed)

    _run(runs, "greedy_all_entropy.json", 8020, 7)
    _run(committed, "greedy_all_entropy.json", 8020, 7)
    assert any("> 6" in e for e in verify.check(runs, committed))
    _good(runs), _good(committed)

    _run(runs, "random_seed0.json", 8000, 11)
    _run(committed, "random_seed0.json", 8000, 11)
    assert any("does not beat" in e for e in verify.check(runs, committed))


# ------------------------------------------------------------------ async


def test_async_adapter_matches_sync(bots):
    bot = bots("all")
    history = [("soare", 3)]
    assert asyncio.run(next_guess_async(bot, history)) == bot.next_guess(history)


def test_async_adapter_does_not_block_event_loop(bots):
    bot = bots("all", memo=False)
    histories = [[("soare", p)] for p in (0, 1, 3, 9, 27, 81, 2, 6, 18, 54)]

    async def main():
        gaps, last, done = [], time.perf_counter(), False

        async def heartbeat():
            nonlocal last
            while not done:
                await asyncio.sleep(0.005)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now

        hb = asyncio.create_task(heartbeat())
        for h in histories:
            await next_guess_async(bot, h)
        done = True
        await hb
        return max(gaps)

    assert asyncio.run(main()) < 0.1
