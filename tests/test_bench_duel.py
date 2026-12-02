"""The D5 tournament (python -m bench.duel): its rules, determinism and replay check."""

from __future__ import annotations

import json
import math

import pytest

from bench import duel as bd
from game import rules


def test_secret_pairs_are_seeded_answers_and_never_the_same_word():
    a, b = bd.secret_pairs(50), bd.secret_pairs(50)
    assert a == b and a != bd.secret_pairs(50, seed=1)
    assert all(x in rules.ANSWERS and y in rules.ANSWERS and x != y for x, y in a)


def test_summary_points_rate_and_interval_follow_the_written_rule():
    games = ([{"winner": "a", "reason": "solved", "moves": ["x"] * 5, "totals": {"a": 20, "b": 4}}] * 6
             + [{"winner": None, "reason": "draw", "moves": ["x"] * 14, "totals": {"a": 4, "b": 4}}] * 2
             + [{"winner": "b", "reason": "solved", "moves": ["x"] * 6, "totals": {"a": 3, "b": 18}}] * 2)
    s = bd.summarize(games)
    rate = (6 + 0.5 * 2) / 10
    half = 1.96 * math.sqrt(rate * (1 - rate) / 10)
    assert (s["a_wins"], s["draws"], s["b_wins"]) == (6, 2, 2)
    assert s["a_points_rate"] == round(rate, 4)
    assert s["a_ci95"] == [round(rate - half, 4), round(rate + half, 4)]
    assert s["reasons"] == {"draw": 2, "solved": 8}
    assert s["avg_game_length"] == round((6 * 5 + 2 * 14 + 2 * 6) / 10, 3)


def test_each_game_follows_the_real_core():
    g = bd.play_game((1.0, True), (0.0, False), ("crane", "whelp"), "a", bd.VOCAB)
    assert g["reason"] in ("solved", "defended", "draw") and g["first"] == "a"
    # replay through game.duel and compare the outcome
    from game.duel import Duel

    d = Duel({"a": "crane", "b": "whelp"}, "a", bots=("a", "b"))
    for i, m in enumerate(g["moves"], 1):
        if m.startswith("*"):
            d.smoke(d.to_move, float(i))
        d.guess(d.to_move, m.lstrip("*"), float(i))
    assert d.done(99.0) and (d.outcome(99.0).winner, d.outcome(99.0).reason) == (g["winner"], g["reason"])
    assert not any(m.startswith("*") for m in g["moves"][1::2])  # b (λ = 0, no smoke) never smokes


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    path = tmp_path_factory.mktemp("duel") / "t.json"
    t = bd.tournament(pairs=2, seed=5, vocab=bd.VOCAB, workers=1)
    path.write_text(json.dumps(t, sort_keys=True))
    return path, t


def test_tournament_is_deterministic_and_covers_every_pairing(small):
    _, t = small
    assert len(t["pairings"]) == 10 and all(p["summary"]["games"] == 4 for p in t["pairings"])
    again = bd.tournament(pairs=2, seed=5, vocab=bd.VOCAB, workers=1)
    assert again["games_sha256"] == t["games_sha256"]


def test_verify_replays_the_file_and_catches_an_edit(small, tmp_path):
    path, t = small
    assert bd.verify(path, prefix=1, workers=1) == []
    bad = json.loads(path.read_text())
    bad["pairings"][3]["games"][0]["moves"][0] = "zzzzz"
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(bad))
    errors = bd.verify(edited, prefix=1, workers=1)
    assert any("differs" in e for e in errors) and any("games_sha256" in e for e in errors)
