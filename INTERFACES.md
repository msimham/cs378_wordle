# Shared interfaces (DRAFT for day 1, not yet agreed)

Three seams between Game (A) and Bot (B). Everything else is private to each folder.

## 1. Words and feedback (`game/rules.py`)

Word lists live in `data/`:

- `data/answers.txt`: 2,315 possible answers
- `data/allowed.txt`: 10,657 extra legal guesses (does NOT include the answers)
- Legal guesses = answers + allowed = 12,972 words. Feedback table shape = 12,972 x 2,315 = 30,030,180 pairs.

```python
GRAY, YELLOW, GREEN = 0, 1, 2

def feedback(guess: str, answer: str) -> int:
    """Pattern as a base-3 number: position i contributes color * 3**(4 - i),
    so the first letter is the most significant digit (agreed with the bot side;
    e.g. SPEED vs ABIDE = gray gray yellow gray yellow = 0*81+0*27+1*9+0*3+1 = 10).
    0 = all gray, 242 = all green. Repeated letters follow NYT rules:
    greens first, then yellows left to right, limited by how many of
    that letter remain unmatched in the answer."""

def pattern_str(code: int) -> str:
    """242 -> 'GGGGG', 0 -> '-----', yellow is 'Y'."""

def normalize(word: str) -> str:
    """Strip whitespace, lowercase."""

def check_guess(word: str, history: list[tuple[str, int]], hard: bool) -> str | None:
    """None if legal, else a reason string. Normal mode: word must be one of
    the 12,972 legal guesses. Hard mode (NYT rule): also every green letter
    stays in its spot, and every revealed letter appears at least as many
    times as it was shown green or yellow in a single earlier guess. Yellows
    may repeat their spot and gray letters may be reused."""

def filter_candidates(words: list[str], guess: str, pattern: int) -> list[str]:
    """Words w with feedback(guess, w) == pattern."""

def pick_secret(seed: int) -> str:
    """random.Random(seed).choice(answers)."""

WIN = 242
MAX_GUESSES = 6
```

Rejected guesses (unknown word or hard-mode violation) do not count toward the 6.

Why an int: it fits in one byte, so the precomputed table is a 30 MB `uint8` NumPy array (`table[guess_index, answer_index]`), and the bot can bucket the remaining answers with `np.bincount` instead of a Python loop.

Precomputed table: owned by the bot side (`python -m bot.patterns build`, cached in `.cache/`, gitignored), since only the bot uses it. Row order = sorted legal guesses, column order = `answers.txt` order (also sorted). `checks/allpairs.py` verifies `rules.feedback` against it on all 30,030,180 pairs. Candidate filtering is likewise done by the bot (`bot/candidates.py`); `filter_candidates` above is not used by the game.

## 2. Player interface (what the bot implements)

```python
class Player:
    name: str
    def next_guess(self, history: list[tuple[str, int]]) -> str:
        """history = [(guess, pattern_code), ...] for this player only."""
```

The bot never sees the secret. It joins a race through the same websocket client a human uses, so the server cannot tell it apart from a person.

## 3. Race server

Pure core, no networking, so tests can drive it with fake players and fake clocks:

```python
class Race:
    def __init__(self, secret: str, player_ids: list[str], rule: str = "fewest_guesses", hard: bool = False, time_limit: float = 300,
                 bots: list[str] = ()): ...
    deadline: float  # read-only, current race end time
    def drop(self, player_id: str) -> None: ...
    def guess(self, player_id: str, word: str, t: float) -> GuessResult: ...
    def ranking(self) -> list[Standing]: ...
    def done(self, t: float | None = None) -> bool: ...

GuessResult: legal: bool, pattern: int | None, guess_number: int, solved: bool, finished: bool, reason: str | None
RaceError:   raised for an unknown player, a player who already finished, or a guess after the deadline ("race over"). A rejected word is not an error: it returns legal=False with a reason and does not count.
Standing:    player_id, solved: bool, guesses: int, finish_time: float | None, place: int, dropped: bool
```

