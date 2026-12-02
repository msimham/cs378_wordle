"""Hand-written cases for the Double Edge rules (game/duel.py), design §I.5. Agents may not
edit this file (checked by `python -m checks sums`).

AUTHORSHIP: §I.5 asks for these to be written by a person. These were written by the agent
(Claude), at Mahitha's request, on 2026-12-01. The expected values were worked out from the
rules (R5, R6, R8, R9) and the worked example in §I.1, not read from game/duel.py. Still,
the same agent also wrote the power-up code in game/duel.py and checks/ref_duel.py, so treat
this file as weaker evidence than a person's. A person should review it (see DECISIONS.md D8).
"""

from __future__ import annotations

import pytest

from game.duel import Duel

# §I.1: you (alice) hide CRANE and move first, Rival (bob) hides WHELP.
# (guesser, word, t, public candidates of CRANE after it, of WHELP after it)
EXAMPLE = [
    ("alice", "moist", 10, 448, 448),
    ("bob", "slate", 25, 24, 28),
    ("alice", "dough", 40, 11, 2),
    ("bob", "pinch", 60, 1, 1),
]


def test_worked_example_ends_in_an_attack_win_at_turn_5():
    d = Duel({"alice": "crane", "bob": "whelp"}, "alice")
    for who, word, t, crane_left, whelp_left in EXAMPLE:
        r = d.guess(who, word, t)
        assert r.legal and not r.solved
        assert (d.public_candidates("alice"), d.public_candidates("bob")) == (crane_left, whelp_left)
    r = d.guess("alice", "whelp", 72)
    assert r.solved
    o = d.outcome(72)
    assert (o.winner, o.reason) == ("alice", "solved")
    s = d.score(72)
    # alice: win 10, speed 2 x 4 unused = 8, clock 120-10-15-12 = 83 s -> 5, cover log2(1) = 0
    assert s["alice"] == {"win": 10, "speed": 8, "clock": 5, "cover": 0, "total": 23}
    # bob: clock 120-15-20 = 85 s -> 5, cover 0
    assert s["bob"] == {"win": 0, "speed": 0, "clock": 5, "cover": 0, "total": 5}


def _play_out(d: Duel, alice_words: list[str], bob_words: list[str]) -> float:
    """Alternate alice, bob, ... 1 s apart (nobody comes near the clock)."""
    t = 0.0
    for a, b in zip(alice_words, bob_words):
        for who, word in (("alice", a), ("bob", b)):
            t += 1
            r = d.guess(who, word, t)
            assert r.legal and not r.solved
    return t


def test_seven_plus_seven_is_decided_by_defend():
    # PROUD and DOWRY have none of S, L, A, T, E, so SLATE is all gray on both.
    # PROVE is green P, R, O on PROUD: only PRO?? words without S, L, A, T, E, V are left
    # (a handful). On DOWRY it shows yellow R and O only, which leaves far more.
    d = Duel({"alice": "proud", "bob": "dowry"}, "alice")
    t = _play_out(d, ["prove"] + ["slate"] * 6, ["slate"] * 7)
    assert d.done(t)
    assert d.public_candidates("alice") < d.public_candidates("bob")
    assert d.public_candidates("alice") <= 6
    o = d.outcome(t)
    assert (o.winner, o.reason) == ("bob", "defended")


def test_defend_draw_when_both_words_show_the_same_colors():
    # 14 x SLATE, all gray on both words: the same public facts, so the same count.
    d = Duel({"alice": "proud", "bob": "dowry"}, "alice")
    t = _play_out(d, ["slate"] * 7, ["slate"] * 7)
    assert d.public_candidates("alice") == d.public_candidates("bob")
    o = d.outcome(t)
    assert (o.winner, o.reason) == (None, "draw")
    s = d.score(t)
    assert s["alice"]["win"] == s["bob"]["win"] == 0
    assert s["alice"]["speed"] == s["bob"]["speed"] == 0


def test_flag_the_first_mover_never_moves():
    d = Duel({"alice": "crane", "bob": "whelp"}, "alice")
    assert not d.done(119.5)
    o = d.outcome(121)
    assert (o.winner, o.reason) == ("bob", "flag")
    s = d.score(121)
    # bob: win 10, speed 2 x 7 = 14, clock 120 s -> 8, cover floor(log2(2315)) = 11
    assert s["bob"] == {"win": 10, "speed": 14, "clock": 8, "cover": 11, "total": 43}
    # alice: no time left, cover 11
    assert s["alice"] == {"win": 0, "speed": 0, "clock": 0, "cover": 11, "total": 11}


@pytest.mark.parametrize("first", ["alice", "bob"])
def test_same_secret_on_both_sides_whoever_guesses_it_wins(first):
    d = Duel({"alice": "crane", "bob": "crane"}, first)
    r = d.guess(first, "crane", 5)
    assert r.solved
    o = d.outcome(5)
    assert (o.winner, o.reason) == (first, "solved")
