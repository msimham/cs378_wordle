"""Double Edge core: two players hunt each other's secret. Pure rules, no networking.

Power-ups (design R7), each once per game per player:
- smoke(): not a turn. Arms the player's next guess: its pattern on their own word is
  hidden from the opponent and left out of `public_candidates`.
- probe(letter): uses the turn, not a guess. Returns whether the letter is in the
  opponent's secret (only the prober learns it).
- swap(word): uses the turn, not a guess. Replaces the player's secret with another answer
  that gives the same pattern for every guess the opponent saw on it (smoked ones excluded)
  and agrees with every probe answer the opponent got. So nothing they learned becomes false.

A player who has used all their guesses sits out: the other keeps moving until they have
used theirs too, and then the defend rule decides.
"""

from dataclasses import dataclass
from typing import Iterable

from game import rules


class DuelError(Exception):
    pass


@dataclass(frozen=True)
class DuelGuessResult:
    legal: bool
    patterns: dict[str, int] | None   # secret owner -> pattern; None when not legal
    guesses_used: int                 # this player's counted guesses
    solved: bool                      # all green on the opponent's secret
    reason: str | None = None
    smoked: bool = False              # the pattern on the guesser's own word is hidden


@dataclass(frozen=True)
class Turn:
    """One move. The core sees everything: `patterns` always has both patterns, and
    `smoked` says the opponent wasn't shown the one on the guesser's own word."""
    player_id: str
    word: str | None                  # the guess; None for a probe or swap
    patterns: dict[str, int]          # secret owner -> pattern; {} for a probe or swap
    kind: str = "guess"               # "guess" | "probe" | "swap"
    smoked: bool = False
    letter: str | None = None         # probe: the letter asked
    present: bool | None = None       # probe: the answer

    def shown(self, owner: str) -> int | None:
        """The pattern on `owner`'s word as the opponent of `owner` saw it (None: not shown)."""
        if self.kind != "guess" or (self.smoked and self.player_id == owner):
            return None
        return self.patterns[owner]


POWER_UPS = ("smoke", "probe", "swap")


@dataclass(frozen=True)
class Outcome:
    winner: str | None                # None = draw
    reason: str                       # "solved" | "defended" | "flag" | "forfeit" | "draw"


