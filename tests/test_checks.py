"""The checks on A's code: they must pass on correct code and catch broken code."""

from __future__ import annotations

import math
import random

import pytest

from bot.patterns import feedback_b
from checks import allpairs, ref_duel, ref_ranker, selby_replay, sums
from checks.mutants import MUTANTS
from checks.ref_ranker import PlayerResult as P
from tests.conftest import tiny


@pytest.fixture(scope="module")
def selby_paths():
    return selby_replay.parse(selby_replay.TREE.read_text().splitlines())


def test_selby_replay_passes_on_correct_feedback(selby_paths, words):
    r = selby_replay.replay(selby_paths, feedback_b, words.answers)
    assert r.ok and r.total_guesses == 7920 and r.answers == 2315


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_every_mutant_is_caught_by_both_checks(selby_paths, words, table, name):
    fb = MUTANTS[name]
    assert not selby_replay.replay(selby_paths, fb, words.answers).ok
    rng = random.Random(3)
    m = table.matrix
    pairs = [(rng.randrange(12972), rng.randrange(2315)) for _ in range(200_000)]
    assert any(fb(words.guesses[r], words.answers[c]) != m[r, c] for r, c in pairs)


def test_selby_replay_reports_missing_answers(selby_paths, words):
    r = selby_replay.replay(selby_paths[:-1], feedback_b, words.answers)
    assert not r.ok and any("missing" in p for p in r.problems)


@pytest.mark.parametrize("bad", ["salet BBBBB2", "salet BBBQB1 x GGGGG2", "salet BBBBB1 x YYYYY2"])
def test_selby_parser_rejects_malformed(bad):
    with pytest.raises(ValueError):
        selby_replay.parse([bad])


def test_allpairs_on_tiny_lists_and_worker_counts():
    words, _ = tiny(["speed", "eerie", "geese", "crane"], ["aaaaa", "lemma"])
    assert allpairs.check(feedback_b, words, workers=1).ok
    bad = MUTANTS["M3 yellows right to left"]
    one = allpairs.check(bad, words, workers=1)
    assert not one.ok and one.examples


def test_sums_are_current():
    assert sums.verify() == []


# ------------------------------------------------------------------ reference ranker


def test_draw_rule_examples():
    race = [P("alice", False, True, 4, 50.0), P("bot", True, True, 4, 0.2),
            P("bob", False, True, 5, 30.0), P("carol", False, False, 6, None)]
    assert ref_ranker.rank(race, "draw") == [["alice", "bot"], ["bob"], ["carol"]]
    assert ref_ranker.winners(race, "draw") == ["alice", "bot"]


def test_time_tiebreak_gives_bot_the_tie():
    race = [P("alice", False, True, 4, 50.0), P("bot", True, True, 4, 0.2)]
    assert ref_ranker.rank(race, "guesses_then_time") == [["bot"], ["alice"]]
    assert ref_ranker.rank(race, "draw") == [["alice", "bot"]]


def test_clock_rule_and_no_winner():
    race = [P("alice", False, True, 2, 90.0), P("bob", False, True, 5, 20.0)]
    assert ref_ranker.rank(race, "clock") == [["bob"], ["alice"]]
    assert ref_ranker.winners([P("a", False, False, 6, None)], "draw") == []


def test_disconnected_after_solving_keeps_solve():
    race = [P("alice", False, True, 3, 40.0, disconnected=True), P("bot", True, True, 4, 0.3)]
    assert ref_ranker.winners(race, "draw") == ["alice"]


# ------------------------------------------------------------------ Double Edge reference


class DuelError(Exception):
    pass


class _Result:
    def __init__(self, legal, patterns, guesses_used, solved, reason=None):
        self.legal, self.patterns, self.guesses_used = legal, patterns, guesses_used
        self.solved, self.reason = solved, reason


class _Outcome:
    def __init__(self, winner, reason):
        self.winner, self.reason = winner, reason


