# Decisions

One entry per decision, with the evidence and the commit it was measured at. Numbers are
pasted from `python -m bench.summary` and `python -m checks mutation`. Design rationale is
in [docs/bot_design.md](docs/bot_design.md).

Repository: https://github.com/msimham/cs378_wordle

> **Referee:** the committed results were produced with `--referee b` (the bot's own
> `feedback_b`). Since merging Tony's code, `./check.sh` re-runs every benchmark with
> `game.rules.feedback` as the referee (numpy 2.5.5, from `requirements.txt`). It reproduces
> every committed `results_sha256` exactly. Tony's `feedback` also matches the bot's table
> on all 30,030,180 pairs and replays Selby's tree with 0 mismatches.

---

## D2. Bot guess pool: `candidates` or `all` (owner: B, graded)

**Options.** Guess only words that could still be the answer (`candidates`), or any of the
12,972 allowed words (`all`).

**Evidence** (`results/greedy_*_entropy.json` at commit d296d65, all 2,315 answers):

| pool | opener | avg | total | max | >6 guesses | full run, no memo | move p95, no memo |
|---|---|---|---|---|---|---|---|
| all | soare | **3.4644** | 8,020 | **6** | **0** | 59.1 s | 27.6 ms |
| candidates | raise | 3.5991 | 8,332 | 8 | 11 | 0.48 s | 0.22 ms |
| *optimum (Selby, SALET)* | salet | 3.4212 | 7,920 | | | | |

- The run time and p95 columns come from `python -m bench --no-memo`, which gives identical
  results. With the memo on, which is the default, the full `all` run takes 4.3 s.
- `candidates` fails 11 answers. One example is WATCH: `raise tangy caput batch hatch latch match watch`.
  With 7 `_atch` words left, `candidates` must try them one at a time. `all` can spend one
  guess that tells them apart.

**Decision: `all`.**
- It is the only option that meets the proposal's claim "never more than six guesses".
- It takes 312 fewer guesses in total than `candidates`.
- It is 100 guesses (0.043 per game) above the proven optimum.

**Cost accepted.** About 28 ms per move, against 0.2 ms for `candidates`. That is invisible
in a race against humans.

---

## D3. Winner rule: fewest guesses, or first to solve (owner: A)

**Choice.** How the server ranks a race.
- `fewest_guesses` (chosen): the fewest guesses wins, and equal guesses share a place.
  Finish time is never compared.
- `first_to_solve` (rejected): whoever solves earliest wins. This is the obvious rule for
  something called a race, and it was the first idea.

The worry with `first_to_solve` was the bot. It answers in milliseconds and a person takes
seconds, so the clock might decide every race before skill could.

**Change.** Both rules are in the code, so the comparison runs on the real ranking.
- `0c2ae0a`: the interface drops time as a tiebreak.
- `b0fb1fd`: `Race.ranking()` ranks by fewest guesses, and ties share a place.
- `fd58bc9`: `first_to_solve` added as a second rule (`--rule` on the server), kept only so
  this comparison can run.
- `game/compare_rules.py`: the comparison itself.

**Check.** `python -m game.compare_rules --live 25`. Every one of the 2,315 answers is
raced twice through the real `Race` class, once per rule: the bot against one opponent.
- The guesses are replayed from committed files. The bot's are its benchmark games, the
  perfect player's are Selby's optimal tree, and the random player's are the baseline's.
- Only the clock is made up: the bot guesses every 0.05 s and the opponent every 5 s.
- "Fewer guesses, still lost" counts races where the opponent needed fewer guesses than
  the bot and the rule still gave the bot first place.

| opponent | rule | opponent wins | draws | bot wins | fewer guesses, still lost |
|---|---|---|---|---|---|
| perfect player (Selby) | fewest_guesses | 551 | 1,304 | 460 | 0 |
| perfect player (Selby) | first_to_solve | 0 | 0 | 2,315 | 551 |
| random player (seed 0) | fewest_guesses | 415 | 840 | 1,060 | 0 |
| random player (seed 0) | first_to_solve | 0 | 0 | 2,315 | 415 |

