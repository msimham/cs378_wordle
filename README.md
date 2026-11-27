# cs378_wordle — Wordle Race

Two or three players and a bot race to solve the same hidden Wordle word, and the fewest
guesses wins. This branch has the **bot side**: the solver bot, the random baseline, the
benchmark, and the independent checks on the game code.

- Design: [docs/bot_design.md](docs/bot_design.md)
- Decisions and evidence: [DECISIONS.md](DECISIONS.md)

## Quick start

Requires Python 3.11+, NumPy 2.4.6 and pytest.

```bash
./check.sh                 # every check; uses A's feedback (set WORDLE_FEEDBACK=module:function)
REFEREE=b ./check.sh       # until A's rules engine exists: B's feedback as the referee
```

`check.sh` takes about 30 s. It runs these steps, in order:
1. Checks that the hand-written tests are unchanged.
2. Builds and validates the pattern table.
3. Runs the test suite.
4. Runs the checks on A's code: all 30 M pairs, and the Selby SALET replay.
5. Runs the benchmark twice.
6. Fails if a run differs from the other run or from `results/`, totals fewer than 7,920
   guesses, takes more than 6 guesses, or doesn't beat the baseline.

## Pieces

| Command | What it does |
|---|---|
| `python -m bot.patterns build` | builds the 30 MB pattern table into `.cache/` (2 s; gitignored, rebuilt automatically when stale) |
| `python -m bench [--pool all\|candidates] [--bot random --seed N]` | plays all 2,315 answers and writes `results/*.json` |
| `python -m bench.summary` | prints the evidence table |
| `python -m checks allpairs selby ranker` | runs B's checks on A's code |
| `python -m checks mutation` | runs the D4 study (about 1 min) |
| `pytest` / `pytest -m slow` | runs the fast suite (about 10 s) / the full-benchmark regression tests |

```python
from bot import BotSpec, make_bot
bot = make_bot(BotSpec(pool="all"))
bot.next_guess([])                      # 'soare'
bot.next_guess([("soare", 3)])          # history of (guess, pattern 0..242)
```

## Results (all 2,315 answers)

| bot | avg | max | >6 |
|---|---|---|---|
| greedy entropy, pool=all | 3.4644 | 6 | 0 |
| greedy entropy, pool=candidates | 3.5991 | 8 | 11 |
| random baseline (seed 0) | 3.9365 | 11 | 51 |
| optimum (Selby, SALET) | 3.4212 | | |

## Changes from the proposal

- The pattern table and candidate filtering moved from A's list to the bot side, because only
  the bot uses them. A provides `feedback()`.
- The winner rule is fewest guesses, and equal guesses is a draw. Time is never a tiebreak.
- Selby's SALET tree was downloaded from his repository (the output of his solver) rather
  than regenerated. See `data/SOURCES.md`.