class Duel:
    def __init__(self, secrets: dict[str, str], first: str, *, max_guesses: int = 7,
                 clock_seconds: float = 120, bots: Iterable[str] = (),
                 bot_move_seconds: float = 15):
        if len(secrets) != 2:
            raise DuelError("need exactly two players")
        if first not in secrets:
            raise DuelError("unknown player")
        self._secrets = dict(secrets)
        self._ids = list(secrets)
        self._max = max_guesses
        self._bots = set(bots)
        self._bot_seconds = bot_move_seconds
        self._left = {p: float(clock_seconds) for p in self._ids}
        self._last_t = 0.0                  # when the mover's clock started running
        self._turns: list[Turn] = []
        self._outcome: Outcome | None = None
        self._powers: dict[str, set[str]] = {p: set() for p in self._ids}  # used power-ups
        self._armed: set[str] = set()       # players whose next guess is smoked
        self.to_move = first

    @property
    def turns(self) -> list[Turn]:
        return list(self._turns)

    def _other(self, pid: str) -> str:
        return self._ids[1] if pid == self._ids[0] else self._ids[0]

    def _used(self, pid: str) -> int:
        """Counted guesses (probes and swaps use a turn, not a guess)."""
        return sum(1 for turn in self._turns if turn.player_id == pid and turn.kind == "guess")

    def secret(self, pid: str) -> str:
        """pid's current secret (it changes on a swap). For the server and game_over only."""
        return self._secrets[pid]

    def powers_left(self, pid: str) -> list[str]:
        return [p for p in POWER_UPS if p not in self._powers[pid]]

    def smoke_armed(self, pid: str) -> bool:
        return pid in self._armed

    def _running(self, t: float) -> float:
        """Seconds the mover's clock has left at time t (bots' clocks do not run)."""
        if self.to_move in self._bots:
            return self._left[self.to_move]
        return self._left[self.to_move] - (t - self._last_t)

    def _flagged(self, t: float) -> bool:
        return (self._outcome is None and self.to_move not in self._bots
                and self._running(t) <= 0)

    def _check_mover(self, player_id: str, t: float) -> None:
        """Raise DuelError unless player_id may act now (applying a flag that already happened)."""
        if player_id not in self._secrets:
            raise DuelError("unknown player")
        if self._flagged(t):
            self._flag()
        if self._outcome is not None:
            raise DuelError("game over")
        if player_id != self.to_move:
            raise DuelError("not your turn")

    def _charge(self, player_id: str, t: float) -> None:
        """Charge the mover for a move that counts; a bot whose charge uses up its time flags."""
        if player_id in self._bots and self._bot_seconds >= self._left[player_id]:
            self._flag()
            raise DuelError("game over")
        self._left[player_id] = self._running(t)
        if player_id in self._bots:
            self._left[player_id] -= self._bot_seconds

    def _pass_turn(self, player_id: str, t: float) -> None:
        """The other player moves next, unless they have no guesses left (they sit out)."""
        other = self._other(player_id)
        self.to_move = other if self._used(other) < self._max else player_id
        self._last_t = t

    def _use_power(self, player_id: str, power: str) -> None:
        if power in self._powers[player_id]:
            raise DuelError("power-up used")
        self._powers[player_id].add(power)

    def guess(self, player_id: str, word: str, t: float) -> DuelGuessResult:
        self._check_mover(player_id, t)
        word = rules.normalize(word)
        reason = rules.check_guess(word, [], False)
        if reason is not None:
            return DuelGuessResult(False, None, self._used(player_id), False, reason)
        self._charge(player_id, t)
        patterns = {p: rules.feedback(word, s) for p, s in self._secrets.items()}
        smoked = player_id in self._armed
        self._armed.discard(player_id)
        self._turns.append(Turn(player_id, word, patterns, smoked=smoked))
        other = self._other(player_id)
        solved = patterns[other] == rules.WIN
        if solved:
            self._outcome = Outcome(player_id, "solved")
        elif self._used(player_id) == self._max and self._used(other) == self._max:
            self._outcome = self._defend()
        self._pass_turn(player_id, t)
        return DuelGuessResult(True, patterns, self._used(player_id), solved, smoked=smoked)

    def _flag(self) -> None:
        """The mover ran out of time: they lose, and their clock shows 0."""
        self._left[self.to_move] = 0.0
        self._outcome = Outcome(self._other(self.to_move), "flag")

    def _defend(self) -> Outcome:
        a, b = self._ids
        ca, cb = self.public_candidates(a), self.public_candidates(b)
        if ca == cb:
            return Outcome(None, "draw")
        return Outcome(a if ca > cb else b, "defended")

    def drop(self, player_id: str, t: float) -> None:
        if player_id not in self._secrets:
            raise DuelError("unknown player")
        if self._flagged(t):
            self._flag()
        if self._outcome is not None:
            return
        if player_id == self.to_move:
            self._left[player_id] = self._running(t)
        self._outcome = Outcome(self._other(player_id), "forfeit")

    def clocks(self, t: float) -> dict[str, float]:
        left = dict(self._left)
        if self._outcome is None:
            left[self.to_move] = max(0.0, self._running(t))
        return left

    def public_candidates(self, owner: str) -> int:
        """R8: answers that fit every pattern shown on owner's word (smoked ones and probe
        answers don't count)."""
        shown = [(turn.word, turn.shown(owner)) for turn in self._turns
                 if turn.shown(owner) is not None]
        return sum(1 for w in rules.ANSWERS
                   if all(rules.feedback(g, w) == p for g, p in shown))

    def done(self, t: float) -> bool:
        return self.outcome(t) is not None

    def outcome(self, t: float) -> Outcome | None:
        if self._flagged(t):
            self._flag()  # latch: a flag, once seen, stays (clocks freeze, scores fixed)
        return self._outcome

    def score(self, t: float) -> dict[str, dict[str, int]]:
        out = self.outcome(t)
        clocks = self.clocks(t)
        result = {}
        for p in self._ids:
            win = speed = 0
            if out is not None and out.winner == p:
                win = 10
                speed = 2 * (self._max - self._used(p))
            clock = int(clocks[p] // 15)
            cover = max(0, self.public_candidates(p).bit_length() - 1)  # floor(log2)
            result[p] = {"win": win, "speed": speed, "clock": clock, "cover": cover,
                         "total": win + speed + clock + cover}
        return result

    # ---- power-ups (R7) ----

    def smoke(self, player_id: str, t: float) -> None:
        """Arm Smoke for the player's next guess. Not a turn: no clock charge, still to move."""
        self._check_mover(player_id, t)
        self._use_power(player_id, "smoke")
        self._armed.add(player_id)

    def probe(self, player_id: str, letter: str, t: float) -> bool:
        """Is `letter` in the opponent's secret? Uses the turn, not a guess."""
        self._check_mover(player_id, t)
        letter = letter.strip().lower() if isinstance(letter, str) else ""
        if len(letter) != 1 or not "a" <= letter <= "z":
            raise DuelError("not a letter")
        if "probe" in self._powers[player_id]:
            raise DuelError("power-up used")
        self._charge(player_id, t)
        self._use_power(player_id, "probe")
        present = letter in self._secrets[self._other(player_id)]
        self._turns.append(Turn(player_id, None, {}, kind="probe", letter=letter,
                                present=present))
        self._pass_turn(player_id, t)
        return present

    def swap_problem(self, player_id: str, word: str) -> str | None:
        """Why `word` can't replace player_id's secret now, or None if it can."""
        word = rules.normalize(word)
        if word not in rules.ANSWERS:
            return "not an answer"
        old = self._secrets[player_id]
        if word == old:
            return "that is already your word"
        for turn in self._turns:
            seen = turn.shown(player_id)
            if seen is not None and rules.feedback(turn.word, word) != seen:
                return "doesn't fit the colors they've seen"
            if (turn.kind == "probe" and turn.player_id != player_id
                    and (turn.letter in word) != turn.present):
                return "doesn't fit their probe"
        return None

    def swap(self, player_id: str, word: str, t: float) -> str | None:
        """Replace player_id's secret. Uses the turn, not a guess. Returns None, or the reason
        the word was refused (a refusal doesn't use the turn or the power-up)."""
        self._check_mover(player_id, t)
        if "swap" in self._powers[player_id]:
            raise DuelError("power-up used")
        reason = self.swap_problem(player_id, word)
        if reason is not None:
            return reason
        self._charge(player_id, t)
        self._use_power(player_id, "swap")
        self._secrets[player_id] = rules.normalize(word)
        self._turns.append(Turn(player_id, None, {}, kind="swap"))
        self._pass_turn(player_id, t)
        return None

    def swap_options(self, player_id: str) -> list[str]:
        """Every answer player_id could swap to now (the page shows 'no other answer fits')."""
        return [w for w in rules.ANSWERS if self.swap_problem(player_id, w) is None]


class Match:
    def __init__(self, players: list[str], games: int = 4):
        if len(players) != 2:
            raise DuelError("need exactly two players")
        self.players = list(players)
        self.games = games
        self.duels: list[Duel] = []

    def new_game(self, secrets: dict[str, str], **duel_kwargs) -> Duel:
        """Start the next game; the first mover alternates (game 1: players[0])."""
        if len(self.duels) >= self.games:
            raise DuelError("match over")
        first = self.players[len(self.duels) % 2]
        duel = Duel(secrets, first, **duel_kwargs)
        self.duels.append(duel)
        return duel

    def totals(self, t: float) -> dict[str, int]:
        """Sum of each player's game totals; t applies to the current (last) game. An earlier
        game that ended by flag was latched when its flag was first seen, so it scores the
        same at any t (the server reads outcome(t) when a game ends, before calling this)."""
        sums = {p: 0 for p in self.players}
        for i, duel in enumerate(self.duels):
            # finished games ignore t
            for p, s in duel.score(t).items():
                sums[p] += s["total"]
        return sums
