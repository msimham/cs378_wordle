"""Double Edge pure core (`game/duel.py`), driven with a fake clock.

Written from the spec (INTERFACES.md section 4, docs/double_edge_design.md I.1 and I.3.1),
power-ups (phase 2) skipped. `t` is server seconds since the game started.
"""

import math

import pytest

from game import rules
from game.duel import Duel, DuelError, Match

# The design's worked example: alice hides CRANE and moves first, bob hides WHELP.
EXAMPLE_MOVES = [
    ("alice", "moist", 10),
    ("bob", "slate", 25),
    ("alice", "dough", 40),
    ("bob", "pinch", 60),
    ("alice", "whelp", 72),
]

# 14 legal words, none equal to CRANE, WHELP or ABODE, so nobody solves.
# Derived with game.rules.feedback in a scratch script: after all 14, the public candidate
# count is 1 for CRANE, 1 for WHELP and 2 for ABODE (ABODE and ADOBE give the same pattern
# on every one of these words).
FILLER = [
    "moist", "slate", "dough", "pinch", "bulky", "fjord", "gazed",
    "vying", "tempo", "lymph", "wrack", "civic", "shrub", "quilt",
]


def example_duel(**kw):
    return Duel({"alice": "crane", "bob": "whelp"}, "alice", **kw)


def play(duel, moves):
    return [duel.guess(p, w, t) for p, w, t in moves]


def play_filler(duel, first="alice"):
    """All 14 guesses, alternating, 3 s apart (each player uses 21 s, nobody flags)."""
    other = "bob" if first == "alice" else "alice"
    for i, w in enumerate(FILLER):
        duel.guess(first if i % 2 == 0 else other, w, 3 * (i + 1))


# ---- turn order ----------------------------------------------------------------------


def test_first_mover_and_alternation():
    d = example_duel()
    assert d.to_move == "alice"
    d.guess("alice", "moist", 10)
    assert d.to_move == "bob"
    d.guess("bob", "slate", 25)
    assert d.to_move == "alice"


def test_guess_out_of_turn_raises_and_changes_nothing():
    d = example_duel()
    with pytest.raises(DuelError):
        d.guess("bob", "moist", 5)
    assert d.to_move == "alice"
    assert d.turns == []


def test_unknown_player_raises():
    d = example_duel()
    with pytest.raises(DuelError):
        d.guess("carol", "moist", 5)


def test_bob_can_move_first():
    d = Duel({"alice": "crane", "bob": "whelp"}, "bob")
    assert d.to_move == "bob"
    d.guess("bob", "moist", 5)
    assert d.to_move == "alice"


def test_turns_records_legal_guesses_in_order():
    d = example_duel()
    play(d, EXAMPLE_MOVES[:3])
    assert [(x.player_id, x.word) for x in d.turns] == [
        ("alice", "moist"), ("bob", "slate"), ("alice", "dough"),
    ]


# ---- illegal words -------------------------------------------------------------------


def test_illegal_word_rejected_does_not_count_or_pass_the_turn():
    d = example_duel()
    r = d.guess("alice", "xxxxx", 6)
    assert r.legal is False
    assert r.patterns is None
    assert r.guesses_used == 0
    assert r.reason  # some reason is given
    assert d.to_move == "alice"
    assert d.turns == []
    # the same player can still play, and it counts as guess 1
    r2 = d.guess("alice", "moist", 10)
    assert r2.legal is True
    assert r2.guesses_used == 1
    assert d.to_move == "bob"


def test_rejected_word_does_not_stop_the_clock():
    d = example_duel()
    d.guess("alice", "xxxxx", 6)
    d.guess("alice", "moist", 10)
    # alice's clock ran from t = 0 to t = 10 even though a word was rejected at 6
    assert d.clocks(10)["alice"] == pytest.approx(110)


# ---- double scoring ------------------------------------------------------------------


def test_patterns_keyed_by_secret_owner_and_equal_feedback():
    d = example_duel()
    r = d.guess("alice", "moist", 10)
    assert set(r.patterns) == {"alice", "bob"}
    assert r.patterns["alice"] == rules.feedback("moist", "crane")
    assert r.patterns["bob"] == rules.feedback("moist", "whelp")
    r = d.guess("bob", "slate", 25)
    assert r.patterns["alice"] == rules.feedback("slate", "crane")
    assert r.patterns["bob"] == rules.feedback("slate", "whelp")
    # the stored turn carries the same patterns
    assert d.turns[1].patterns == r.patterns
    assert d.turns[1].player_id == "bob"


