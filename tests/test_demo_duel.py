"""The Double Edge demo (python -m demo.duel): what it prints is what the rules say."""

from __future__ import annotations

import json
import socket
import urllib.request
from pathlib import Path

import pytest

from demo import duel as demo_duel

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "duel_example.jsonl"


def fixture_guessed():
    lines = [json.loads(x) for x in FIXTURE.read_text().splitlines() if x.strip()]
    return [x["msg"] for x in lines
            if x["dir"] == "out" and x["who"] == "alice" and x["msg"]["type"] == "guessed"]


def test_example_matches_the_recorded_game():
    """Same colors, same 'answers left', same winner and score as the fixture (alice = you,
    bob = rival)."""
    log = demo_duel.run_example()
    rename = {"alice": "you", "bob": "rival"}
    want = fixture_guessed()
    assert [m.word for m in log.moves] == [g["word"] for g in want]
    for m, g in zip(log.moves, want):
        assert m.by == rename[g["by"]]
        assert m.patterns == {rename[k]: v for k, v in g["patterns"].items()}
        assert m.left == {rename[k]: v for k, v in g["public_candidates"].items()}
    assert (log.winner, log.reason) == ("you", "solved")
    assert {p: s["total"] for p, s in log.score.items()} == {"you": 23, "rival": 5}


def test_scripted_match_is_complete_and_the_same_every_run():
    a = demo_duel.run_match("plain", "careful", games=2, seed=0)
    b = demo_duel.run_match("plain", "careful", games=2, seed=0)
    assert [(g.secrets, [m.word for m in g.moves], g.winner, g.reason) for g in a] == \
           [(g.secrets, [m.word for m in g.moves], g.winner, g.reason) for g in b]
    assert [g.first for g in a] == ["plain", "careful"]  # first move alternates
    for g in a:
        assert g.reason in demo_duel.REASON_TEXT
        words = [m.word for m in g.moves]
        assert len(words) == len(set(words))  # nobody repeats a word
        assert all(sum(m.by == p for m in g.moves) <= demo_duel.MAX_GUESSES for p in g.secrets)


def test_scripted_and_example_commands_print_a_result(capsys):
    assert demo_duel.main(["--scripted", "--styles", "plain", "plain", "--games", "1"]) == 0
    out = capsys.readouterr().out
    assert "plain-1" in out and "plain-2" in out and "Match total" in out
    assert demo_duel.main(["--example"]) == 0
    out = capsys.readouterr().out
    assert "Winner: you" in out and "you 23" in out and "rival 5" in out


def test_web_explains_itself_while_the_server_is_missing(capsys):
    if demo_duel.server_available():
        pytest.skip("game/duel_server.py is merged; the next test covers --web")
    assert demo_duel.main(["--web", "--no-browser"]) == 2
    assert "isn't merged yet" in capsys.readouterr().out


def test_web_starts_the_server_and_serves_the_page():
    if not demo_duel.server_available():
        pytest.skip("game/duel_server.py (Tony's half) is not merged yet")
    with socket.socket() as s:
        s.bind(("localhost", 0))
        port = s.getsockname()[1]
    proc, url = demo_duel.start_web(seed=0, style="plain", games=1, host="localhost",
                                    port=port)
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            assert r.status == 200 and b"<html" in r.read().lower()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
