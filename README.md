# cs378_wordle — Wordle Race

Two or three players and a bot race to solve the same hidden Wordle word, and the fewest
guesses wins. Equal guesses is a draw.

- `game/`: the rules engine, race server, and terminal client (Tony). Interfaces are in
  [INTERFACES.md](INTERFACES.md).
- `bot/`, `bench/`, `checks/`: the solver bot, benchmark, and independent checks (Mahitha).
  The design is in [docs/bot_design.md](docs/bot_design.md).
- Decisions and evidence: [DECISIONS.md](DECISIONS.md)
- Demo (a working race, a test that catches a bug, a case the bot can't handle): [demo/README.md](demo/README.md)

## Setup and the one command

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
./check.sh          # every check behind the project's claims (~30 s)
```

`check.sh` runs these steps, in order:
1. Checks that the hand-written tests are unchanged.
2. Builds and validates the pattern table.
3. Runs every test. That includes the game's tests and the bot against the real websocket
   server.
4. Checks `game.rules.feedback` against the bot's table on all 30 M pairs, and against
   Selby's optimal SALET tree.
5. Runs the benchmark twice, using the game's `feedback` as the referee.
6. Fails if a run differs from the other run or from `results/`, totals fewer than 7,920
   guesses, takes more than 6 guesses, or doesn't beat the baseline.

## Playing a race with the bot

```bash
python -m game.server --players 3 --seed 1124        # 2 humans + the bot
python -m game.tui --server ws://localhost:8765 --name alice
python -m game.tui --server ws://localhost:8765 --name bob
python -m bot.client --server ws://localhost:8765     # the bot joins like any player
```

To play solo without a server, run `python -m game.tui`.

## Other commands

| Command | What it does |
|---|---|
| `python -m bot.patterns build` | builds the 30 MB pattern table into `.cache/` (2 s; gitignored, rebuilt automatically when stale) |
| `python -m bench [--pool all\|candidates] [--bot random --seed N]` | plays all 2,315 answers and writes `results/*.json` |
| `python -m bench.summary` | prints the evidence table |
| `python -m checks allpairs selby ranker` | runs the bot side's checks on the game's code |
| `python -m checks mutation` | runs the validation-method study (about 1 min) |
| `pytest` / `pytest -m slow` | runs all fast tests (about 12 s) / the full-benchmark regression tests |

## Results (all 2,315 answers)

| bot | avg | max | >6 |
|---|---|---|---|
| greedy entropy, pool=all | 3.4644 | 6 | 0 |
| greedy entropy, pool=candidates | 3.5991 | 8 | 11 |
| random baseline (seed 0) | 3.9365 | 11 | 51 |
| optimum (Selby, SALET) | 3.4212 | | |

## Changes from the proposal

- The pattern table and candidate filtering are on the bot side, because only the bot uses
  them. The game provides `feedback()`.
- The winner rule is fewest guesses, and equal guesses is a draw. Time is never a tiebreak.
- Pattern encoding: the first letter is the most significant digit. Both sides use it.
- Selby's SALET tree was downloaded from his repository (the output of his solver) rather
  than regenerated. See `data/SOURCES.md`.