def test_example_patterns_match_the_design_table():
    d = example_duel()
    r = play(d, EXAMPLE_MOVES[:4])
    assert rules.pattern_str(r[0].patterns["bob"]) == "-----"
    assert rules.pattern_str(r[0].patterns["alice"]) == "-----"
    assert rules.pattern_str(r[1].patterns["bob"]) == "-Y--Y"
    assert rules.pattern_str(r[1].patterns["alice"]) == "--G-G"
    assert rules.pattern_str(r[2].patterns["bob"]) == "----Y"
    assert rules.pattern_str(r[3].patterns["bob"]) == "Y---Y"
    assert rules.pattern_str(r[3].patterns["alice"]) == "--YY-"


def test_guesses_used_counts_per_player():
    d = example_duel()
    assert d.guess("alice", "moist", 10).guesses_used == 1
    assert d.guess("bob", "slate", 25).guesses_used == 1
    assert d.guess("alice", "dough", 40).guesses_used == 2


# ---- attack win ----------------------------------------------------------------------


def test_attack_win_on_example():
    d = example_duel()
    results = play(d, EXAMPLE_MOVES)
    assert [r.solved for r in results] == [False, False, False, False, True]
    assert results[-1].patterns["bob"] == rules.WIN
    assert d.done(72)
    o = d.outcome(72)
    assert (o.winner, o.reason) == ("alice", "solved")


def test_outcome_none_while_in_progress():
    d = example_duel()
    play(d, EXAMPLE_MOVES[:2])
    assert d.done(30) is False
    assert d.outcome(30) is None


def test_all_green_on_own_word_is_not_a_win():
    d = example_duel()
    r = d.guess("alice", "crane", 10)  # alice's own secret
    assert r.patterns["alice"] == rules.WIN
    assert r.solved is False
    assert not d.done(10)
    assert d.outcome(10) is None
    assert d.to_move == "bob"


def test_same_secret_on_both_sides_guessing_it_wins():
    d = Duel({"alice": "crane", "bob": "crane"}, "alice")
    r = d.guess("alice", "crane", 10)
    assert r.solved is True
    o = d.outcome(10)
    assert (o.winner, o.reason) == ("alice", "solved")


def test_guess_after_game_over_raises():
    d = example_duel()
    play(d, EXAMPLE_MOVES)
    with pytest.raises(DuelError):
        d.guess("bob", "moist", 80)


# ---- the 7-guess limit, defend win and draw ------------------------------------------


@pytest.mark.parametrize(
    "alice_word, bob_word, winner",
    [
        ("abode", "crane", "alice"),  # 2 public candidates vs 1: alice's word is safer
        ("crane", "abode", "bob"),
    ],
)
def test_defend_win_more_public_candidates_wins(alice_word, bob_word, winner):
    d = Duel({"alice": alice_word, "bob": bob_word}, "alice")
    play_filler(d)
    assert d.public_candidates("alice") == (2 if alice_word == "abode" else 1)
    assert d.public_candidates("bob") == (2 if bob_word == "abode" else 1)
    assert d.done(42)
    o = d.outcome(42)
    assert (o.winner, o.reason) == (winner, "defended")


def test_defend_draw_when_counts_are_equal():
    d = example_duel()  # CRANE vs WHELP: 1 candidate each after the filler words
    play_filler(d)
    assert d.public_candidates("alice") == d.public_candidates("bob") == 1
    o = d.outcome(42)
    assert o.winner is None
    assert o.reason == "draw"


def test_same_secret_defend_is_a_draw():
    d = Duel({"alice": "abode", "bob": "abode"}, "alice")
    play_filler(d)
    assert d.outcome(42).winner is None


def test_game_not_over_after_13_guesses_then_over_after_14():
    d = Duel({"alice": "abode", "bob": "crane"}, "alice")
    for i, w in enumerate(FILLER[:13]):
        d.guess("alice" if i % 2 == 0 else "bob", w, 3 * (i + 1))
        assert not d.done(3 * (i + 1))
    r = d.guess("bob", FILLER[13], 42)
    assert r.guesses_used == 7
    assert d.done(42)


