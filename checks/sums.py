"""SHA-256 sums of the hand-written tests that agents may not edit (design §10.4)."""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "tests" / "handwritten"
SUMS = DIR / "SHA256SUMS"


def _files() -> list[Path]:
    return sorted(p for p in DIR.iterdir() if p.is_file() and p.name != "SHA256SUMS"
                  and p.suffix in {".py", ".txt", ".json"} and p.name != "__init__.py")


def compute() -> str:
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(ROOT)}" for p in _files()]
    return "\n".join(lines) + "\n"


def verify() -> list[str]:
    if not SUMS.exists():
        return [f"{SUMS.relative_to(ROOT)} is missing"]
    expected = SUMS.read_text()
    actual = compute()
    if expected == actual:
        return []
    exp, act = set(expected.splitlines()), set(actual.splitlines())
    return [f"changed or added: {line.split()[-1]}" for line in sorted(act - exp)] + [
        f"expected but not found: {line.split()[-1]}" for line in sorted(exp - act)
    ]


def update() -> None:
    SUMS.write_text(compute())