```
real bot, real server, 25 races: whole solve took min 0.6 ms, median 7.8 ms, max 19.6 ms
```

- **Under `first_to_solve` the bot wins all 2,315 races, even against a perfect player.**
  In 551 of them the perfect player needed fewer guesses and lost anyway.
- **Under `fewest_guesses` the same perfect player wins 551, draws 1,304 and loses 460.**
  The result follows the guessing.
- **The clock is the only thing `first_to_solve` measures here.** The real bot's whole
  solve took about 20 ms at most over real websockets (19.6 ms in the run above, 23.4 ms
  in another; this number changes a little between runs, the table does not). With `--human-seconds 1` the table is
  identical. With `--human-seconds 0.01` (faster than the bot, which no person is) it
  flips: the perfect player wins all 2,315. The `fewest_guesses` rows do not move at all.
- One race by hand: for WATCH the bot plays `soare clint bumph hatch watch` (5) and Selby's
  player `salet corby humph watch` (4). `fewest_guesses` gives it to the opponent, and
  `first_to_solve` gives it to the bot.

`tests/test_compare_rules.py` pins these numbers, and `./check.sh` runs it.

**Response.**
- **Accepted: `fewest_guesses` is the default.** `first_to_solve` stays in the code only
  for this comparison.
- **Cost accepted: draws are the most common result.** Against the perfect player 1,304 of
  2,315 races (56%) are draws. A time tiebreak would remove them, and would hand every one
  to the bot, so we kept the draws.
- **Added because of this choice: the shrinking time limit** (`f5a912f`). Once time stops
  deciding the winner, nothing pushes a slow player to finish. So each human solve halves
  the time left. Bot solves do not, because the bot would halve every race in its first
  second.
- **Rejected: slowing the bot down on purpose.** The winner would then depend on a number
  we picked.

**What this does not establish.** The opponents are stand-ins, not people. We have no
recorded human games, and the 5 s per guess is an assumption. The conclusion only needs
people to be slower than about 20 ms per race, but how often a real person beats the bot on
guesses is not measured.

---

## D4. Validation method: our own second implementation, or also Selby's tree (owner: B, graded)

**Options.**
1. Compare the feedback function with an independently written second implementation on
   all 30,030,180 pairs.
2. *Also* replay Selby's published optimal SALET tree: 2,315 paths and 7,920 steps, each
   with its expected pattern.

**Evidence** (`python -m checks mutation` at commit d296d65). Each mutant is a broken
`feedback` with one realistic bug:

| Mutant | All-pairs mismatches | Selby mismatches | all-pairs time | Selby time |
|---|---|---|---|---|
| M1 yellows before greens | 636,325 | 173 | 7.5 s | 0.01 s |
| M2 yellow supply never used up | 1,676,258 | 93 | 5.4 s | 0.01 s |
| M3 yellows right to left | 1,676,258 | 93 | 9.7 s | 0.01 s |
| M4 digit order reversed | 19,518,214 | 4,512 | 9.8 s | 0.02 s |
| M5 green/yellow swapped | 23,317,956 | 7,572 | 11.4 s | 0.02 s |
| M6 repeated letter always gray | 983,850 | 1,071 | 11.0 s | 0.02 s |
| **Coverage** | 30.0 M pairs | 7,920 steps | | |

(The all-pairs times are with 15 workers.)

- M2 and M3 have identical counts on purpose: both go wrong on exactly the same pairs. Those
  are the pairs where the guess repeats a letter more times than the answer has left.
- **Both methods catch every mutant.** The design guessed that Selby might miss M3. It
  doesn't, because the optimal paths contain enough repeated-letter guesses.
- **What only Selby can catch is a shared misreading.** Suppose both partners misread a rule
  the same way. Then the two implementations agree with each other, and the all-pairs check
  passes by construction. The Selby tree is the only outside source, so it is the only check
  that would fail.
- Today Selby already validates B's code: `feedback_b` and the table replay the tree with
  0 mismatches and exactly 7,920 guesses.

