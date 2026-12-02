"""Reference Double Edge rules and the seeded-duel check (design §I.5).

B's own implementation of R5, R6, R8 and R9: who won and why, public candidates, and the
score. It uses B's pattern table, never `game/duel.py` and never `game/rules.py`. The
`Duel` under test is passed in as a parameter (like A's `feedback` in the other checks), so
the test suite can pass a broken one.

`python -m checks duel` generates seeded random duels: random legal words, rejected words,
out-of-turn guesses, both move orders, the same secret on both sides, guesses of your own
word, attack wins, games that run to 7 + 7 so the defend path (win and draw) runs, people
and bots running out of time (including a guess at exactly 0 s left), late guesses, and
players leaving. It plays each through the `Duel` under test and through the reference, and
compares every guess result, `outcome`, `public_candidates` and `score`.

Clock rules (INTERFACES.md §4): a guess is too late when the time it uses (a person: time
since their turn began; a bot: bot_move_seconds) is at least the time left. A too-late guess
raises DuelError and the mover loses ("flag"). Leaving is a "forfeit" and scores like a flag.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from bot.patterns import PatternTable
from bot.wordlists import WordLists

SOLVED = 242
REASONS = ("solved", "defended", "flag", "forfeit", "draw")
#: rule edges each check run must reach at least once
EDGES = ("flag at exactly 0", "bot ran out", "late guess refused", "full length")


@dataclass(frozen=True)
class Attempt:
    player: str
    word: str  # "" for a drop
    t: float
    kind: str = "guess"  # "guess" | "drop"


@dataclass(frozen=True)
class DuelSpec:
    secrets: dict[str, str]  # player -> secret, in seat order
    first: str
    max_guesses: int
    clock_seconds: float
    bots: tuple[str, ...]
    bot_move_seconds: float

    def kwargs(self) -> dict:
        return dict(max_guesses=self.max_guesses, clock_seconds=self.clock_seconds,
                    bots=self.bots, bot_move_seconds=self.bot_move_seconds)


@dataclass(frozen=True)
class Step:
    """What the reference expects for one attempt."""
    kind: str  # "guess" (legal) | "rejected" | "not_your_turn" | "late" | "dropped"
    patterns: dict[str, int] | None = None
    guesses_used: int | None = None
    solved: bool = False


class RefDuel:
    """The reference game. Times are seconds since start, as in the Duel interface."""

    def __init__(self, spec: DuelSpec, words: WordLists, matrix: np.ndarray) -> None:
        self.spec = spec
        self.words = words
        self.matrix = matrix
        self.players = list(spec.secrets)
        self.col = {p: words.answers.index(s) for p, s in spec.secrets.items()}
        self.legal = set(words.guesses)
        self.to_move = spec.first
        self.used = dict.fromkeys(self.players, 0)
        self.left = dict.fromkeys(self.players, float(spec.clock_seconds))
        self.turn_start = 0.0
        self.shown: dict[str, np.ndarray] = {
            p: np.ones(len(words.answers), dtype=bool) for p in self.players}
        self.winner: str | None = None
        self.reason: str | None = None
        self.edges: Counter = Counter()

    def other(self, p: str) -> str:
        return self.players[1] if p == self.players[0] else self.players[0]

    @property
    def over(self) -> bool:
        return self.reason is not None

    def flag_time(self) -> float | None:
        """When the mover's clock runs out, or None for a bot (never charged by time)."""
        if self.to_move in self.spec.bots:
            return None
        return self.turn_start + self.left[self.to_move]

    def advance(self, t: float) -> None:
        """Apply a flag that happened at or before t."""
        ft = self.flag_time()
        if not self.over and ft is not None and t >= ft:
            if t == ft:
                self.edges["flag at exactly 0"] += 1
            self._flag(self.to_move)

    def _flag(self, p: str) -> None:
        self.left[p] = 0.0
        self.winner, self.reason = self.other(p), "flag"

    def attempt(self, a: Attempt) -> Step:
        self.advance(a.t)
        if a.kind == "drop":
            if self.over:
                raise RuntimeError("drop after the game ended (generator bug)")
            p = a.player
            if p == self.to_move and p not in self.spec.bots:
                self.left[p] -= a.t - self.turn_start
            self.winner, self.reason = self.other(p), "forfeit"
            return Step("dropped")
        if self.over:
            self.edges["late guess refused"] += 1
            return Step("late")
        if a.player != self.to_move:
            return Step("not_your_turn")
        if a.word not in self.legal:
            return Step("rejected", guesses_used=self.used[a.player])
        p, o = a.player, self.other(a.player)
        if p in self.spec.bots and self.spec.bot_move_seconds >= self.left[p]:
            self.edges["bot ran out"] += 1
            self._flag(p)
            return Step("late")
        row = self.words.row_of(a.word)
        pats = {q: int(self.matrix[row, self.col[q]]) for q in self.players}
        for q in self.players:
            self.shown[q] &= self.matrix[row] == pats[q]
        charge = self.spec.bot_move_seconds if p in self.spec.bots else a.t - self.turn_start
        self.left[p] -= charge
        self.used[p] += 1
        solved = pats[o] == SOLVED
        if solved:
            self.winner, self.reason = p, "solved"
        elif all(n >= self.spec.max_guesses for n in self.used.values()):
            mine, theirs = self.public_candidates(p), self.public_candidates(o)
            if mine == theirs:
                self.winner, self.reason = None, "draw"
            else:
                self.winner = p if mine > theirs else o
                self.reason = "defended"
        else:
            self.to_move, self.turn_start = o, a.t
        return Step("guess", pats, self.used[p], solved)

    def public_candidates(self, owner: str) -> int:
        return int(self.shown[owner].sum())

    def score(self) -> dict[str, dict[str, int]]:
        out = {}
        for p in self.players:
            win = 10 if self.winner == p else 0
            speed = 2 * (self.spec.max_guesses - self.used[p]) if self.winner == p else 0
            clock = int(math.floor(max(self.left[p], 0.0) / 15))
            cover = int(math.floor(math.log2(self.public_candidates(p))))
            out[p] = {"win": win, "speed": speed, "clock": clock, "cover": cover,
                      "total": win + speed + clock + cover}
        return out


