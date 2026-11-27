"""python -m bench.summary [DIR]: the evidence table (markdown) from benchmark JSONs."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def table(run_dir: Path) -> str:
    lines = [
        "| run | opener | avg | total | max | >6 | run time | move p95 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p in sorted(run_dir.glob("*.json")):
        if p.name.endswith(".run2.json"):
            continue
        r = json.loads(p.read_text())
        s, m = r["results"]["summary"], r["meta"]
        lines.append(
            f"| {p.stem} | {s['opener']} | {s['average']} | {s['total_guesses']} | {s['max']} "
            f"| {len(s['failures'])} | {m['runtime_seconds']} s | {m['move_ms_p95']} ms |"
        )
    lines.append("| *optimum (Selby, SALET)* | salet | 3.4212 | 7920 | | | | |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results")))