def test_guess_after_seven_each_raises():
    d = example_duel()
    play_filler(d)
    with pytest.raises(DuelError):
        d.guess("alice", "moist", 50)


def test_max_guesses_is_configurable():
    d = Duel({"alice": "crane", "bob": "whelp"}, "alice", max_guesses=1)
    d.guess("alice", "moist", 1)
    assert not d.done(1)
    d.guess("bob", "slate", 2)
    assert d.done(2)
    assert d.outcome(2).reason in ("defended", "draw")


# ---- chess clock ---------------------------------------------------------------------


def test_only_the_movers_clock_runs():
    d = example_duel()
    assert d.clocks(0) == {"alice": pytest.approx(120), "bob": pytest.approx(120)}
    c = d.clocks(7)
    assert c["alice"] == pytest.approx(113)
    assert c["bob"] == pytest.approx(120)
    d.guess("alice", "moist", 10)
    c = d.clocks(20)  # bob's clock runs from 10
    assert c["alice"] == pytest.approx(110)
    assert c["bob"] == pytest.approx(110)
    d.guess("bob", "slate", 25)
    c = d.clocks(30)  # alice's runs again from 25
    assert c["bob"] == pytest.approx(105)
    assert c["alice"] == pytest.approx(105)


def test_flag_loses_for_the_first_mover():
    d = example_duel()
    assert not d.done(119)
    assert d.done(121)
    o = d.outcome(121)
    assert (o.winner, o.reason) == ("bob", "flag")


def test_flag_loses_for_the_second_mover():
    d = example_duel()
    d.guess("alice", "moist", 10)
    assert not d.done(129)
    assert d.done(131)
    o = d.outcome(131)
    assert (o.winner, o.reason) == ("alice", "flag")


def test_a_clock_at_exactly_zero_has_run_out():
    """INTERFACES §6: exactly 0 left counts as run out, and a guess then is too late."""
    d = example_duel()
    assert d.done(120)
    with pytest.raises(DuelError):
        d.guess("alice", "moist", 120)
    assert (d.outcome(120).winner, d.outcome(120).reason) == ("bob", "flag")
    assert d.clocks(120)["alice"] == 0


def test_a_bot_whose_charge_is_at_least_its_time_left_runs_out_without_the_guess():
    d = Duel({"alice": "crane", "bob": "whelp"}, "bob", bots=["bob"], bot_move_seconds=20,
             clock_seconds=40)
    d.guess("bob", "slate", 1)
    d.guess("alice", "moist", 2)
    with pytest.raises(DuelError):  # 20 s charge, 20 s left: out
        d.guess("bob", "dough", 3)
    assert len(d.turns) == 2
    assert (d.outcome(3).winner, d.outcome(3).reason) == ("alice", "flag")
    assert d.clocks(3)["bob"] == 0


def test_drop_charges_only_the_leaver():
    """Design R6: the leaver's clock is counted at the moment they left."""
    stay = example_duel()
    stay.drop("bob", 30)  # alice is moving; bob leaves
    assert stay.clocks(30)["alice"] == pytest.approx(120)
    assert (stay.outcome(30).winner, stay.outcome(30).reason) == ("alice", "forfeit")
    leave = example_duel()
    leave.drop("alice", 30)  # the mover leaves
    assert leave.clocks(30)["alice"] == pytest.approx(90)


def test_clock_seconds_is_configurable():
    d = example_duel(clock_seconds=30)
    assert d.clocks(0)["alice"] == pytest.approx(30)
    assert d.done(31)


# ---- bot clock -----------------------------------------------------------------------


def test_bot_is_charged_exactly_bot_move_seconds_whatever_t_says():
    # bob is a bot. He replies instantly in one game and "slowly" in the other.
    fast = Duel({"alice": "crane", "bob": "whelp"}, "alice", bots=["bob"])
    fast.guess("alice", "moist", 1)
    fast.guess("bob", "slate", 1)
    assert fast.clocks(1)["bob"] == pytest.approx(120 - 15)

    slow = Duel({"alice": "crane", "bob": "whelp"}, "alice", bots=["bob"])
    slow.guess("alice", "moist", 1)
    slow.guess("bob", "slate", 40)
    assert slow.clocks(40)["bob"] == pytest.approx(120 - 15)