# ------------------------------------------------------------------ the generator


@dataclass(frozen=True)
class GeneratedDuel:
    spec: DuelSpec
    attempts: tuple[Attempt, ...]
    end_t: float  # when to query outcome/score: the last guess, or just after a flag


BAD_WORDS = ("xxxxx", "qzqzq", "aeiou", "crn", "cranes")


def generate(seed: int, words: WordLists, matrix: np.ndarray) -> GeneratedDuel:
    """One seeded random duel, played to the end against the reference."""
    rng = random.Random(seed)
    names = ["alice", "bob"]
    same = rng.random() < 0.1
    s1 = rng.choice(words.answers)
    secrets = {"alice": s1, "bob": s1 if same else rng.choice(words.answers)}
    max_guesses = rng.choice((7, 7, 7, 4))
    clock = rng.choice((120.0, 120.0, 60.0))
    bots = tuple(n for n in names if rng.random() < 0.3)
    bms = rng.choice((5.0, 10.0, 15.0, 15.0, 20.0, 30.0))  # 20 and 30 can run out
    spec = DuelSpec(secrets, rng.choice(names), max_guesses, clock, bots, bms)
    # 40% never attack, so they run to max + max and the defend rule decides them.
    attack_turn = rng.randrange(1, 2 * max_guesses + 1) if rng.random() < 0.6 else -1
    flag_turn = rng.randrange(1, 2 * max_guesses + 4) if rng.random() < 0.2 else -1
    drop_turn = rng.randrange(1, 2 * max_guesses + 1) if rng.random() < 0.1 else -1

    ref = RefDuel(spec, words, matrix)
    attempts: list[Attempt] = []
    t = 0.0
    turn = 0
    while not ref.over:
        turn += 1
        mover, other = ref.to_move, ref.other(ref.to_move)
        if rng.random() < 0.05:  # someone guesses out of turn
            a = Attempt(other, rng.choice(words.guesses), t)
            attempts.append(a)
            ref.attempt(a)
        if rng.random() < 0.08:  # a rejected word, which doesn't stop the clock
            ft = ref.flag_time()
            wait = rng.choice((0.25, 1.0, 2.5))
            if ft is None or t + wait < (t + ft) / 2:  # leave room for the real guess
                t += wait
                a = Attempt(mover, rng.choice(BAD_WORDS), t)
                attempts.append(a)
                ref.attempt(a)
        if turn == drop_turn:  # either player leaves, before the mover's time runs out
            ft = ref.flag_time()
            t += rng.choice((0.25, 2.0)) if ft is None else (ft - t) / 4
            a = Attempt(rng.choice(names), "", t, "drop")
            attempts.append(a)
            ref.attempt(a)
            return GeneratedDuel(spec, tuple(attempts), t)
        if turn == flag_turn and mover not in bots:
            t = ref.flag_time() + rng.choice((0.0, 0.0, 0.25, 3.0, 40.0))  # 0.0: exactly out
            if rng.random() < 0.5:  # a guess that arrives too late
                a = Attempt(mover, rng.choice(words.guesses), t)
                attempts.append(a)
                ref.attempt(a)
            else:
                ref.advance(t)
            return GeneratedDuel(spec, tuple(attempts), t)
        think = rng.choice((0.25, 1.5, 4.0, 7.75, 12.0))
        ft = ref.flag_time()
        if ft is not None:
            think = min(think, (ft - t) / 2)  # flags only where flag_turn says
        t += think
        if turn == attack_turn:
            word = spec.secrets[other]
        elif rng.random() < 0.05:
            word = spec.secrets[mover]  # all green on your own word: not a win
        else:
            word = rng.choice(words.guesses)
            while word == spec.secrets[other]:
                word = rng.choice(words.guesses)
        a = Attempt(mover, word, t)
        attempts.append(a)
        ref.attempt(a)
    return GeneratedDuel(spec, tuple(attempts), t)


