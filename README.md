# Double Edge: a Wordle duel

Two players each hide a five-letter word and race to guess the other's. The twist: every
guess is colored on **both** words, and both players see both. A guess that tells you a lot
about your opponent's word can give away just as much about your own, so every move is
attack and defense at once. Play a friend, or our bot, which plays like a person: it only
knows everyday English words, and it weighs what a guess teaches it against what it leaks.

CS 378 project by Mahitha Simhambhatla and Tony Huang. Our first game mode, Wordle Race,
is still here: see [docs/wordle_race.md](docs/wordle_race.md).

## Setup

Python 3.11+ (tested on 3.14), macOS or Linux.

```bash
git clone https://github.com/msimham/cs378_wordle && cd cs378_wordle
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m demo.showcase      # opens http://localhost:8765 (add --port 9000 if it's taken)
```

The first run builds the bot's lookup tables into `.cache/` (a few seconds). To run every
check behind the project's claims: `./check.sh` (ends with `ALL CHECKS PASSED`).

## How to play

### Start a game

1. Run `python -m demo.showcase`. A browser tab opens on the landing page.
2. Click **Play vs bot**, or **Play vs friend** (see
   [Playing with a friend](#playing-with-a-friend) below).
3. Type your name and click **Join**.
4. **Pick your secret word**: type any Wordle answer and click **Lock it in**. You have
   40 seconds, or one is picked for you. Your opponent never sees it until the game ends.

### Playing with a friend

Two people play the same duel, each in their own browser tab. One computer runs the game
(the host); the other player just opens a link. No accounts, no install for the guest.

**On one computer** (to try it, or two people sharing a screen):
1. Run `python -m demo.showcase` and click **Play vs friend**. A duel page opens.
2. Copy that page's address (it looks like `http://localhost:54321/duel`) into a second
   tab or browser window. Each tab is one player.

**On two laptops** (both on the same Wi-Fi):
1. The host runs `python -m demo.showcase --host 0.0.0.0` (if macOS asks whether Python
   may accept incoming connections, click **Allow**).
2. The host finds their IP with `ipconfig getifaddr en0` (Mac) and opens
   `http://<that IP>:8765` in their own browser, not `localhost`, so the link it makes
   works for the friend.
3. The host clicks **Play vs friend** and sends the friend the duel page's address
   (`http://<IP>:<port>/duel`). The lobby also shows it.
4. The friend opens that link. **The friend should not click Play vs friend**: only one
   duel runs at a time, so a second click starts a new one and ends yours.

**Then:**
- Each player types a name (they must differ) and clicks **Join**. The duel starts once
  the second player joins; a third person is turned away ("duel full").
- Both pick secret words at the same time. Neither sees the other's until the game ends.
- The server is the referee: it checks every move, runs both clocks, and sends each player
  only what they may see (the colors, but never the other secret or the answer to the
  other player's Probe).
- A match is **2 games**. Whoever joined first moves first in game 1; the other player
  moves first in game 2. Points from both games are added up for the match result.
- If a player closes their tab mid-game, they lose that game and the match ends.

### The screen

- **Two meters at the top**: *Their word* and *Your word*, each with the number of answers
  that still fit everything shown so far. Push theirs down to 1; keep yours high.
- **The board**: one shared list of every guess, from both players. Each row has big tiles
  (the colors on **their** word) and small squares (the colors on **your** word).
- **Your clock** and the guess box, with **Smoke**, **Probe** and **Swap** buttons under it.

### Taking a turn

Turns alternate. On your turn, type a five-letter word and press **Guess**. The colors
work like Wordle: 🟩 right letter, right spot · 🟨 in the word, wrong spot · ⬛ not in the
word. Every guess, yours or theirs, is colored on **both** secret words, and both players
see both. That's the whole game: a guess that narrows down their word can narrow down
yours just as much.

Example: you hide CRANE, your rival hides WHELP.

| turn | guess | on WHELP (their word) | on CRANE (your word) | what happened |
|---|---|---|---|---|
| you | MOIST | ⬛⬛⬛⬛⬛ | ⬛⬛⬛⬛⬛ | both words lose M, O, I, S, T: 448 answers still fit each |
| rival | SLATE | ⬛🟨⬛⬛🟨 | ⬛⬛🟩⬛🟩 | their guess hits your A and E: only 24 answers fit CRANE now, 28 fit WHELP |

The rival made progress on your word, but SLATE also gave away L and E in their own.

### Winning

- **Guess their word** (all green on their word) and you win immediately.
- **Clock**: each player has 2 minutes in total, and only the mover's clock runs. If yours
  hits 0, you lose.
- **Out of guesses**: each player has 7. If both use all 7 and nobody found the other's
  word, the player whose word is still harder to pin down (more answers still fit it)
  wins. Equal is a draw.

### Power-ups

Each player can use each power-up **once per game**, on their own turn. Click its button
under the guess box; a used one is crossed out.

- **Smoke**: click it, then guess as normal. That guess's colors on **your** word are
  hidden from your opponent (they see that you smoked, not the colors). You still see
  your colors on their word. It doesn't use your turn. Use it when the word you want to
  guess would give away a lot about your own.
- **Probe**: type one letter and click **Ask**. You learn whether that letter is in
  their word; your opponent sees which letter you asked about, not the answer. It uses
  your turn but not one of your 7 guesses. Use it to settle a letter no guess has tested.
- **Swap**: pick a new secret word from the list the page shows. It only lists words
  that agree with every clue your opponent has: every color they've seen on your word
  and the answer to any Probe they made. (If they Probed R and were told yes, you can't
  swap to a word without an R.) Your opponent sees that you swapped, not the new word. It uses your
  turn but not a guess. Use it when they are about to find your word; if no word fits, the page says so.

### Tips

- Before guessing, look at the colors your guess would show on **your** word too.
- A guess that's all gray on your own word is a safe guess.
- The bot plays the same game: it picks guesses that learn a lot about yours while giving
  away little about its own, and uses Smoke once.

## Demos

`python -m demo.showcase`, then click a demo. Each one plays a real game against the real
bot by itself, slowly, with captions explaining each move. The games are the same every
time.

| demo | purpose | what you see |
|---|---|---|
| **1. A whole game** | how the game and power-ups work in normal play | you hide MARRY, Smoke your opener, Probe for O, Swap to HARRY when the bot is close, and win 23–4. The bot uses Smoke too. |
| **2. A check catching a wrong result** | our checks catch a broken rules engine | the server colors guesses with a deliberate bug. The page checks every color against the rules, outlines the wrong row and shows the right colors; the bot, fed wrong colors, gives up. |
| **3. A case the bot can't handle** | the bot's known limit | for this demo only, you may hide a rare word (QAJAQ). No word the bot knows fits the colors, so it gives up and you win by forfeit. |

Without the landing page: `python -m demo.duel` (you vs the bot) or
`python -m demo.duel --scripted` (bot vs bot, in the terminal).

## How it's built and checked

| part | files | owner |
|---|---|---|
| Rules, clock, power-ups, scoring | `game/duel.py` | Tony |
| Server and browser page | `game/duel_server.py`, `demo/web/duel.html` | Tony |
| The bot | `bot/duel.py`, `bot/duel_client.py` | Mahitha |
| Checks and experiments | `checks/ref_duel.py`, `bench/duel.py`, `check.sh` | Mahitha |
| Landing page and demos | `demo/showcase.py`, `demo/web/` | Mahitha |

`./check.sh` runs all tests, then `python -m checks duel` (hundreds of random games played
through the game's rules and through a separate copy of them; any difference fails), and
replays the bot tournament to confirm its results.

**Caveat:** an AI agent (Claude) wrote the power-ups in both the game and that separate
copy, so the same misunderstanding could be in both. See DECISIONS.md D8.

More detail:
- Design and rules: [docs/double_edge_design.md](docs/double_edge_design.md)
- Decisions and evidence: [DECISIONS.md](DECISIONS.md)
- Debugging story: [DEBUGGING.md](DEBUGGING.md)
- Interfaces between the game and the bot: [INTERFACES.md](INTERFACES.md)
- Wordle Race, its demos and results: [docs/wordle_race.md](docs/wordle_race.md)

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
| `data/scowl60.txt` | SCOWL 60 (wordlist.aspell.net), see `data/SOURCES.md` | the everyday words the Double Edge bot knows |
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