- `t` is the server's arrival time, never a client clock.
- `rule="fewest_guesses"`: solved first, then fewer guesses. Equal guesses share a place (1, 1, 3); time is not a tiebreak, because the bot answers in milliseconds and would win every tie.
- `rule="first_to_solve"`: solved first, then earlier `finish_time`. Kept runnable for the winner-rule comparison.
- `time_limit` (seconds, default 300, clock starts at t=0) sets the starting `deadline`. Guesses with t > deadline raise "race over"; t == deadline is accepted.
- Each human solve at time t halves the time left: `deadline = t + (deadline - t) / 2`. Players in `bots` do not trigger it, because the bot solves in milliseconds and would halve every race. Six misses do not trigger it either.
- `done(t)` is True once every player is finished, or t > deadline. `done()` without t only checks finishes, so the server must pass the current time.
- Unsolved players (6 misses, dropped connection, or out of time) rank last, tied with each other.
- `drop(player_id)` (called on disconnect): an unfinished player forfeits, counts as finished for `done()`, and later guesses raise "player dropped". A player who already finished keeps their result. Dropping never changes the deadline.
- Illegal guesses do not count as a guess.

### Websocket messages (JSON, one object per message)

Client to server:

```json
{"type": "join",  "name": "tony", "bot": false}
{"type": "guess", "word": "salet"}
```

Server to client:

```json
{"type": "joined",   "player_id": "p2", "max_guesses": 6, "hard": false, "feedback": "server"}
{"type": "start",    "players": ["tony", "mahitha", "bot"], "seconds_left": 300}
{"type": "feedback", "guess": "salet", "pattern": 34, "guess_number": 1}
{"type": "invalid",  "word": "xxxxx", "reason": "not in word list"}
{"type": "deadline", "seconds_left": 100.0}
{"type": "left",     "name": "mahitha"}
{"type": "progress", "name": "bot", "guesses": 3, "solved": false}
{"type": "results",  "secret": "crane", "ranking": [{"name": "bot", "guesses": 3, "solved": true, "place": 1, "dropped": false}]}
{"type": "error",    "reason": "race full"}
```

Times sent to clients are `seconds_left`, never server clock values, since every laptop's clock differs. `bot: true` on join marks a bot (trust-based) so its solves do not halve the time. `error` with "expected join", "race full" or "name taken" is followed by the server closing the connection; "unknown message type" is not.

Disconnects: in the lobby the player is removed (slot and name free again; player ids are never reused). Mid-race the player is dropped and everyone else gets `left`; a player who already finished keeps their result.

Server command: `python -m game.server --players N --seed S [--hard] [--rule fewest_guesses|first_to_solve] [--time-limit 300] [--feedback server|client]`. `RaceServer(secret, n_players, hard=False, rule="fewest_guesses", time_limit=300, feedback="server")`; pass everything after n_players by keyword.

Feedback location (`feedback=`): "server" (default) sends `pattern` in each `feedback` reply. "client" adds `"secret"` to `start`, adds `"feedback": "client"` to `joined`, and drops `pattern` from `feedback` replies so each client computes it with `rules.feedback`; the server still validates and ranks. Client mode breaks the leak rule by design and exists only for the comparison.

Leak rule: the secret appears only in `results`, sent after `Race.done()`. `progress` shows opponents' guess counts, never their letters or patterns (patterns would leak information about the shared word).

---

# Double Edge (second game mode)

Agreed at the Double Edge kickoff. The design and rules are in `docs/double_edge_design.md`
(Part I). **This section is the contract both halves build against.** Where it is more
specific than the design doc, this section wins. Change it only in a commit to `main` that
both partners have seen.

Two players hunt each other's secret word. Each guess is scored on both secrets, and both
players see both patterns.

## 4. Pure core (`game/duel.py`, owner A)

No networking. Tests drive it with fake clocks, like `Race`.