**Decision: use both.**
- All-pairs gives complete coverage of every pair.
- Selby is independent of both partners, which is the only defense against a shared
  misreading, and it costs well under a second.

---

## D5. Leak weight λ: does the defend term matter? (owner: B, graded)

**Question.** The duel bot scores a guess as gain − λ · leak: how much it learns about the
opponent's word minus what it gives away about its own. Is λ > 0 better than the plain
Wordle bot (λ = 0)? If not, Double Edge is just "Wordle where your opponent picks the word".

**Decision rule, written before running** (design §I.4.3): λ's points rate against λ = 0 is
(wins + ½ draws) / games, with the normal 95% interval. If no λ > 0 has an interval entirely
above 0.5, the defend term is cosmetic. Otherwise the λ with the highest rate is the default.

**Evidence** (`python -m bench.duel --out results/duel_tournament.json`, branch `phase-2-3`
off 6fd51a0; 200 seeded answer pairs per pairing, each played twice with the first move
swapped, 4,000 games through `game/duel.py`; person-vocabulary bots as in D7; power-ups off):

| λ vs λ = 0 | games | wins | losses | points rate | 95% interval |
|---|---|---|---|---|---|
| 0.25 | 400 | 300 | 100 | 0.750 | 0.708–0.792 |
| 0.5 | 400 | 311 | 89 | 0.777 | 0.737–0.818 |
| 1 | 400 | 313 | 87 | 0.782 | 0.742–0.823 |
| **2** | 400 | **319** | 81 | **0.797** | **0.758–0.837** |

| head to head (a vs b) | a's rate | 95% interval |
|---|---|---|
| 0.5 vs 0.25 | 0.552 | 0.504–0.601 |
| 1 vs 0.25 | 0.578 | 0.529–0.626 |
| 2 vs 0.25 | 0.547 | 0.499–0.596 |
| 1 vs 0.5 | 0.470 | 0.421–0.519 |
| 2 vs 0.5 | 0.472 | 0.424–0.521 |
| 2 vs 1 | 0.490 | 0.441–0.539 |

- **The defend term is real:** every λ > 0 beats λ = 0 about 3 games in 4, with every
  interval well above 0.5. Not giving your own word away matters as much as finding theirs.
- **Decision by the rule: λ = 2** (`CAREFUL_LEAK_WEIGHT`, the careful style).
- **Caveat, reported honestly:** among λ = 0.5, 1 and 2 the head-to-head results are within
  noise (all intervals include 0.5; 0.5 even edges the others). The rule picks 2 on the
  rate against λ = 0; the data can't separate 0.5–2 from each other. λ = 0.25 is a little
  weaker than the rest.
- **Smoke (bot power-up, phase 3):** λ = 2 with Smoke against λ = 2 without, same 400
  games: rate 0.520 (0.471–0.569). It smoked in 399 of them (usually its opener), but the
  gain isn't significant. It stays on: it's legal play and costs nothing.
- Determinism: `./check.sh` replays the first 3 pairs of every pairing (and the Smoke run)
  and requires identical games, and checks the file's `games_sha256`.

---

## D6. Defend rule and the 7-guess limit (owner: A) — proposed, for Tony to confirm

**Question** (design §I.8, §I.10): how often does a game reach the defend rule (both players
use all 7 guesses), and is 7 the right limit?

**Evidence** (the D5 tournament above, 4,000 bot games):

| | |
|---|---|
| endings | **solved 4,000**, defended 0, draw 0 |
| game length (guesses by both players) | 1: 3 · 2: 34 · 3: 270 · 4: 963 · 5: 1,494 · 6: 829 · 7: 330 · 8: 59 · 9: 14 · 10: 4 |
| most guesses used by one player in any game | 5 of 7 |
| first mover wins | 2,111 / 4,000 = 52.8 % |

- Both players leak with every guess, so words are found fast: a game is usually over by
  each player's third guess. This confirms the §I.10 worry that games could be short.