def test_bot_moving_first_at_a_huge_t_is_not_flagged():
    d = Duel({"alice": "crane", "bob": "whelp"}, "bob", bots=["bob"])
    d.guess("bob", "moist", 500)
    assert not d.done(500)
    assert d.clocks(500)["bob"] == pytest.approx(105)


def test_bot_move_seconds_is_configurable():
    d = Duel({"alice": "crane", "bob": "whelp"}, "bob", bots=["bob"], bot_move_seconds=10)
    d.guess("bob", "moist", 3)
    assert d.clocks(3)["bob"] == pytest.approx(110)


def test_bot_charge_accumulates_per_legal_guess_only():
    d = Duel({"alice": "crane", "bob": "whelp"}, "bob", bots=["bob"])
    d.guess("bob", "xxxxx", 2)  # rejected: no charge
    d.guess("bob", "moist", 3)
    d.guess("alice", "slate", 4)
    d.guess("bob", "dough", 5)
    assert d.clocks(5)["bob"] == pytest.approx(120 - 30)


def test_bot_can_make_all_seven_guesses_with_default_charge():
    d = Duel({"alice": "abode", "bob": "crane"}, "alice", bots=["bob"])
    play_filler(d)
    assert d.clocks(42)["bob"] == pytest.approx(120 - 7 * 15)  # 15 s left, not flagged
    o = d.outcome(42)
    assert o.reason == "defended"  # reached the defend path, not "flag"
    assert o.winner == "alice"


# ---- drop ----------------------------------------------------------------------------


@pytest.mark.parametrize("dropper, winner", [("alice", "bob"), ("bob", "alice")])
def test_drop_gives_the_opponent_a_forfeit_win(dropper, winner):
    d = example_duel()
    d.guess("alice", "moist", 10)
    d.drop(dropper, 12)
    assert d.done(12)
    o = d.outcome(12)
    assert (o.winner, o.reason) == (winner, "forfeit")


def test_guess_after_drop_raises():
    d = example_duel()
    d.drop("bob", 3)
    with pytest.raises(DuelError):
        d.guess("alice", "moist", 4)


# ---- public candidates (R8) ----------------------------------------------------------


def test_public_candidates_before_any_guess_is_every_answer():
    d = example_duel()
    assert d.public_candidates("alice") == d.public_candidates("bob") == len(rules.ANSWERS)


def test_public_candidates_on_the_design_example():
    # Counts from the design table, re-derived with game.rules.feedback:
    # (WHELP, CRANE) after turn 1..4 = (448, 448), (28, 24), (2, 11), (1, 1).
    d = example_duel()
    expected = [(448, 448), (28, 24), (2, 11), (1, 1)]
    for (player, word, t), (whelp_n, crane_n) in zip(EXAMPLE_MOVES, expected):
        d.guess(player, word, t)
        assert d.public_candidates("bob") == whelp_n
        assert d.public_candidates("alice") == crane_n


# ---- score (R9) ----------------------------------------------------------------------


def test_score_on_the_example_game():
    # win 10, speed 2 * (7 - 3) = 8, clock: alice used 10 + 15 + 12 = 37 s, 83 s left,
    # floor(83 / 15) = 5; bob used 15 + 20 = 35 s, 85 s left -> 5; cover floor(log2(1)) = 0.
    # (The design text says "1:12 -> +4", but 1:12 is the wall time of the last move;
    # tests/fixtures/duel_example.jsonl says alice 23, bob 5, i.e. clock 5.)
    d = example_duel()
    play(d, EXAMPLE_MOVES)
    s = d.score(72)
    assert s["alice"]["win"] == 10
    assert s["alice"]["speed"] == 8
    assert s["alice"]["clock"] == 5
    assert s["alice"]["cover"] == 0
    assert s["alice"]["total"] == 23
    assert s["bob"]["win"] == 0
    assert s["bob"]["speed"] == 0
    assert s["bob"]["clock"] == 5
    assert s["bob"]["cover"] == 0
    assert s["bob"]["total"] == 5


