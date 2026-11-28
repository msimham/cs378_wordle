# Debugging story: the two halves read the colors in opposite directions

One real bug, in the order the course guide asks for: symptom, cause, fix, check.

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