- The 7-guess limit never binds between bots, and the defend rule never decides a game.
  People need more guesses than the bot (D7: about 3.6 for the bot), so for people the limit
  and the defend rule are a backstop, not the main way to win.
- The first-mover edge is small, and a match alternates who moves first (R2), so a match
  is fair.

**Proposed decision: keep 7 guesses and the defend rule.** They cost nothing, are tested
(including the defend win and draw in `tests/test_duel.py` and `checks duel`), and bound
games against people who play slowly or defensively. Raising the limit would change
nothing for bots; lowering it would make the defend path reachable but would turn many
attack wins into defend wins, a different game. Revisit with logs of human games.

---

## D8. Power-up rules left open by the spec (owner: A and B) — settled in phase 2

- **Swap respects Probe:** a swap must also agree with the opponent's probe answers, so
  R7's promise ("nothing the opponent has learned becomes false") holds as written.
- **Probe's answer is the leak rule's one exception:** it goes to the prober only.
- **Sitting out:** Probe and Swap use turns, not guesses, so one player can run out of
  guesses first; they are skipped until the other has used theirs.
- **Smoke is not a turn:** it costs no clock time and arms your next guess. The opponent
  learns of it with that guess (`"smoked": true`), not before.
- Evidence that the code follows these: `python -m checks duel` (0 mismatches against the
  bot side's rules in 400 seeded games covering every power-up edge, and four power-up
  mutants caught in `tests/test_checks.py`).

**Shared author: how much the checks prove.** The project's checks rely on two authors
checking each other (design §I.5). Who wrote each piece:

| piece | author |
|---|---|
| `game/duel.py` phase 1 rules, `game/duel_server.py`, `demo/web/duel.html` (phase 1) | Tony |
| `bot/duel.py`, `bot/duel_client.py`, `checks/ref_duel.py` (phase 1) | Mahitha, with the agent |
| power-ups in `game/duel.py`, `game/duel_server.py`, `duel.html` | the agent (Claude), for Mahitha |
| power-ups in `checks/ref_duel.py` | the same agent |
| `tests/handwritten/test_duel_rules_cases.py`, `test_duel_bot_cases.py` | the agent, at Mahitha's request (§I.5 asks for a person) |

- So for **power-ups**, `checks duel` compares two implementations by one author. It still
  catches slips (state bookkeeping, clock charges, refusal order), and the mutants show it
  can fail, but a misreading of R7 shared by both would pass. The page's `swapOptions` is
  likewise checked against the core by `tests/test_duel_page.py`, same author.
- The **hand-written cases** were worked out from the rules and §I.1, not read from the
  code, and they passed on the first run. They are hash-locked, but they aren't the
  independent evidence §I.5 asks for.
- **To restore independence:** Tony reviews the power-up code and the rules cases; Tony (or
  another person) reviews or replaces the bot cases. Then run `python -m checks sums --update`.

---

## D7. What the duel bot knows: the answer list, or a person's vocabulary (owner: B)

**Question.** The game draws secrets from Wordle's 2,315 answers and accepts any of the 12,972
legal guesses, for everyone. Should the bot also *know* those 2,315, and guess with words
like SOARE that few people know? A regular NYT Wordle player knows neither the list nor
those words. They know "it'll be an everyday word".