# ------------------------------------------------------------------ the comparison


@dataclass
class DuelCheckReport:
    games: int = 0
    reasons: Counter = field(default_factory=Counter)
    edges: Counter = field(default_factory=Counter)
    mismatches: list[str] = field(default_factory=list)

    @property
    def covered(self) -> bool:
        return (all(self.reasons[r] > 0 for r in REASONS)
                and all(self.edges[e] > 0 for e in EDGES))

    @property
    def ok(self) -> bool:
        return not self.mismatches and self.covered


def _play_one(g: GeneratedDuel, duel_cls: Callable, duel_error: type[BaseException],
              words: WordLists, matrix: np.ndarray) -> tuple[RefDuel, list[str]]:
    ref = RefDuel(g.spec, words, matrix)
    duel = duel_cls(dict(g.spec.secrets), g.spec.first, **g.spec.kwargs())
    bad: list[str] = []
    for i, a in enumerate(g.attempts):
        exp = ref.attempt(a)
        where = f"attempt {i + 1} ({a.kind} {a.player} {a.word!r} at {a.t})"
        if exp.kind == "dropped":
            duel.drop(a.player, a.t)
            continue
        if exp.kind in ("not_your_turn", "late"):
            try:
                r = duel.guess(a.player, a.word, a.t)
                bad.append(f"{where}: expected DuelError ({exp.kind}), got {r}")
            except duel_error:
                pass
            continue
        r = duel.guess(a.player, a.word, a.t)
        if exp.kind == "rejected":
            if r.legal or r.guesses_used != exp.guesses_used:
                bad.append(f"{where}: expected rejected with {exp.guesses_used} used, got {r}")
            continue
        got = (r.legal, dict(r.patterns or {}), r.guesses_used, r.solved)
        want = (True, exp.patterns, exp.guesses_used, exp.solved)
        if got != want:
            bad.append(f"{where}: expected {want}, got {got}")
        if not ref.over and duel.to_move != ref.to_move:
            bad.append(f"{where}: to_move {duel.to_move}, expected {ref.to_move}")
    ref.advance(g.end_t)
    t = g.end_t
    if not duel.done(t):
        bad.append(f"done({t}) is False, expected True")
    out = duel.outcome(t)
    got_outcome = None if out is None else (out.winner, out.reason)
    if got_outcome != (ref.winner, ref.reason):
        bad.append(f"outcome: expected {(ref.winner, ref.reason)}, got {got_outcome}")
    for p in ref.players:
        if duel.public_candidates(p) != ref.public_candidates(p):
            bad.append(f"public_candidates({p}): expected {ref.public_candidates(p)}, "
                       f"got {duel.public_candidates(p)}")
    if duel.score(t) != ref.score():
        bad.append(f"score: expected {ref.score()}, got {duel.score(t)}")
    return ref, bad


def check(duel_cls: Callable, duel_error: type[BaseException], *, games: int = 400,
          seed: int = 0, words: WordLists | None = None,
          table: PatternTable | None = None, max_examples: int = 10) -> DuelCheckReport:
    """Compare `duel_cls` with the reference on `games` seeded duels (seeds seed..seed+games-1)."""
    words = words if words is not None else WordLists.load()
    matrix = (table if table is not None else PatternTable.load(words)).matrix
    report = DuelCheckReport()
    for s in range(seed, seed + games):
        g = generate(s, words, matrix)
        try:
            ref, bad = _play_one(g, duel_cls, duel_error, words, matrix)
        except Exception as e:  # noqa: BLE001  a crash in the Duel under test is a mismatch
            ref, bad = None, [f"raised {type(e).__name__}: {e}"]
        report.games += 1
        if ref is not None:
            report.reasons[ref.reason] += 1
            report.edges.update(ref.edges)
            report.edges["full length"] += all(n == g.spec.max_guesses
                                               for n in ref.used.values())
        if bad and len(report.mismatches) < max_examples:
            sp = g.spec
            report.mismatches.append(
                f"seed {s} secrets={sp.secrets} first={sp.first} bots={list(sp.bots)}: "
                + "; ".join(bad[:3]))
        elif bad:
            report.mismatches.append(f"seed {s}: {len(bad)} mismatches")
    return report
