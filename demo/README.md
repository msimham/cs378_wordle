# Demo

There are four parts, each with a script to show live and a test that asserts the same
claim (`tests/test_demo.py`, which also runs in `./check.sh`).

## 0. Setup (runnable code and setup instructions)

```bash
git clone https://github.com/msimham/cs378_wordle && cd cs378_wordle
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./demo/run_all.sh                     # all three demos, about 15 s
./check.sh                            # every check, about 30 s; ends "ALL CHECKS PASSED"
```

The first run builds a 30 MB lookup table into `.cache/`, which takes 2 s.

## 1. One working path with a visible result

```bash
python -m demo.race                   # secret from seed 1124 (AXION)
python -m demo.race --secret watch    # or pick any answer
```

This starts the real websocket race server. The bot and a scripted player ("alice", who
guesses a random still-possible word) join over websockets and race on the same hidden word.
The script prints both boards as colored tiles, then the **server's** ranking:

```
  bot:
    ⬛🟨🟨⬛⬛  SOARE
    ⬛⬛⬛🟩⬛  CLOOT
    🟩🟨⬛🟩⬛  ANNOY
    🟩🟩🟩🟩🟩  AXION
  Server's final ranking (fewest guesses wins; equal guesses = draw):
    place 1  alice  solved in 4
    place 1  bot    solved in 4
```

**Live version with real people** (one terminal each, or separate laptops; see the main
README for `--host 0.0.0.0`):

```bash
python -m game.server --players 3 --seed 1124
python -m game.tui --server ws://localhost:8765 --name alice
python -m game.tui --server ws://localhost:8765 --name bob
python -m bot.client --server ws://localhost:8765
```

Test: `test_working_path_real_race_has_a_result`.

## 2. A test that could catch a wrong result

```bash
python -m demo.catch_bug
```

The check replays Selby's published optimal SALET strategy, an **outside source** with
7,920 guesses across all 2,315 answers, through the game's `feedback()`. It also compares
`feedback()` with the bot's independently built table.

- **Real code:** 0 mismatches, so it passes.
- **One realistic bug injected** (yellow tiles assigned right to left instead of left to
  right): 93 Selby mismatches and about 16,600 table mismatches, so it fails. It prints
  the exact words, for example
  `SCAPA vs MACHO: feedback says -Y--Y, correct is -YY--`.

`./check.sh` runs the full version, covering all 30,030,180 pairs.
`python -m checks mutation` repeats this for 6 different bugs, and every one is caught.

Tests: `test_check_catches_wrong_feedback`, and `tests/test_checks.py`.

## 3. A specific case it cannot handle

```bash
python -m demo.cannot_handle          # secret QAJAQ
```

**The case: a secret word that isn't one of the 2,315 official answers.** QAJAQ is a legal
guess but not an answer.

- The bot only considers the 2,315 answers. After 4 guesses no answer fits the colors, so it
  stops with `ValueError: no answer is consistent with this history`. It doesn't guess
  nonsense.
- In a real race, the bot leaves (a forfeit) and the humans play on.
  `game.rules.pick_secret()` only picks real answers, so this needs a hand-set secret, such
  as a newer NYT word, which the proposal left out of scope.

**A softer limit, printed by the same script:** greedy one-step entropy isn't optimal.

- It averages 3.4644 guesses, against the proven optimum of 3.4212.
- In total that's 8,020 guesses, against 7,920.
- Its worst word is WAVER, at 6 guesses.

Tests: `test_cannot_handle_secret_outside_answer_list`,
`test_in_a_race_the_bot_gives_up_and_others_finish`.