```python
class DuelError(Exception): ...   # unknown player, not your turn, game over, power-up used, not a letter

@dataclass(frozen=True)
class DuelGuessResult:
    legal: bool
    patterns: dict[str, int] | None   # secret owner's player_id -> pattern; None when not legal
    guesses_used: int                 # this player's counted guesses (unchanged by a rejected word)
    solved: bool                      # all green on the opponent's secret
    reason: str | None = None         # why the word was rejected
    smoked: bool = False              # the pattern on the guesser's own word is hidden

@dataclass(frozen=True)
class Turn:                           # the core sees everything; shown() is what the opponent saw
    player_id: str
    word: str | None                  # the guess; None for a probe or swap
    patterns: dict[str, int]          # secret owner -> pattern (both, even when smoked); {} for probe/swap
    kind: str = "guess"               # "guess" | "probe" | "swap"
    smoked: bool = False
    letter: str | None = None         # probe only
    present: bool | None = None       # probe only
    def shown(self, owner: str) -> int | None: ...  # pattern on owner's word as shown, None if not

@dataclass(frozen=True)
class Outcome:
    winner: str | None                # None = draw
    reason: str                       # "solved" | "defended" | "flag" | "forfeit" | "draw"

class Duel:
    def __init__(self, secrets: dict[str, str], first: str, *, max_guesses: int = 7,
                 clock_seconds: float = 120, bots: Iterable[str] = (),
                 bot_move_seconds: float = 15): ...
    to_move: str                                      # read-only
    turns: list[Turn]                                 # read-only copy: guesses, probes, swaps
    def guess(self, player_id: str, word: str, t: float) -> DuelGuessResult: ...
    def smoke(self, player_id: str, t: float) -> None: ...         # R7; not a turn
    def probe(self, player_id: str, letter: str, t: float) -> bool: ...  # R7; uses the turn
    def swap(self, player_id: str, word: str, t: float) -> str | None: ...  # R7; None or why refused
    def swap_options(self, player_id: str) -> list[str]: ...       # answers a swap could pick now
    def powers_left(self, player_id: str) -> list[str]: ...        # of "smoke", "probe", "swap"
    def secret(self, player_id: str) -> str: ...                   # current (after any swap)
    def drop(self, player_id: str, t: float) -> None: ...      # the other player wins, "forfeit"
    def clocks(self, t: float) -> dict[str, float]: ...        # seconds left per player
    def public_candidates(self, owner: str) -> int: ...       # design R8
    def done(self, t: float) -> bool: ...                       # also True once a clock runs out
    def outcome(self, t: float) -> Outcome | None: ...         # None until done
    def score(self, t: float) -> dict[str, dict[str, int]]: ...  # {"win","speed","clock","cover","total"} per player
```

- `t` is seconds since the game's `start`, measured by the server clock.
- A rejected word doesn't count, doesn't end the turn, and doesn't stop the clock.
- The mover's clock runs from the end of the previous legal guess (or from `t = 0`).
- A player in `bots` is charged exactly `bot_move_seconds` per legal guess, whatever `t` says.
- **Running out of time ("flag"):** a guess is too late when the time it uses (for a person,
  `t` minus the start of their turn; for a bot, `bot_move_seconds`) is at least the time they
  have left. Exactly 0 left counts as run out. The guess doesn't count: `guess` raises
  `DuelError("game over")`, the mover loses with reason `"flag"`, and their clock shows 0.
  `done(t)` is also True once a person's clock has run out, even with no guess. A bot's
  clock doesn't run in real time, so a bot runs out only when it sends a guess.
- `drop(player_id, t)`: the other player wins with reason `"forfeit"`. Only the leaver's
  clock is charged: if it was the leaver's turn and they are a person, up to `t`. The other
  player's clock keeps what it had at the start of their turn. A bot is charged only per guess.
- `public_candidates(owner)` = how many of `rules.ANSWERS` give the shown pattern for every
  guess in `turns` (`Turn.shown`: a smoked pattern on the smoker's own word isn't shown, and
  probe answers never count). It uses `game.rules` only, never `bot/`.
- **Power-ups** (design R7), each once per game per player; using one twice raises
  `DuelError("power-up used")`. All three need it to be your turn.
  - `smoke` is not a turn: no clock charge, you are still to move. Your next guess is
    smoked (`DuelGuessResult.smoked`, `Turn.smoked`).
  - `probe(letter)` (one letter a-z, else `DuelError("not a letter")`) and `swap(word)` use
    the turn but not a guess, and are charged and can flag exactly like a guess.
  - `swap(word)` returns a reason and changes nothing unless `word` is an answer, isn't
    your current word, gives the shown pattern for every guess the opponent saw on your
    word, and agrees with every probe answer the opponent got.