class StandInDuel:
    """A test double for A's `game.duel.Duel` (INTERFACES.md §4), written from the interface
    with `game.rules`, until A's class is merged. It is not the reference: that one is in
    checks/ref_duel.py and uses B's table."""

    defend_more_wins = True  # the mutants flip these
    zero_is_out = True
    bots_run_out = True

    def __init__(self, secrets, first, *, max_guesses=7, clock_seconds=120, bots=(),
                 bot_move_seconds=20):
        from game import rules
        self._rules = rules
        self.secrets = dict(secrets)
        self.order = list(secrets)
        self.to_move = first
        self.max = max_guesses
        self.bots = set(bots)
        self.bms = bot_move_seconds
        self.left = dict.fromkeys(self.order, float(clock_seconds))
        self.used = dict.fromkeys(self.order, 0)
        self.since = 0.0
        self.turns = []
        self.result = None  # (winner, reason)

    def _other(self, p):
        return self.order[1 - self.order.index(p)]

    def _tick(self, t):
        p = self.to_move
        used = t - self.since
        out = used >= self.left[p] if self.zero_is_out else used > self.left[p]
        if self.result is None and p not in self.bots and out:
            self.left[p] = 0.0
            self.result = (self._other(p), "flag")

    def guess(self, player_id, word, t):
        self._tick(t)
        if self.result is not None:
            raise DuelError("game over")
        if player_id != self.to_move:
            raise DuelError("not your turn")
        why = self._rules.check_guess(word, [], hard=False)
        if why is not None:
            return _Result(False, None, self.used[player_id], False, why)
        if self.bots_run_out and player_id in self.bots and self.bms >= self.left[player_id]:
            self.left[player_id] = 0.0
            self.result = (self._other(player_id), "flag")
            raise DuelError("game over")
        pats = {q: self._rules.feedback(word, s) for q, s in self.secrets.items()}
        self.turns.append((word, pats))
        self.left[player_id] -= self.bms if player_id in self.bots else t - self.since
        self.used[player_id] += 1
        other = self._other(player_id)
        solved = pats[other] == self._rules.WIN
        if solved:
            self.result = (player_id, "solved")
        elif all(n == self.max for n in self.used.values()):
            a, b = (self.public_candidates(q) for q in self.order)
            if a == b:
                self.result = (None, "draw")
            else:
                more = self.order[0] if a > b else self.order[1]
                self.result = (more if self.defend_more_wins else self._other(more), "defended")
        else:
            self.to_move, self.since = other, t
        return _Result(True, pats, self.used[player_id], solved)

    def drop(self, player_id, t):
        self._tick(t)
        if self.result is not None:
            return
        if player_id == self.to_move and player_id not in self.bots:
            self.left[player_id] -= t - self.since
        self.result = (self._other(player_id), "forfeit")

    def public_candidates(self, owner):
        shown = [(w, p[owner]) for w, p in self.turns]
        fb = self._rules.feedback
        return sum(all(fb(w, a) == p for w, p in shown) for a in self._rules.ANSWERS)

    def done(self, t):
        self._tick(t)
        return self.result is not None

    def outcome(self, t):
        return _Outcome(*self.result) if self.done(t) else None

    def score(self, t):
        self._tick(t)
        winner = self.result[0] if self.result else None
        out = {}
        for p in self.order:
            win = 10 if p == winner else 0
            speed = 2 * (self.max - self.used[p]) if p == winner else 0
            clock = int(max(self.left[p], 0.0) // 15)
            cover = int(math.floor(math.log2(self.public_candidates(p))))
            out[p] = dict(win=win, speed=speed, clock=clock, cover=cover,
                          total=win + speed + clock + cover)
        return out


class DefendBackwardsDuel(StandInDuel):
    """Mutant: the defend rule compares the wrong way (fewer public candidates wins)."""

    defend_more_wins = False


class ZeroIsNotOutDuel(StandInDuel):
    """Mutant: a clock at exactly 0 hasn't run out yet."""

    zero_is_out = False


class BotsNeverRunOutDuel(StandInDuel):
    """Mutant: a bot keeps playing after its clock is used up (the old 7 x 20 s problem)."""

    bots_run_out = False


def test_ref_duel_agrees_with_a_correct_duel_and_covers_every_outcome(words, table):
    r = ref_duel.check(StandInDuel, DuelError, games=150, words=words, table=table)
    assert r.mismatches == []
    assert r.covered, (r.reasons, r.edges)  # every outcome and every clock edge


def test_ref_duel_catches_defend_compared_the_wrong_way(words, table):
    r = ref_duel.check(DefendBackwardsDuel, DuelError, games=150, words=words, table=table)
    assert not r.ok and any("outcome" in m or "score" in m for m in r.mismatches)


@pytest.mark.parametrize("mutant", [ZeroIsNotOutDuel, BotsNeverRunOutDuel])
def test_ref_duel_catches_clock_mutants(words, table, mutant):
    r = ref_duel.check(mutant, DuelError, games=150, words=words, table=table)
    assert r.mismatches


def test_ref_duel_generator_is_deterministic(words, table):
    a = [ref_duel.generate(s, words, table.matrix) for s in range(30)]
    b = [ref_duel.generate(s, words, table.matrix) for s in range(30)]
    assert a == b


def test_checks_duel_against_the_real_duel_when_merged(words, table):
    duel = pytest.importorskip("game.duel", reason="game/duel.py (Tony) is not merged yet")
    r = ref_duel.check(duel.Duel, duel.DuelError, games=150, words=words, table=table)
    assert r.ok, r.mismatches
