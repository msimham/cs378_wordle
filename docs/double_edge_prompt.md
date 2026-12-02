# Prompts: build Double Edge, phase 1

There are two prompts, one per partner, matching the split in `docs/double_edge_design.md`
§I.11. **Tony** pastes Prompt A, and **Mahitha** pastes Prompt B, each into their own Claude
Code session at the repository root.

**Before either of you runs one, make the kickoff commit together on `main`** (spec §I.13.2):
1. **`INTERFACES.md`:** the Double Edge section (messages, `Duel` methods, `DuelHistory`).
   Tony writes it, and Mahitha reviews it.
2. **`tests/fixtures/duel_example.jsonl`:** the CRANE/WHELP example game as the exact JSON
   messages.
3. **`DECISIONS.md`:** empty D5 and D6 headings.

Then each of you branches from that commit. Each prompt keeps its agent to its owner's
files (spec §I.13.1), so the two branches don't conflict. Add hand-written cases last, one
person at a time (spec §I.13.4).

---

## Prompt A: Tony, game side

We're adding a second game mode, **Double Edge**, to this repository. The full spec is
`docs/double_edge_design.md`.
- **Part I** is the new design.
- **Part II** is the existing bot design.
- **The interface** (messages and `Duel` methods) is in `INTERFACES.md`.

Read Part I in full, INTERFACES.md and DECISIONS.md before writing code.

**Your task is the game side of phase 1** (§I.7 step 1, and the Tony column of §I.11):
- `game/duel.py`: the pure core, with rules R1–R6, R8 and R9 (no R7 power-ups), plus
  `Match` (4 games, alternating first move).