**Options.**
- `answers`: possible secrets are exactly the 2,315 answers, and the bot guesses from all
  12,972 words (the race bot's setup, D2).
- `scowl60`: possible secrets and guesses are SCOWL size 60, the standard spell-check
  dictionary (`data/scowl60.txt`, 5,054 legal words), plus the 60 answers SCOWL lacks (ADMIN,
  CYBER, DONUT…), so every real answer is still possible: 5,114 words. The bot can't tell
  which of them are answers, and the decoys include PANDA, OASIS and LAWNS.

**Evidence** (`python -m bench.vocab --out results/duel_vocab.json`, branch
`human-vocab-bot` off 033a134):

| vocab | plain Wordle avg | total | max | >6 | opener | move p95 |
|---|---|---|---|---|---|---|
| answers | 3.4644 | 8,020 | 6 | 0 | soare | 0.02 ms |
| scowl60 | 3.6328 | 8,410 | 6 | 0 | tares | 4.7 ms |

| duel, 600 games each (300 answer pairs, each bot first once) | answers wins | scowl60 wins | avg points answers / scowl60 |
|---|---|---|---|
| careful (λ = 1) | **60.2 %** | 39.8 % | 16.32 / 12.69 |
| plain (λ = 0) | **59.0 %** | 41.0 % | 17.87 / 14.23 |

- Knowing the list is worth about 60/40 head to head, and 0.17 guesses per Wordle game.
- The `scowl60` bot is still a strong player: it never needs more than 6 guesses.
- Building it surfaced a bug in the careful style: with two candidates left and every
  splitting guess leaking more than it gained, a guess that tells it nothing scored 0 and
  won, so the bot stalled (ABBEY, ABIDE, ABLED… with DONUT/DONGS left). Fixed: no blank
  guesses while a useful one exists (`bot/duel.py`; regression test in `tests/test_vocab.py`).

**Decision: `scowl60` for the bot that plays people** (`run_duel_bot`, `python -m
bot.duel_client`, the server's bot mode). The game's rules are unchanged. The bot keeps the
better *reasoning* (exact entropy and leak) but has a person's *knowledge*. `vocab="answers"`
remains as the harder opponent (`--vocab answers`).

**Cost accepted.** A 66 MB pattern table (12,972 × 5,114, built once in about 4 s, cached in
`.cache/`), and moves about 5 ms instead of 0.02 ms at p95.

---

## Smaller decisions (one line each; rationale in the design doc)

- **The pattern table is built by the bot side (B)**, not A as the proposal listed. Only the
  bot uses it. A provides `feedback()` only. *Change from proposal: tell A, note in README.*
- **Filtering is done only by the bot** (`CandidateFilter`). Players and the server don't
  need it, so it is off A's list. *Change from proposal.*
- **Winner rule:** see D3 above. B's reference ranker implements the same rule
  independently (`checks/ref_ranker.py`).
- **The scorer comparison stays cut**, as in the proposal. `entropy` is graded. `worst_case`
  exists only to show that adding a scorer is one small class (design §0.2).
- **Tie-break:** highest score, then a still-possible answer, then alphabetical. Entropy sums
  over sorted group sizes, so equal splits tie exactly (design §4.4–4.5).
- **Stateless bot:** every call rebuilds the candidates from the history. The memo caches a
  pure function, and the results are identical with it off (design §4.8).
- **Baseline randomness** comes from SHA-256 of (seed, history), not a random generator. It
  is stable across game order, processes, and versions (design §4.9). Seeds 0/1/2 total
  9,113 / 9,327 / 9,328 guesses, against greedy's 8,020.
- **The floor check uses integers:** `total_guesses >= 7920`. The rounded 3.4212 would flag
  the true optimum, 3.42116…, as a bug (design §4.10).
- **Selby tree downloaded, not regenerated:** `salet.easy.origwords.tree` from Selby's repo
  at a pinned commit, with its SHA-256 in `data/SOURCES.md`. It is the output of his solver,
  so it can be regenerated with `wordle.cpp` if required.
- **Pattern encoding (agreed at integration):** the first letter is the most significant
  digit (`color * 3**(4 - i)`). Tony's draft had the reverse. `game/rules.py` was switched,
  and it is the same bug as mutant M4, which the all-pairs check would have caught.
- **Bot joins races as an ordinary websocket client** (`bot/client.py`, `"bot": true` on
  join). In hard-mode races it uses the `candidates` pool. Those words are consistent with
  every pattern so far, so they always satisfy the hard-mode rule.
- **Benchmark multiprocessing is not worth it:** 4 workers ran in 4.0 s against 4.3 s for
  one, because the memo already removes the repeated work. `--workers` exists, but the
  default is 1. The all-pairs check does use workers: 8.7 s against about 80 s on one core.