def test_draw_gives_no_win_or_speed():
    d = example_duel()
    play_filler(d)
    s = d.score(42)
    for p in ("alice", "bob"):
        assert s[p]["win"] == 0
        assert s[p]["speed"] == 0
        assert s[p]["total"] == s[p]["clock"] + s[p]["cover"]
    # each player used 21 s -> 99 s left -> floor(99 / 15) = 6
    assert s["alice"]["clock"] == s["bob"]["clock"] == 6
    assert s["alice"]["cover"] == s["bob"]["cover"] == 0


def test_defend_win_score_uses_cover_and_zero_speed():
    d = Duel({"alice": "abode", "bob": "crane"}, "alice")
    play_filler(d)
    s = d.score(42)
    assert s["alice"]["win"] == 10
    assert s["alice"]["speed"] == 0  # all 7 guesses used
    assert s["alice"]["cover"] == math.floor(math.log2(2)) == 1
    assert s["bob"]["cover"] == 0
    assert s["bob"]["win"] == 0


# ---- Match ---------------------------------------------------------------------------


def test_match_can_be_created():
    # The contract only gives the constructor; how games are fed in and totals read back
    # is not specified, so alternation and summing are not tested here (see report).
    m = Match(["alice", "bob"], games=4)
    assert m is not None


# ---- power-ups (R7) -------------------------------------------------------------------


def test_smoke_is_not_a_turn_and_hides_the_next_guess_on_your_own_word():
    d = example_duel()
    d.smoke("alice", 3)
    assert d.to_move == "alice" and d.smoke_armed("alice")
    assert d.clocks(3)["alice"] == pytest.approx(117)  # the clock keeps running
    r = d.guess("alice", "slate", 10)
    assert r.smoked and r.guesses_used == 1
    assert r.patterns["alice"] == rules.feedback("slate", "crane")  # the core still knows it
    assert d.turns[0].smoked and d.turns[0].shown("alice") is None
    assert d.turns[0].shown("bob") == rules.feedback("slate", "whelp")
    assert d.public_candidates("alice") == len(rules.ANSWERS)  # nothing shown on CRANE
    assert d.public_candidates("bob") == 61  # the pattern on WHELP was shown
    d.guess("bob", "moist", 20)
    assert not d.turns[1].smoked  # only the next guess


def test_smoke_once_per_game_and_only_on_your_turn():
    d = example_duel()
    with pytest.raises(DuelError, match="not your turn"):
        d.smoke("bob", 1)
    d.smoke("alice", 1)
    with pytest.raises(DuelError, match="power-up used"):
        d.smoke("alice", 2)
    d.guess("alice", "moist", 3)
    d.guess("bob", "slate", 4)
    with pytest.raises(DuelError, match="power-up used"):
        d.smoke("alice", 5)
    assert d.powers_left("alice") == ["probe", "swap"]


def test_probe_answers_privately_and_uses_the_turn_not_a_guess():
    d = example_duel()
    assert d.probe("alice", "E", 4) is True  # WHELP has an E
    assert d.to_move == "bob"
    assert d.clocks(4)["alice"] == pytest.approx(116)
    t = d.turns[0]
    assert (t.kind, t.word, t.letter, t.present, t.patterns) == ("probe", None, "e", True, {})
    assert d.probe("bob", "z", 6) is False  # CRANE has no Z
    assert d.public_candidates("alice") == d.public_candidates("bob") == len(rules.ANSWERS)
    assert d.guess("alice", "moist", 7).guesses_used == 1  # the probe wasn't a guess
    d.guess("bob", "slate", 8)
    with pytest.raises(DuelError, match="power-up used"):
        d.probe("alice", "a", 9)


@pytest.mark.parametrize("letter", ["", "ab", "1", "é", None])
def test_probe_needs_one_letter(letter):
    d = example_duel()
    with pytest.raises(DuelError, match="not a letter"):
        d.probe("alice", letter, 1)
    assert d.powers_left("alice") == ["smoke", "probe", "swap"]


def test_bot_probe_is_charged_bot_move_seconds():
    d = Duel({"alice": "crane", "bob": "whelp"}, "bob", bots=["bob"])
    d.probe("bob", "c", 50)
    assert d.clocks(50)["bob"] == pytest.approx(105)