- `game/duel_server.py`: the messages in §I.3.2, without `smoke`/`probe`/`swap`.
  - Both modes:
    - `--opponent friend`: two human seats.
    - `--opponent bot`: one human seat, plus the bot client started in the same process.
      Use `bot.duel_client` if it exists. If it doesn't exist yet, put the startup behind
      one function and test the bot mode with a fake client.
    - **How the bot is started (agreed after kickoff; INTERFACES.md §5–6):**
      - `DuelServer` has a `handler(ws)` method that is the websocket handler, as in
        `RaceServer`. Tests serve it with `websockets.serve(server.handler, "localhost", 0)`,
        so the server may not choose its own port.
      - When the human's `join` arrives in bot mode, start the bot as a task:
        `start_bot(url, name="bot", style=bot_style, seed=seed)`. `url` is
        `ws://localhost:<port>`, with the port the human connected to (read it from the
        human's websocket). Don't use the `--port` value, which a test may not use.
      - When `start_bot` is `None` (the default), use `bot.duel_client.run_duel_bot`.
        Mahitha's integration test passes `run_duel_bot` explicitly and checks that the bot
        joins and plays to `results`.
  - Chess clocks from the server clock, with the bot charged `bot_move_seconds` per move.
  - `"duel full"` for a third join.
  - Serves `demo/web/duel.html` at `/duel`, the way `demo/live.py` serves
    `demo/web/index.html`.
- `demo/web/duel.html`, with these screens:
  0. lobby: name, match length, Play a friend or Play the bot (Plain or Careful)
  1. choose secret
  2. play: the two exposure meters, the HUNT and DEFEND boards, clocks, guess box
  3. game over, with the score

  Follow the look of `demo/web/index.html` (dark theme, the same tile colors, the
  high-contrast toggle).
- `tests/test_duel.py` and `tests/test_duel_server.py`, as listed in §I.6.
  `test_duel_server.py` must play the CRANE/WHELP game through the real server and check
  that every message matches `tests/fixtures/duel_example.jsonl` exactly.
  - Include the worked example: the counts 448/448, 28/24, 2/11, 1/1, then an attack win on
    turn 5.
  - Include the leak invariant (§I.2): no message reveals a secret before `game_over`.

**Hard constraints:**
1. **Don't change the race mode.** `game/race.py`, `game/server.py`, `game/tui.py`, the
   existing demos, `results/*.json` and every existing test must behave exactly as before.
   `./check.sh` must still end with `ALL CHECKS PASSED`.
2. **Edit only the files listed under Tony in spec §I.13.1.** Create new ones only inside
   `game/`, `demo/web/` and `tests/test_duel*.py`.
   - Don't touch `bot/`, `bench/`, `checks/`, `check.sh` or `README.md`.
   - Don't touch `tests/conftest.py`, `pyproject.toml` or `game/rules.py`.
   - Don't touch the spec, or the D5 section of `DECISIONS.md`.
   - Don't create or edit anything in `tests/handwritten/` or `tests/fixtures/`.

   If you think one of these files needs a change, stop and tell me instead.
3. **`game/duel.py` must not import from `bot/`.** Mahitha's reference check depends on the
   two being independent.
4. **Time comes only from the server clock.** It is never a client's clock or the bot's real
   thinking time.
5. **Follow the agreed interface exactly.** If it needs to change, stop and say so. Don't
   change it on your own: Mahitha's code is being written against it.

**How to work:**
- Branch `double-edge-game` from `main`. Make small commits: core and tests, then server
  and tests, then page.
- End each commit message with the repository's usual `Co-Authored-By` line.
- Run `pytest -q` after each piece, and `./check.sh` before you finish.
- If the spec is ambiguous, stop and ask. Don't push and don't open a pull request.

**Report when done:**
- what you built, file by file
- the `./check.sh` result
- the exact commands to play a friend and to play the bot
- any judgment calls
- suggested spec changes before phase 2

---

## Prompt B: Mahitha, bot, checks and evidence

We're adding a second game mode, **Double Edge**, to this repository. The full spec is
`docs/double_edge_design.md`.
- **Part I** is the new design.
- **Part II** is the existing bot design, which this work extends.
- **The interface** (messages and `Duel` methods) is in `INTERFACES.md`.

Read Part I in full, the Part II sections listed in §I.9, INTERFACES.md and DECISIONS.md
before writing code.

**Your task is the bot side of phase 1** (§I.7 step 1, and the Mahitha column of §I.11):
- `bot/duel.py`: `DuelBot` (§I.4.1).
  - Score each guess as gain − λ·leak. The leak is exact, because the bot knows its own
    secret.
  - Endgame rules, in order: one answer left on theirs → guess it; own word fully
    exposed → guess the best candidate.
  - Stateless, with a memo keyed by `(my_secret, history)`.
  - Add `leak_weight` and `kind="duel"` to `BotSpec`/`make_bot`.
- `bot/duel_client.py`: the bot joins a duel over websockets as `"bot": true`. Expose an
  async entry point that `game/duel_server.py` can start in bot mode.
- `checks/ref_duel.py` and `python -m checks duel` (§I.5). This is an independent
  implementation of the outcome, public candidates and score, using the pattern table, not
  `game/duel.py`.
  - It compares against `Duel` on seeded random duels, including ones that reach the 7 + 7
    defend path.
  - Add it to `./check.sh`, and add a mutant case to `tests/test_checks.py`.
- `tests/test_duel_bot.py` and `tests/test_duel_integration.py` (§I.6).
  `test_duel_bot.py` must feed `tests/fixtures/duel_example.jsonl` to `bot/duel_client.py`
  through a fake websocket, and check the `DuelHistory` the bot builds. The integration
  test plays `DuelBot` against `DuelBot` through the real `game/duel_server.py`. If Tony's
  server isn't merged yet, write it and mark it skipped until it is, with the reason.

**Hard constraints:**
1. **Don't change the race mode or its evidence.** `GreedyBot`, the benchmark,
   `results/*.json`, the existing checks and every existing test must behave exactly as
   before. `./check.sh` must still end with `ALL CHECKS PASSED`.
2. **Edit only the files listed under Mahitha in spec §I.13.1.** Create new ones only
   inside `bot/`, `checks/`, `bench/` and `tests/test_duel_bot.py`,
   `tests/test_duel_integration.py`.
   - Don't touch `game/`, `demo/web/` or `INTERFACES.md`.
   - Don't touch `tests/conftest.py`, `pyproject.toml` or the spec.
   - Don't touch the D6 section of `DECISIONS.md`.
   - Don't create or edit anything in `tests/handwritten/` or `tests/fixtures/`.

   If you think one of these files needs a change, stop and tell me instead.
3. **`checks/ref_duel.py` must not import `game/duel.py`.** It may import `game/rules.py`
   only in the same way the existing checks do (as the thing under test, never as a helper).
4. **Reuse the existing pieces** (`WordLists`, `PatternTable`, `CandidateFilter`,
   `partition_counts`, `EntropyScorer`, `pick_best`) instead of writing new ones. With
   `leak_weight=0`, `DuelBot` must pick the same guess `GreedyBot` would on the same
   candidates, and a test must show it.
5. **Determinism:** the same seed gives the same bot moves and the same check results.

**How to work:**
- Branch `double-edge-bot` from `main`. Make small commits: bot and tests, then reference
  check, then client, then integration test.
- End each commit message with the repository's usual `Co-Authored-By` line.
- Run `pytest -q` after each piece, and `./check.sh` before you finish.
- If the spec is ambiguous, stop and ask. Don't push and don't open a pull request.

**Report when done:**
- what you built, file by file
- the `./check.sh` result
- how long one `DuelBot` move takes (p50 and p95 over 200 moves)
- any judgment calls
- suggested spec changes before phase 3 (the D5 tournament)
