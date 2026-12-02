"""Double Edge core: two players hunt each other's secret. Pure rules, no networking."""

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


@dataclass(frozen=True)
class Turn:
    player_id: str
    word: str
    patterns: dict[str, int]          # secret owner -> pattern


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
        self.to_move = first

    @property
    def turns(self) -> list[Turn]:
        return list(self._turns)

    def _other(self, pid: str) -> str:
        return self._ids[1] if pid == self._ids[0] else self._ids[0]

    def _used(self, pid: str) -> int:
        return sum(1 for turn in self._turns if turn.player_id == pid)

    def _running(self, t: float) -> float:
        """Seconds the mover's clock has left at time t (bots' clocks do not run)."""
        if self.to_move in self._bots:
            return self._left[self.to_move]
        return self._left[self.to_move] - (t - self._last_t)

    def _flagged(self, t: float) -> bool:
        return (self._outcome is None and self.to_move not in self._bots
                and self._running(t) <= 0)

    def guess(self, player_id: str, word: str, t: float) -> DuelGuessResult:
        if player_id not in self._secrets:
            raise DuelError("unknown player")
        if self._flagged(t):
            self._flag()
        if self._outcome is not None:
            raise DuelError("game over")
        if player_id != self.to_move:
            raise DuelError("not your turn")
        word = rules.normalize(word)
        reason = rules.check_guess(word, [], False)
        if reason is not None:
            return DuelGuessResult(False, None, self._used(player_id), False, reason)
        if player_id in self._bots and self._bot_seconds >= self._left[player_id]:
            self._flag()
            raise DuelError("game over")
        patterns = {p: rules.feedback(word, s) for p, s in self._secrets.items()}
        self._left[player_id] = self._running(t)
        if player_id in self._bots:
            self._left[player_id] -= self._bot_seconds
        self._turns.append(Turn(player_id, word, patterns))
        other = self._other(player_id)
        solved = patterns[other] == rules.WIN
        if solved:
            self._outcome = Outcome(player_id, "solved")
        elif self._used(player_id) == self._max and self._used(other) == self._max:
            self._outcome = self._defend()
        self.to_move = other
        self._last_t = t
        return DuelGuessResult(True, patterns, self._used(player_id), solved)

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
        shown = [(turn.word, turn.patterns[owner]) for turn in self._turns
                 if turn.patterns.get(owner) is not None]
        return sum(1 for w in rules.ANSWERS
                   if all(rules.feedback(g, w) == p for g, p in shown))

    def done(self, t: float) -> bool:
        return self._outcome is not None or self._flagged(t)

    def outcome(self, t: float) -> Outcome | None:
        if self._outcome is not None:
            return self._outcome
        if self._flagged(t):
            return Outcome(self._other(self.to_move), "flag")
        return None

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

    # Phase 2 power-ups.
    def smoke(self, player_id: str, t: float) -> None:
        raise NotImplementedError("phase 2")

    def probe(self, player_id: str, letter: str, t: float) -> bool:
        raise NotImplementedError("phase 2")

    def swap(self, player_id: str, word: str, t: float) -> str | None:
        raise NotImplementedError("phase 2")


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
        """Sum of each player's game totals; t applies to the current (last) game, earlier
        games are scored at their own end."""
        sums = {p: 0 for p in self.players}
        for i, duel in enumerate(self.duels):
            # finished games ignore t; an unfinished earlier game is scored as it stands
            for p, s in duel.score(t).items():
                sums[p] += s["total"]
        return sums
