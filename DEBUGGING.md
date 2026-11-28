# Debugging story: the two halves read the colors in opposite directions

One real bug, in the order the course guide asks for: symptom, cause, fix, check. A second,
later bug is written up below it.

- Bug present: commit `73fddc2`, the merge of Tony's game code with Mahitha's bot
- Fix: commit `f46f9d1`, the next commit
- How we found it: Tony and Mahitha read each other's interface notes and saw that they
  disagreed. Mahitha's independent checks, run on the merge commit, show the size of it.
- Agent use: Claude Code wrote the code on both sides from our specs. The before and after
  numbers in this write-up were rerun by Claude Code on 2026-11-28 from the two commits.

## Symptom

On its own, neither half was wrong. Each passed its own tests. Together, the bot could not
play: it misread almost every row of colors the game sent it.

The game does not send five colors. It packs them into one number from 0 to 242, one
base-3 digit per letter (gray 0, yellow 1, green 2). Take the guess SPEED when the answer
is ABIDE:

| | S | P | E | E | D |
|---|---|---|---|---|---|
| True colors | gray | gray | yellow | gray | yellow |
| What the bot decoded from the game's number | yellow | gray | yellow | gray | gray |

The game sent 90. The bot read 90 as the row backwards. It now believed "S is in the word"
(it is not) and "D is not in the word" (it is). ABIDE has no S, so the bot crossed off the
real answer after one guess.

What that does over a whole game, measured by playing today's bot against the old numbers
on all 2,315 answers:

| Outcome | Games |
|---|---|
| Bot gives up: no answer fits the colors it was told | 2,261 |
| Bot solves | 54 |

The 54 are words where every row the bot saw happened to read the same in both directions.

## Cause

### The disagreement

Both sides turned colors into a number, with opposite digit orders. It is like writing the
date 03/04: one person means March 4 and the other April 3. Either convention works. Mixing
them does not.

| | Written in | Rule | SPEED vs ABIDE |
|---|---|---|---|
| Game (Tony) | the draft `INTERFACES.md` and `game/rules.py` | letter i counts `color * 3**i`, so the first letter is the smallest digit | 90 |
| Bot (Mahitha) | `docs/bot_design.md` and the bot's table | the first letter is the biggest digit | 10 |

### Why nothing caught it sooner

- **Nothing crashes.** 90 is a valid number and decodes to a valid row. It is just the
  wrong row.
- **Each half was consistent with itself.** The game's `feedback()` and its decoder
  `colors()` were mirror images of each other, so the terminal client drew every row
  correctly. All 14 game-side tests passed at the merge commit, with the bug in place.
- **Some rows look right either way.** All green (242), all gray (0), and any row that
  reads the same forwards and backwards come out identical. So a winning row always looked
  correct.
- **The two halves had never run together.** They were built in separate branches against
  separate documents.

### How we narrowed it down

1. Reading the two interface documents side by side showed two different formulas for the
   same number.
2. That only says the documents disagree. The bot side's independent checks, run on the
   game's `feedback()` at the merge commit, show that the code did too:

| Check | Result at `73fddc2` |
|---|---|
| Game's `feedback()` against the bot's table, all 30,030,180 pairs | 19,518,214 mismatches |
| Game's `feedback()` against Selby's published tree, 7,920 steps | 4,512 mismatches |
| The bot's own table against Selby's tree | 0 mismatches |

   For example: `nymph vs whiff: got 81, tree says 1`. The only hit is the H, yellow on the
   last letter. That is 1 with the last letter as the smallest digit, and 81 the other way.
3. The third row settles which side to believe. Selby's tree is an outside source that
   neither of us wrote, and the bot's convention matches it. The game's did not.

The same mistake is mutant M4, "digit order reversed", in the validation study in
DECISIONS.md (D4). That study plants it on purpose, and both checks catch it there too.

## Fix

Commit `f46f9d1`. Both sides now use one digit order: the first letter is the biggest digit.

- `feedback()` in `game/rules.py` returns `color * 3**(4 - i)`.
- `colors()` in the same file reverses its output to match. Every client decodes through
  `colors()`, so the terminal client and the server followed with no other change.
- `INTERFACES.md` states the rule with the SPEED and ABIDE example worked out (the answer
  is 10), so there is one definition for both halves.

## Check

The checks that failed at the merge pass one commit later:

| Check | `73fddc2` (before) | `f46f9d1` (after) |
|---|---|---|
| All 30,030,180 pairs | 19,518,214 mismatches | 0 mismatches |
| Selby's tree, 7,920 steps | 4,512 mismatches | 0 mismatches |
| Exit code | 1 | 0 |

To rerun:

```bash
git checkout 73fddc2 && python -m checks --referee partner allpairs selby   # fails
git checkout f46f9d1 && python -m checks --referee partner allpairs selby   # passes
git checkout main
```

Since then, `./check.sh` runs both checks on every run, and it also plays the bot through
the real server and compares its guesses with the offline benchmark
(`tests/test_integration.py`). A digit-order mismatch would now fail in three places.

## What this does not establish

- The checks prove the game and the bot agree with each other and with Selby's tree. They
  do not prove a human reads the screen correctly: no test looks at what the terminal draws
  for a given number.
