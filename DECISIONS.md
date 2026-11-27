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

## Smaller decisions (one line each; rationale in the design doc)

- **The pattern table is built by the bot side (B)**, not A as the proposal listed. Only the
  bot uses it. A provides `feedback()` only. *Change from proposal: tell A, note in README.*
- **Filtering is done only by the bot** (`CandidateFilter`). Players and the server don't
  need it, so it is off A's list. *Change from proposal.*
- **Winner rule (D3, A's server implements it):** fewest guesses wins, and equal guesses is
  a draw. Time is never a tiebreak, because the bot would win every tie on speed. B's
  reference ranker implements it (`checks/ref_ranker.py`).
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
