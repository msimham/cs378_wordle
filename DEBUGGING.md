# Debugging story: the browser demo gave away the secret

One real bug, in the order the course guide asks for: symptom, cause, fix, check.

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