- **Sitting out:** a player who has used all their guesses is skipped; the other keeps
  moving until they have used theirs too, and then the defend rule decides.
- Guesses count only `kind == "guess"` turns (for the 7-guess limit, `speed` and defend).
- Score (design R9):
  - `win`: 10 to the winner (solved, defended, flag or forfeit).
  - `speed`: winner only, 2 × unused guesses.
  - `clock`: both players, `floor(seconds_left / 15)`.
  - `cover`: both players, `floor(log2(public_candidates(own secret)))` at the end.
  - A draw gives no `win` or `speed`.
- `Match(players: list[str], games: int = 4)` creates each `Duel`, with first move
  alternating (game 1: `players[0]`), and adds up `score`:

  ```python
  class Match:
      players: list[str]
      games: int
      duels: list[Duel]                       # games started so far, oldest first
      def new_game(self, secrets: dict[str, str], **duel_kwargs) -> Duel: ...
          # starts the next game; duel_kwargs go to Duel (max_guesses, clock_seconds, ...);
          # DuelError("match over") after `games` games
      def totals(self, t: float) -> dict[str, int]: ...
          # sum of each player's game "total"; t is used only for an unfinished game
  ```

## 5. Bot interface (`bot/duel.py`, owner B)

```python
DuelHistory = Sequence[tuple[str, int | None, int | None]]
# one entry per legal guess, oldest first: (word, pattern on MY secret, pattern on THEIR secret)
# None only when the pattern was hidden (phase 2 Smoke)

class DuelPlayer(Protocol):
    def choose_secret(self, seed: int) -> str: ...
    def next_move(self, my_secret: str, history: DuelHistory) -> str: ...   # a guess word
```

The bot client builds `DuelHistory` from `guessed` messages: `(msg["word"],
msg["patterns"][my_name], msg["patterns"][their_name])`.

**Starting the bot from the server** (bot mode):

```python
# bot/duel_client.py
async def run_duel_bot(url: str, *, name: str = "bot", style: str = "careful", seed: int = 0,
                       vocab: str = "scowl60") -> None
```

`game/duel_server.py` calls it as a task when the human's `join` arrives:
`start_bot(url, name="bot", style=bot_style, seed=seed)`, where `url` is
`ws://localhost:<port>` for the port the human connected to. So it also works when a test
serves `DuelServer.handler` with `websockets.serve(..., "localhost", 0)`. Until the client
exists, the server tests pass in a fake with the same signature.

## 6. Duel websocket messages (`game/duel_server.py`, owner A)

JSON, one object per message. Player names key the `patterns`, `clocks`,
`public_candidates`, `secrets` and `score` maps. A server message sent to "both" goes to
each player in join order.

Client to server:

```json
{"type": "join",   "name": "alice", "bot": false}
{"type": "secret", "word": "crane"}
{"type": "guess",  "word": "moist"}
{"type": "smoke"}
{"type": "probe",  "letter": "e"}
{"type": "swap",   "word": "crave"}
```

Server to client:

| message | to | when |
|---|---|---|
| `{"type": "joined", "player_id": "p1", "max_guesses": 7, "clock_seconds": 120, "games": 1, "opponent": "friend"}` | the joiner | after a valid join. `opponent` is `"friend"` or `"bot"`. |
| `{"type": "choose_secret", "game": 1, "seconds_left": 40}` | both | when both seats are filled, and before each later game |
| `{"type": "secret_set", "word": "crane"}` | the chooser only | after a valid `secret` (an answer from the 2,315) |
| `{"type": "start", "game": 1, "players": ["alice", "bob"], "first": "alice"}` | both | when both secrets are set; `t = 0` |
| `{"type": "turn", "to_move": "alice", "clocks": {"alice": 120.0, "bob": 120.0}}` | both | after `start` and after every legal guess that doesn't end the game |
| `{"type": "guessed", "by": "alice", "word": "moist", "patterns": {"alice": 0, "bob": 0}, "smoked": false, "public_candidates": {"alice": 448, "bob": 448}}` | both | after a legal guess. If `smoked`, the opponent's copy has `null` for the guesser's own pattern; the guesser's copy has both. |
| `{"type": "smoke_set"}` | the smoker only | after a valid `smoke` (the opponent learns of it with the guess) |
| `{"type": "probed", "by": "alice", "letter": "e"}` | both | after a valid `probe`; then `turn` |
| `{"type": "probe_result", "letter": "e", "present": true}` | the prober only | right after `probed` |
| `{"type": "swapped", "by": "alice"}` | both | after a valid `swap` (the swapper first gets `secret_set` with the new word); then `turn` |
| `{"type": "invalid", "reason": "not in word list"}` | the sender only | a rejected `secret`, `guess` or power-up. Rejected guesses use `rules.check_guess` reasons; also `"not your turn"`, `"not an answer"`, `"game over"`, `"power-up used"`, `"not a letter"`, and the swap reasons from `Duel.swap`. |
| `{"type": "game_over", "game": 1, "secrets": {...}, "outcome": {"winner": "alice", "reason": "solved"}, "score": {...}}` | both | when the game ends |
| `{"type": "results", "match": {"alice": 23, "bob": 5}}` | both | after the last game; then the server closes both connections |
| `{"type": "left", "name": "bob"}` | the other | a mid-game disconnect (a forfeit) |
| `{"type": "error", "reason": "duel full"}` | the joiner | a third join, also `"expected join"` and `"name taken"`; then the server closes it |

- A player who sends no `secret` before `seconds_left` runs out gets
  `rules.pick_secret(seed)`, and the server sends them `secret_set` with that word.
- **Leak rule:** a player's own secret appears only in `secret_set`. The opponent's secret
  appears only in `game_over` (after a swap, the current one). Nothing else ever carries a
  secret. One deliberate exception: `probe_result` tells the prober one fact about the
  opponent's secret that the public patterns don't, and goes to the prober only.

**Command:** `python -m game.duel_server --seed S --opponent friend|bot [--bot-style plain|careful] [--games 4] [--max-guesses 7] [--clock 120] [--bot-move-seconds 15] [--host 0.0.0.0] [--port 8765]`.
The same port serves the page at `/duel`. `DuelServer(seed, opponent="friend",
bot_style="careful", games=4, max_guesses=7, clock_seconds=120, bot_move_seconds=15,
clock=time.monotonic, start_bot=None)`; pass everything after `seed` by keyword.
`DuelServer.handler(ws)` is the websocket handler, as in `RaceServer`.

To open a server in a test or script without wiring `websockets.serve` yourself:

```python
async with server.serving(host="localhost", port=0) as url:   # yields "ws://host:port"
    ...                         # serves handler and the /duel page
    await server.done.wait()    # asyncio.Event, set after `results`
# on exit: the port closes, and the bot task and timers are cancelled
```

`serving()` doesn't start the bot itself: in bot mode the bot still starts when the
human's `join` arrives, as above.

## 7. The example game: `tests/fixtures/duel_example.jsonl`

The design's worked example, as the exact message sequence. It is generated with
`game.rules.feedback` and the rules above.
- alice hides CRANE and moves first, bob hides WHELP, one game.
- Moves at server times: alice `xxxxx` (rejected) at 6 s, MOIST at 10, bob SLATE at 25,
  alice DOUGH at 40, bob PINCH at 60, alice WHELP at 72. alice wins 23 to 5.

One line per message: `{"dir": "in"|"out", "who": name, "t": seconds or null, "msg": {...}}`.
- `in` is client to server. `out` is server to that client.
- `t` is the server clock relative to `start` (`null` before `start`).

**Both halves test against it:**
- **A:** `tests/test_duel_server.py` replays the `in` lines through the real server with a
  fake clock, and asserts that the `out` lines match exactly, in order per player.
- **B:** `tests/test_duel_bot.py` feeds bob's `out` lines to the bot client through a fake
  websocket, and asserts the `DuelHistory` it builds.

The fixture is part of this contract: change it only together with this section.