- The 2,261 give-ups were measured with today's bot against the old numbering, not by
  running the old code in a race. The bot's websocket client did not exist at the merge
  commit.

---

# A second bug: the browser demo gave away the secret

A second real bug, found later. Same order: symptom, cause, fix, check.

- Bug introduced: commit `488a3fe` (the browser player with the bot's board beside yours)
- Fix: commit `08788c9`
- Found on 2026-11-28 in a pressure test of the repo. Tony asked Claude Code (the coding
  agent) to try to break the project. The agent found the bug, wrote the failing tests and
  the fix, and Tony reviewed them.

## Symptom

In any browser demo (`python -m demo.race --web`), a player could win in 1 guess, every
time, without knowing the word.

The player only did what a browser can do: fetch `http://localhost:8765/bot.json` after
the race started, then send one guess. Output from the run against the real demo server,
before the fix (seed 1124, secret AXION):

```
/bot.json before I guess anything: {'name': 'bot', 'visible': False, 'patterns': [36, 6, 195, 242], 'gave_up': None}
replayed bot words: ['soare', 'cloot', 'annoy', 'axion']
secret=axion  my one guess=axion
ranking: [('cheater', 1, 1), ('bot', 4, 2)]
```

Seeds 7 (OCTET) and 99 (SAVVY) gave the same result: solved in 1, placed first.

## Cause

### What we ruled out first

The first suspect was timing in the race server: two players joining or solving at the
same instant, which could start the race twice or send the results twice.

- Check: 300 races with 2 and 3 players, all joining and solving at once.
- Result: every client got exactly one `start` and one `results`, with no errors.
- So the server's message handling was not the problem. (This was a one-off script and is
  not in the repo.)

We also read the page's own JavaScript copy of the color rules and the places where player
names go into the page. Neither was wrong.

### What it was

The demo server showed the bot's color rows live at `/bot.json`, so the page could draw
the bot's board beside yours. It hid the bot's words, which looked safe. It was not, for
two reasons that only matter together:

1. **The bot is deterministic.** Given the same colors, it always plays the same next
   word, and its code is in this repo.
2. **The colors were public.** So anyone could replay the bot: start from its opener
   (SOARE), feed it the first color row to get its second word, and so on. The last word,
   the one with five greens, is the secret.

The page only drew bot row k after you made guess k, but that rule lived in the browser.
The server sent every row to anyone who asked.

Our own interface document already named this risk. `INTERFACES.md` says opponents see
guess counts, "never their letters or patterns (patterns would leak information about the
shared word)". The plain race server (`game/server.py`) follows that rule. The demo's
browser layer was added later and broke it.

The old test for this endpoint checked that the bot's *words* were absent during the
race. It also asserted that the *colors* were present, so it passed while the leak was
there.

### A second leak found while fixing

When the bot gives up (demo 3, secret QAJAQ), its error message lists its whole history:
`no answer is consistent with this history: [('soare', 9), ('clint', 0), ...]`. That
message was also served mid-race, so the bot's words were readable there too.

## Fix

Commit `08788c9`. The change is on the server, in `LiveRace.bot_view()` in `demo/live.py`:

- While a race is running, `/bot.json` gives the bot's name and, if it gave up, only the
  reason. No colors, no words, no history.
- Once the race is over, it gives the full board, as before.
- `--show-bot` still shows the board live. That flag is an explicit choice to give the
  word away. The self-playing showcase (`python -m demo.showcase`) uses it, because nobody
  is competing in those races.

The page (`demo/web/index.html`) now counts the bot's guesses from the server's normal
`progress` messages and shows its board when the race ends.

**What changed for the player:** in `--web` demos you no longer watch the bot's colors
fill in while you play. You see how many guesses it has made, and its full board at the
end.

## Check

Three tests in `tests/test_demo.py`, all run by `./check.sh`:

| Test | What it asserts |
|---|---|
| `test_browser_cannot_read_the_secret_from_the_bot_during_the_race` | mid-race, `/bot.json` has no colors and no words; after the race it has both |
| `test_browser_cannot_read_the_bots_words_when_it_gives_up` | mid-race, the give-up reason comes without the bot's history |
| `test_show_bot_is_the_only_way_to_see_the_bot_live` | the live board appears only with `--show-bot` |

They fail on the code before the fix and pass after it. To rerun:

```bash
git restore --source=dfb3692 -- demo        # the demo code from before the fix
python -m pytest -q tests/test_demo.py -k cannot_read
# 2 failed: 'patterns': [36, 6, 195, 242] is in the mid-race reply

git restore -- demo                         # back to the fixed code
python -m pytest -q tests/test_demo.py -k cannot_read
# 2 passed
```

After the fix, `./check.sh` ends with `ALL CHECKS PASSED` (204 tests), and the cheating
script from the Symptom section stops with `KeyError: 'patterns'`: there is nothing left
for it to read.

## What this does not establish

- The page has no automated browser test. Its script was syntax-checked and the server
  replies it depends on are tested, but nobody has asserted what the page draws.
- A player can still see *how many* guesses the bot has made and whether it solved. That
  is allowed by the interface, and it says nothing about the letters.
- `--show-bot` is still a way to give the word away. It is off by default.
