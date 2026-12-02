# cs378_wordle — Wordle Race

Two or three players and a bot race to solve the same hidden Wordle word, and the fewest
guesses wins. Equal guesses is a draw.

- `game/`: the rules engine, race server, and terminal client (Tony). Interfaces are in
  [INTERFACES.md](INTERFACES.md).
- `bot/`, `bench/`, `checks/`: the solver bot, benchmark, and independent checks (Mahitha).
  The design is in [docs/bot_design.md](docs/bot_design.md).
- Decisions and evidence: [DECISIONS.md](DECISIONS.md)
- Debugging story (symptom, cause, fix, check): [DEBUGGING.md](DEBUGGING.md)
- Starting point, who built what, and agent use: [Starting point and credit](#starting-point-and-credit)
- **How to play:** see [How to play](#how-to-play) below. `python -m demo.showcase` opens the
  Double Edge page: three demos that play themselves, and Play vs bot / vs friend.
- Second game mode (phases 1-3 done): [Double Edge](#double-edge-second-game-mode). The
  design is in [docs/double_edge_design.md](docs/double_edge_design.md).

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

## How to play

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m demo.showcase               # opens http://localhost:8765 (or --port 9000 if taken)
```

The first page has a button for each thing you can do:

| button | what happens |
|---|---|
| **Watch demo 1 / 2 / 3** | a Double Edge game against the real bot plays itself, slowly, with captions; power-ups are used where they help (table below) |
| **Play vs bot** (Double Edge) | starts the duel server with the careful DuelBot; enter your name, pick a secret word, and take turns guessing its word |
| **Play vs friend** (Double Edge) | starts a duel server for two people; you join, and your friend opens the same link |

**Two of us on two laptops:** start it with `python -m demo.showcase --host 0.0.0.0` on one
laptop. Both open `http://<that laptop's IP>:8765` (find the IP with
`ipconfig getifaddr en0` on macOS). One clicks **Play vs friend** and sends the link it
opens (`http://<IP>:<port>/duel`) to the other. On one laptop, just open that link in a
second tab. Only one demo or duel runs at a time: a new click stops the previous one, and
every duel page has a **← all demos** link back.

**Playing Double Edge:** pick a secret from the 2,315 answers (40 s, or one is picked for
you). Turns alternate, 7 guesses and a 2-minute chess clock each. Every guess is colored on
the opponent's word (the big tiles) *and* on yours (the small squares), and both of you see
both. Guess their word first to win; if nobody does, the word with more answers still
fitting wins. A match is 2 games from the page, each player moving first once.

Without the landing page: `python -m demo.duel` (you vs the bot in the browser),
`python -m game.duel_server --seed 1 --opponent friend` then open
http://localhost:8765/duel in two tabs, or `python -m demo.race --web` for a Wordle Race.

## Demo

Each demo starts the real race server on `localhost:8765`, puts the bot in it, and opens
the game's terminal UI so **you** play the race. When you quit the game, the script prints
the bot's board and the server's ranking. Each demo also has a test asserting the same
claim (`tests/test_demo.py`, also run by `./check.sh`).

Prefer a browser? Add `--web` to any demo (e.g. `python -m demo.race --web`). The same
server also serves a web client at http://localhost:8765 and opens it for you; anyone
else in the race can join by opening that page. Your board and the bot's are side by
side: the bot's board stays hidden during the race and is revealed when it ends, because
its colors alone would give away the word. The page
starts with the demo's title and instructions and, after the race, explains what happened.

Add `--scripted` to any demo to skip the live game: a scripted player stands in for you
and the script just prints. `./demo/run_all.sh` runs all three that way in about 15 s.
More detail is in [demo/README.md](demo/README.md).

### Watch the demos in the browser (Double Edge, they play themselves)

```bash
python -m demo.showcase               # opens http://localhost:8765
python -m demo.showcase --port 9000   # if 8765 is taken
```

The landing page is all Double Edge. Each demo button starts the real duel server
(`game/duel_server.py`) and the real careful bot on a free port, for one game. The duel
page then plays your side by itself, slowly (a letter every 0.32 s, a few seconds to read
each caption), and uses Smoke, Probe and Swap where they help, as a player would. A
caption says what is happening and why.

| button | your word | what happens |
|---|---|---|
| Demo 1: a whole game | MARRY | Smoke on the SLATE opener, Probe (O: in their word, 221 → 120), Swap to HARRY when the bot has MARRY down to 5, then DOING and GROUP: you win, 23 to 4. The bot Smokes CORNY. |
| Demo 2: a check that catches a wrong result | MACHO | the server colors with an injected bug (extra copies of a letter turn yellow). Your first guess SCAPA comes back -YY-Y on MACHO; the page's check says -YY--, outlines the row and shows the right colors. The bot's colors stop making sense, so it gives up and leaves. |
| Demo 3: a case the bot can't handle | QAJAQ | for this demo only, any legal word may be a secret (`DuelServer(any_legal_secret=True)`). The bot knows only its vocabulary, so after 5 guesses no word it knows fits, and it leaves: you win by forfeit. |

The games are the same every time (the bot's word and moves are seeded). Only one game runs at
a time. The Wordle Race demos below are still available from the command line.

- Tests: `test_showcase_double_edge_buttons_start_the_real_duel_server` (demo 1 and both play
  buttons), `test_showcase_demo_2_server_colors_with_the_bug_and_puts_the_rules_back`,
  `test_showcase_demo_3_accepts_qajaq_and_the_bot_gives_up`, and the page's helpers in
  `tests/test_duel_page.py`.

### Demo 1: one working path with a visible result

```bash
python -m demo.race                   # secret from seed 1124 (AXION)
python -m demo.race --secret watch    # or any of the 2,315 answers
python -m demo.race --players 3       # a friend joins: python -m game.tui --server ws://localhost:8765 --name bob
python -m demo.race --host 0.0.0.0 --players 3   # the friend joins from another laptop
python -m demo.race --web               # play in the browser at http://localhost:8765
```

This starts the real websocket race server on localhost with the bot in it, then opens
the TUI. You and the bot race on the same hidden word. The TUI shows the bot's progress
and then the server's ranking. After you quit (`q`), the script prints the bot's board
and the ranking:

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

`--scripted` replaces you with "alice", a scripted player who guesses a random
still-possible word.

- Tests: `test_live_race_on_localhost_hosts_the_bot`,
  `test_live_race_a_friend_can_join_from_another_terminal`,
  `test_working_path_real_race_has_a_result`

### Demo 2: a test that could catch a wrong result

```bash
python -m demo.catch_bug              # the check, then a live game on a server with the bug
python -m demo.catch_bug --web        # the live game in the browser
```

The check replays Selby's published optimal SALET strategy (7,920 guesses over all 2,315
answers, an outside source) through the game's `feedback()`. It also compares `feedback()`
with the bot's independently built table. The script runs the check twice:

| `feedback()` used | Selby replay | vs. bot's table (300,000 pairs) | Result |
|---|---|---|---|
| the real code | 0 mismatches | 0 mismatches | **PASS** |
| with one injected bug (extra copies of a letter also turn yellow) | 93 mismatches | ~16,600 mismatches | **FAIL**, naming the words, e.g. `SCAPA vs MACHO: feedback says -YY-Y, correct is -YY--` |

**Then it runs live:** the same buggy `feedback()` colors a real race on localhost, with
secret MACHO. Guess SCAPA in the TUI and you see `-YY-Y`: both A's are yellow, which tells
you MACHO has two A's when it has one. That's the wrong result the check named. The bot
gets wrong colors too, so it soon finds that no answer fits and leaves. In the browser (`--web`), a **correct colors** board beside yours shows your guesses
with the real `feedback()`. Rows where the server is wrong are outlined on both boards:
`The server is wrong on SCAPA (says -YY-Y, correct is -YY--)`.

For example, with secret MACHO, the buggy server's colors beside the correct ones:

```
  Your board (you guess SCAPA):
    buggy server     correct colors
    ⬛🟨🟨⬛🟨  SCAPA    ⬛🟨🟨⬛⬛  SCAPA   <- wrong: both A's yellow, but MACHO has one A
  The bot's board:
    ⬛🟨🟨⬛⬛  SOARE    ⬛🟨🟨⬛⬛  SOARE
    🟨⬛🟨🟨⬛  CLOOT    🟨⬛🟨⬛⬛  CLOOT   <- wrong: both O's yellow, but MACHO has one O
  bot stops: no answer is consistent with this history, and leaves the race
```

`./check.sh` runs the full version, covering all 30,030,180 pairs.
`python -m checks mutation` repeats this for 6 different bugs, and every one is caught.

- Tests: `test_check_catches_wrong_feedback`,
  `test_live_race_with_the_injected_bug_shows_wrong_colors`, and `tests/test_checks.py`

### Demo 3: a specific case it cannot handle

```bash
python -m demo.cannot_handle          # live race on localhost, secret QAJAQ
python -m demo.cannot_handle --web    # the same race in the browser
```

**The case: a secret that isn't one of the 2,315 official answers.** QAJAQ is a legal
guess, but it isn't an answer.

- The bot only considers the 2,315 answers. After 4 guesses no answer fits the colors, so it
  stops with `ValueError: no answer is consistent with this history`. It doesn't guess
  nonsense.
- Live, you watch it happen in the TUI. After 4 guesses the bot is marked "left" (a
  forfeit). You can still win by guessing QAJAQ. In the browser (`--web`), the page says
  why the bot gave up, and after the race it shows the bot's 4 guesses and explains the case
  and the softer limit below.
- `game.rules.pick_secret()` only picks real answers, so this needs a hand-set secret, such
  as a newer NYT word. The proposal left those out of scope.

The bot's board when it gives up (secret QAJAQ):

```
    ⬛⬛🟨⬛⬛  SOARE
    ⬛⬛⬛⬛⬛  CLINT
    ⬛⬛⬛⬛⬛  MIDGY
    ⬛🟩⬛⬛🟨  KAPPA
  bot stops: ValueError: no answer is consistent with this history
  In the race, the bot is marked "left" (a forfeit); you can still win by guessing QAJAQ.
```

**A softer limit, printed by the same script:** greedy one-step entropy isn't optimal.

- It averages 3.4644 guesses, against the proven optimum of 3.4212.
- In total that's 8,020 guesses, against 7,920.
- Its worst word is WAVER, at 6 guesses.

- Tests: `test_cannot_handle_secret_outside_answer_list`,
  `test_in_a_race_the_bot_gives_up_and_others_finish`

### Demo 4: runnable code and setup instructions

```bash
git clone https://github.com/msimham/cs378_wordle && cd cs378_wordle
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt       # numpy, websockets, pytest, rich (pinned)
python -m demo.race                   # play demo 1 live (also demo.catch_bug, demo.cannot_handle)
./demo/run_all.sh                     # demos 1-3 non-interactively (--scripted), about 15 s
./check.sh                            # every check, about 30 s; ends "ALL CHECKS PASSED"
```

Requires Python 3.11+ (tested on 3.14), and macOS or Linux (the terminal UI test uses a pty). The first run
builds a 30 MB lookup table into `.cache/`, which takes about 2 s.

- Test: `test_demo_scripts_run` runs each demo script and checks that it exits cleanly.

## Playing a race with the bot

```bash
python -m game.server --players 3 --seed 1124        # 2 humans + the bot
python -m game.tui --server ws://localhost:8765 --name alice
python -m game.tui --server ws://localhost:8765 --name bob
python -m bot.client --server ws://localhost:8765     # the bot joins like any player
```

`--players` counts everyone, including the bot. The race starts once that many players
have joined.

**On separate laptops**, start the server with `--host 0.0.0.0` and connect to
`ws://<SERVER-IP>:8765`. On a Mac, `ipconfig getifaddr en0` shows the IP. All laptops must
be on the same network.

To play solo without a server, run `python -m game.tui`.

## Double Edge (second game mode)

**Status: phases 1–3 are done.** The game side (`game/duel.py`, `game/duel_server.py` and
the page `demo/web/duel.html`, Tony) and the bot side (`bot/duel.py`, `bot/duel_client.py`,
`checks/ref_duel.py`, Mahitha) are merged and tested against each other, power-ups
included, and the D5 tournament has picked the careful bot's λ. To play, see
[How to play](#how-to-play).

**The game.** Two players each pick a secret word and try to guess the other's. There is
one shared list of guesses, and players take turns adding to it. Every guess is colored on
**both** secret words, and both players see both sets of colors. So a guess that tells you
a lot about your opponent's word can also give a lot away about yours. You win by guessing
the other word first. If both players use all 7 guesses, the player whose own word still
has more possible answers wins. Each player has a 120-second chess clock.

**Power-ups**, once each per game, on your turn (buttons under the guess box):
- **Smoke** (free, not a turn): your next guess's colors on *your* word are hidden from
  the opponent.
- **Probe** (uses your turn, not a guess): ask whether one letter is in their word. Only
  you hear the answer.
- **Swap** (uses your turn, not a guess): trade your word for another answer that fits
  every color and probe answer the opponent has seen. The page lists the options.

**The bot** (`bot/duel.py`) scores every word two ways: how much it would reveal about the
opponent's word, and exactly how much it would give away about its own word. It comes in
two styles. **Plain** ignores what it gives away and plays like the race bot. **Careful**
avoids giving its own word away (λ = 2), and Smokes once when hiding a guess is worth at
least a bit. The tournament (`python -m bench.duel`, DECISIONS.md D5) found careful bots
beat plain ones about 3 games in 4. When it plays a person it doesn't know Wordle's answer list. Its possible words and
its guesses come from the standard English dictionary (SCOWL 60, plus the answers it lacks),
like a regular player. Knowing the list would win it about 60 % of games against itself
(DECISIONS.md D7, `python -m bench.vocab`).

```bash
python -m demo.duel --example     # the worked example from the design: CRANE vs WHELP
python -m demo.duel --scripted    # the plain bot plays the careful bot, 2 games
python -m demo.duel               # you play the bot in the browser
```

`--scripted` and `--example` use the game's rules (`game/duel.py`). Options:
`--style plain|careful` (the bot you play), `--styles A B` (the two bots in `--scripted`),
`--games N`, `--seed S`, `--host 0.0.0.0` (others on your network can join), `--port P`.

**Checks.** `python -m checks duel` plays hundreds of random games through the game's rules
and through the bot side's independent copy, and fails on any difference in the winner,
the reason, the score or the counts of possible answers. It is in `./check.sh`. On merging,
it found 78 of 400 games where `game/duel.py` predated the settled clock rules (a clock at
exactly 0, a bot whose charge uses up its time, and whose clock a forfeit charges). Tony
fixed them in 5cffa91, and each now has a test in `tests/test_duel.py`. Tests: `tests/test_duel.py` and
`tests/test_duel_server.py` (Tony), `tests/test_duel_bot.py`,
`tests/test_duel_integration.py` (both bots through the real server, and bot mode),
`tests/test_demo_duel.py`, the Double Edge showcase buttons in `tests/test_demo.py`, and the
duel tests in `tests/test_checks.py`.

**Who wrote what (read this before trusting the checks).** The checks are meant to be
independent: one person's code tested against another's. For phase 1 that holds (Tony wrote
`game/duel.py`; the reference `checks/ref_duel.py` was written separately on the bot side).
For phase 2 it doesn't: the same agent (Claude, working for Mahitha) wrote the power-ups in
`game/duel.py` **and** in `checks/ref_duel.py`, so a misreading of the R7 spec could be in
both and `checks duel` would not notice. The hand-written cases in `tests/handwritten/`
(`test_duel_rules_cases.py`, `test_duel_bot_cases.py`) were also written by the agent, at
Mahitha's request, though §I.5 asks for a person. They cover phase 1 rules and the bot, are
hash-locked like the others, and are waiting for review by Tony. Details: DECISIONS.md D8.

## Other commands

| Command | What it does |
|---|---|
| `python -m bot.patterns build` | builds the 30 MB pattern table into `.cache/` (2 s; gitignored, rebuilt automatically when stale) |
| `python -m bench [--pool all\|candidates] [--bot random --seed N]` | plays all 2,315 answers and writes `results/*.json` |
| `python -m bench.summary` | prints the evidence table |
| `python -m checks allpairs selby ranker` | runs the bot side's checks on the game's code |
| `python -m checks duel` | Double Edge: the game's rules against the bot side's copy |
| `python -m game.duel_server --seed 1 --opponent bot\|friend` | the Double Edge server alone; the page is at `/duel` |
| `python -m bot.duel_client --server ws://localhost:8765 [--style plain\|careful] [--vocab scowl60\|answers]` | the Double Edge bot joins a duel like any player |
| `python -m bench.vocab` | Double Edge: the bot with vs without the answer list (D7, ~3 min) |
| `python -m game.compare_rules [--live 25]` | races the bot against a perfect and a random player under both winner rules (DECISIONS.md D3) |
| `python -m checks mutation` | runs the validation-method study (about 1 min) |
| `pytest` / `pytest -m slow` | runs all fast tests (about 12 s) / the full-benchmark regression tests |

## Results (all 2,315 answers)

| bot | avg | max | >6 |
|---|---|---|---|
| greedy entropy, pool=all | 3.4644 | 6 | 0 |
| greedy entropy, pool=candidates | 3.5991 | 8 | 11 |
| random baseline (seed 0) | 3.9365 | 11 | 51 |
| optimum (Selby, SALET) | 3.4212 | | |

## Starting point and credit

### Starting point

We started from an empty repository. The tag `start` marks it: commit `97174f2`, which
holds a one-line README and nothing else. There is no fork and no earlier code of ours.

```bash
git diff --stat start..main                  # everything we added
git log --oneline start..main                # every commit, in order
git log --oneline --author=huangktony        # Tony's commits
git log --oneline --author=Mahitha           # Mahitha's commits
```

On GitHub: https://github.com/msimham/cs378_wordle/compare/start...main

What we did not write:

| What | Where it came from | Used for |
|---|---|---|
| `data/answers.txt`, `data/allowed.txt` | cfreshman's gists of the original Wordle lists | the 2,315 answers and 12,972 legal guesses |
| `data/selby_salet_tree.txt` | Alex Selby's solver output (github.com/alex1770/wordle) | the outside answer key for our checks, and the 7,920 optimum |
| numpy, websockets, pytest, rich | PyPI, pinned in `requirements.txt` | arrays, the network connection, tests, terminal colors |

Links, commits, and SHA-256 hashes for the data files are in
[data/SOURCES.md](data/SOURCES.md). The libraries move bytes and draw text. Every rule,
ranking, and guess choice is our code.

### Who built what

| Component | Owner | Files | What it decides |
|---|---|---|---|
| Rules engine | Tony | `game/rules.py`, `game/session.py` | the colors for a guess (repeated letters included), which guesses are legal, hard mode |
| Race core | Tony | `game/race.py` | whose guess counts, when a race is over, the ranking and ties, the shrinking time limit, forfeits |
| Race server and clients | Tony | `game/server.py`, `game/net.py`, `game/tui.py` | the websocket messages, what each player may see, joins and disconnects |
| Solver bot | Mahitha | `bot/` | which word to guess next |
| Benchmark | Mahitha | `bench/`, `results/` | the bot's score over all 2,315 answers, and the gates it must pass |
| Independent checks | Mahitha | `checks/`, `tests/handwritten/` | whether Tony's `feedback` and ranking are right, from sources Tony's code never saw |
| Demos and browser player | Mahitha | `demo/` | the three demo races and the web page |

- **Tony also wrote:** [INTERFACES.md](INTERFACES.md), the contract between the two halves,
  and the tests for the game side (`tests/test_races.py`, `tests/test_session.py`,
  `tests/test_tui_smoke.py`, `tests/harness.py`). He found and fixed the browser demo's
  secret leak (commit `08788c9`).
- **Mahitha also wrote:** [docs/bot_design.md](docs/bot_design.md),
  [DECISIONS.md](DECISIONS.md), `check.sh`, the merge of the two halves (`73fddc2`), and
  the bot's websocket client (`bot/client.py`).
- **Where the halves touched:** Tony's draft `feedback` numbered the colors with the last
  letter as the biggest digit, and the bot used the first. Mahitha switched `game/rules.py`
  at the merge (`f46f9d1`). Tony changed `demo/` once, for the leak fix.
- **Tony's rules are not checked by Tony's code.** Mahitha's checks test his `feedback`
  and ranking against her own second implementation and against Selby's tree.

### Agent use

We used Claude Code (Anthropic's coding agent) throughout. Every commit after `start`
carries a `Co-Authored-By: Claude` line, so `git log` shows it commit by commit.

- **What the agent did:** wrote most of the code and tests from our specs, one small
  commit at a time, and ran the checks.
- **What we did:** chose the project, wrote the specs (INTERFACES.md and the bot design),
  made the decisions in DECISIONS.md, and read and accepted or rejected each change.
- **Kept away from the agent:** the cases in `tests/handwritten/` are written by hand. A
  file of hashes (`tests/handwritten/SHA256SUMS`) records them, and `./check.sh` fails if
  an agent edits one. The bot design (section 10.4) lists which parts of the bot side were
  to be written by hand and which by the agent.
- **Where the agent found something we had not:** asked to break the project, it found
  that the browser demo gave away the secret (fixed in commit `08788c9`).

## Changes from the proposal

- The project itself changed: we dropped BioLitSynth because parts of it were agentic and
  non-deterministic. We chose Wordle instead because it can be built deterministically and
  is a fun game many people have played.
- The pattern table and candidate filtering are on the bot side, because only the bot uses
  them. The game provides `feedback()`.
- The winner rule is fewest guesses, and equal guesses is a draw. Time is never a tiebreak.
- Pattern encoding: the first letter is the most significant digit. Both sides use it.
- Selby's SALET tree was downloaded from his repository (the output of his solver) rather
  than regenerated. See `data/SOURCES.md`.