def test_swap_keeps_every_shown_color_true():
    d = example_duel()
    d.guess("alice", "moist", 1)
    d.guess("bob", "slate", 2)  # CRANE: --G-G; 24 answers fit
    assert len(d.swap_options("alice")) == 23 and "grace" in d.swap_options("alice")
    assert d.swap("alice", "grace", 5) is None
    assert d.secret("alice") == "grace" and d.to_move == "bob"
    assert d.turns[-1].kind == "swap" and d.turns[-1].word is None
    assert d.public_candidates("alice") == 24  # nothing they saw changed
    assert d.guess("bob", "crane", 6).solved is False  # the old word no longer wins
    assert d.guess("alice", "whelp", 7).solved
    assert d.score(7)["alice"]["speed"] == 2 * (7 - 2)  # the swap wasn't a guess


@pytest.mark.parametrize("word,reason", [
    ("xxxxx", "not an answer"), ("qajaq", "not an answer"),
    ("crane", "that is already your word"),
    ("crown", "doesn't fit the colors they've seen"),
])
def test_refused_swap_uses_neither_the_turn_nor_the_power_up(word, reason):
    d = example_duel()
    d.guess("alice", "moist", 1)
    d.guess("bob", "slate", 2)
    assert d.swap("alice", word, 3) == reason
    assert d.to_move == "alice" and d.secret("alice") == "crane"
    assert "swap" in d.powers_left("alice")


def test_swap_respects_the_opponents_probe_answers():
    """Design §I.10, settled: a swap may not make a probe answer false."""
    d = example_duel()
    d.guess("alice", "moist", 1)
    d.probe("bob", "g", 2)  # CRANE has no G
    assert d.swap("alice", "grace", 3) == "doesn't fit their probe"
    assert d.swap("alice", "crave", 4) is None


def test_swap_ignores_your_smoked_guess_but_not_the_opponents():
    d = example_duel()
    d.smoke("alice", 0)
    d.guess("alice", "crown", 1)  # smoked: bob never saw CROWN's colors on CRANE
    d.guess("bob", "slate", 2)
    assert d.swap_problem("alice", "grace") is None  # CROWN on GRACE differs, but it's hidden
    assert d.swap_problem("alice", "spree") == "doesn't fit the colors they've seen"  # SLATE


def test_power_ups_after_game_over_or_out_of_turn_raise():
    d = example_duel()
    d.guess("alice", "whelp", 1)
    for call in (lambda: d.smoke("bob", 2), lambda: d.probe("bob", "a", 2),
                 lambda: d.swap("bob", "crave", 2)):
        with pytest.raises(DuelError, match="game over"):
            call()


def test_a_late_probe_flags_like_a_late_guess():
    d = example_duel(clock_seconds=30)
    with pytest.raises(DuelError, match="game over"):
        d.probe("alice", "e", 30)
    assert (d.outcome(30).winner, d.outcome(30).reason) == ("bob", "flag")


def test_a_player_out_of_guesses_sits_out_and_defend_decides():
    """Probe and swap use turns, not guesses, so one player can run out first."""
    d = example_duel(max_guesses=2)
    d.guess("alice", "moist", 1)
    d.probe("bob", "e", 2)
    d.guess("alice", "slate", 3)  # alice: 2 of 2 used
    assert d.to_move == "bob"
    d.guess("bob", "dough", 4)
    assert d.to_move == "bob"  # alice sits out
    d.guess("bob", "pinch", 5)
    assert d.done(5) and d.outcome(5).reason in ("defended", "draw")


def test_flag_is_latched_once_reported():
    d = example_duel(clock_seconds=10)
    d.guess("alice", "moist", 3)  # bob's clock runs out at t=13
    assert d.outcome(20).reason == "flag"
    frozen = (d.score(20), d.clocks(20), d.outcome(20))
    for t in (0, 5, 13, 100):
        assert (d.score(t), d.clocks(t), d.outcome(t)) == frozen
        assert d.done(t)


def test_match_totals_keep_an_earlier_flag():
    m = Match(["alice", "bob"], games=2)
    secrets = {"alice": "crane", "bob": "whelp"}
    g1 = m.new_game(secrets, clock_seconds=10)
    g1.guess("alice", "moist", 3)
    assert g1.outcome(20).reason == "flag"  # the server reads the flag at t=20
    g2 = m.new_game(secrets)  # bob moves first and solves alice's word at t=1
    g2.guess("bob", "crane", 1)
    expected = {p: g1.score(20)[p]["total"] + g2.score(1)[p]["total"] for p in m.players}
    assert m.totals(1) == expected
