# Demo

Each demo runs **live on localhost**. It starts the real race server on
`localhost:8765`, puts the bot in it, and opens the game's terminal UI so you play the
race yourself. When you quit the game (`q`), the script prints the bot's board and the
server's final ranking.

Every demo takes these options:

| option | what it does |
|---|---|
| `--web` | play in the browser at http://localhost:8765 instead of the terminal UI |
| `--show-bot` | (browser) show the bot's board live; this gives away the secret, so it is for watching only |
| `--name NAME` | your name in the race (default: `$USER`) |
| `--players N` | players including the bot (default 2: you vs. the bot) |
| `--host 0.0.0.0` | lets other laptops on the same network join |
| `--port P` | if 8765 is already taken |
| `--scripted` | no live game: a scripted player stands in for you and it just prints |

**In the browser:** add `--web` to any demo. The same port also serves a web client
(`demo/web/index.html`), so the script opens http://localhost:8765 in your browser instead
of the TUI. Type guesses or click the on-screen keyboard. The bot's board is beside
yours: it stays hidden until the race ends, and then both boards are shown in full. (Its
colors alone would give away the word.) With `--players 3`, a friend joins
by opening the same page (from another laptop, add `--host 0.0.0.0` and use
`http://<IP>:8765`). When the race ends, the script prints the bot's board and the ranking.
The page shows each demo's title and instructions at the top and, after the race, what
happened. Demos 2 and 3 add their own pieces, described in their sections below.

**Just watch, all three:** `python -m demo.showcase` opens http://localhost:8765 with a
button per demo (`demo/web/showcase.html`). A click starts that demo's real race on a free
port (`demo/showcase.py`), and the race page types a fixed set of guesses for you (each
demo's `live_config()["autoplay"]`), so the demo plays itself. Every race page has
replay and back-to-all-demos links.

**Play Double Edge from the same page:** below the three demos are **Play vs bot** and
**Play vs friend**. Each starts the real duel server (`game/duel_server.py`) on a free port
and opens its `/duel` page; in bot mode the server starts the DuelBot. `python -m demo.duel`
does the bot version directly (`--scripted` / `--example` print a match without a browser).

Every claim also has a test (`tests/test_demo.py`, which also runs in `./check.sh`).

## 0. Setup (runnable code and setup instructions)

```bash
git clone https://github.com/msimham/cs378_wordle && cd cs378_wordle
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt       # pinned: websockets 17.4 is required (16 can't connect)
python -m demo.race                   # play demo 1
./demo/run_all.sh                     # all three demos with --scripted, about 15 s
./check.sh                            # every check, about 30 s; ends "ALL CHECKS PASSED"
```

The first run builds a 30 MB lookup table into `.cache/`, which takes 2 s.

## 1. One working path with a visible result

```bash
python -m demo.race                   # secret from seed 1124 (AXION)
python -m demo.race --secret watch    # or pick any answer
python -m demo.race --players 3       # then, in a second terminal:
python -m game.tui --server ws://localhost:8765 --name bob
```

You and the bot race on the same hidden word over websockets. In the TUI you see the bot's
guess count and then the server's ranking. Afterwards the script prints:

```
  The bot's board (secret was AXION):
    ⬛🟨🟨⬛⬛  SOARE
    ⬛⬛⬛🟩⬛  CLOOT
    🟩🟨⬛🟩⬛  ANNOY
    🟩🟩🟩🟩🟩  AXION

  Server's final ranking (fewest guesses wins; equal guesses = draw):
    place 1  you        solved in 3
    place 2  bot        solved in 4
```

**On separate laptops:** run `python -m demo.race --host 0.0.0.0 --players 3`. The others
connect with `python -m game.tui --server ws://<IP>:8765 --name bob`. On a Mac,
`ipconfig getifaddr en0` shows the IP.

Tests: `test_live_race_on_localhost_hosts_the_bot`,
`test_live_race_a_friend_can_join_from_another_terminal`,
`test_working_path_real_race_has_a_result`.

## 2. A test that could catch a wrong result

```bash
python -m demo.catch_bug
```

**First, the check.** It replays Selby's published optimal SALET strategy, an **outside
source** with 7,920 guesses across all 2,315 answers, through the game's `feedback()`. It
also compares `feedback()` with the bot's independently built table.

- **Real code:** 0 mismatches, so it passes.
- **One realistic bug injected** (a letter's supply is never used up, so every extra copy
  of a letter in the guess also turns yellow): 93 Selby mismatches and about 16,600 table mismatches, so it fails. It prints
  the exact words, for example
  `SCAPA vs MACHO: feedback says -YY-Y, correct is -YY--`.

**Then, the bug in a real game.** A race starts on localhost whose server colors guesses
with the buggy `feedback()`. The secret is MACHO. Guess SCAPA and the TUI shows `-YY-Y`
(both A's yellow, as if MACHO had two) where the correct colors are `-YY--`: the same wrong result the check
named. The bot gets wrong colors too, so it soon finds that no answer fits and leaves.

**In the browser** (`python -m demo.catch_bug --web`): beside your board is a
**correct colors** board. It shows your guesses with the real `feedback()`, and rows where
the server's colors are wrong are outlined on both boards. After SCAPA it says
`The server is wrong on SCAPA (says -YY-Y, correct is -YY--)`.

`./check.sh` runs the full version, covering all 30,030,180 pairs.
`python -m checks mutation` repeats this for 6 different bugs, and every one is caught.

Tests: `test_check_catches_wrong_feedback`,
`test_live_race_with_the_injected_bug_shows_wrong_colors`, and `tests/test_checks.py`.

## 3. A specific case it cannot handle

```bash
python -m demo.cannot_handle          # secret QAJAQ
```

**The case: a secret word that isn't one of the 2,315 official answers.** QAJAQ is a legal
guess but not an answer. The live race uses it as the server's secret.

- The bot only considers the 2,315 answers. After 4 guesses no answer fits the colors, so it
  stops with `ValueError: no answer is consistent with this history` instead of guessing
  nonsense.
- In the TUI the bot is marked "left" (a forfeit). You play on, and you can still win by
  guessing QAJAQ. The script then prints the bot's 4 guesses and why it stopped.
- In the browser (`python -m demo.cannot_handle --web`), the bot's board shows its 4 guesses
  and "The bot gave up: no answer is consistent with this history". After the race, the
  page explains why, along with the softer limit below.
- `game.rules.pick_secret()` only picks real answers, so this needs a hand-set secret, such
  as a newer NYT word, which the proposal left out of scope.

**A softer limit, printed by the same script:** greedy one-step entropy isn't optimal.

- It averages 3.4644 guesses, against the proven optimum of 3.4212.
- In total that's 8,020 guesses, against 7,920.
- Its worst word is WAVER, at 6 guesses.

Tests: `test_cannot_handle_secret_outside_answer_list`,
`test_in_a_race_the_bot_gives_up_and_others_finish`.
