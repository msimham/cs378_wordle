"""Replay Selby's optimal SALET tree through a feedback function (design §8.1b).

Every step of every answer's path must produce exactly the tree's pattern, every answer must
appear exactly once, and the total must be 7,920 guesses.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

TREE = Path(__file__).resolve().parent.parent / "data" / "selby_salet_tree.txt"
EXPECTED_TOTAL = 7920
_COLOR = {"B": 0, "Y": 1, "G": 2}

Step = tuple[str, int]  # (guess, pattern 0..242)


def parse_pattern(s: str) -> int:
    if len(s) != 5 or any(ch not in _COLOR for ch in s):
        raise ValueError(f"bad pattern {s!r}")
    return sum(_COLOR[ch] * 3 ** (4 - i) for i, ch in enumerate(s))


def parse(lines: list[str]) -> list[list[Step]]:
    """One path per line: [(guess, pattern), ...], ending with (answer, 242)."""
    paths: list[list[Step]] = []
    previous = ""
    for n, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent > len(previous):
            raise ValueError(f"line {n}: indented past the previous line")
        full = previous[:indent] + line[indent:]
        previous = full
        tokens = full.split()
        if len(tokens) % 2:
            raise ValueError(f"line {n}: odd number of tokens")
        path = []
        for turn, (word, tag) in enumerate(zip(tokens[0::2], tokens[1::2]), 1):
            if tag[5:] != str(turn):
                raise ValueError(f"line {n}: expected turn {turn}, got {tag!r}")
            path.append((word, parse_pattern(tag[:5])))
        if path[-1][1] != 242:
            raise ValueError(f"line {n}: path does not end in GGGGG")
        paths.append(path)
    return paths


@dataclass
class ReplayReport:
    answers: int = 0
    total_guesses: int = 0
    mismatches: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.mismatches and not self.problems


def replay(
    paths: list[list[Step]], feedback: Callable[[str, str], int], answers: tuple[str, ...]
) -> ReplayReport:
    report = ReplayReport()
    seen: list[str] = []
    for path in paths:
        answer = path[-1][0]
        seen.append(answer)
        report.total_guesses += len(path)
        for guess, expected in path:
            got = feedback(guess, answer)
            if got != expected:
                report.mismatches.append(f"{guess} vs {answer}: got {got}, tree says {expected}")
    report.answers = len(seen)
    if sorted(seen) != list(answers):
        missing = sorted(set(answers) - set(seen))[:5]
        extra = sorted(set(seen) - set(answers))[:5]
        dupes = len(seen) - len(set(seen))
        report.problems.append(f"answers differ: missing {missing}, extra {extra}, dupes {dupes}")
    if report.total_guesses != EXPECTED_TOTAL:
        report.problems.append(f"total {report.total_guesses}, expected {EXPECTED_TOTAL}")
    return report
