"""The duel page's pure logic (`demo/web/duel.html`, between ==PURE== and ==/PURE==) agrees
with the game's rules. Runs the block in Node; skipped where Node isn't installed."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from game import rules
from game.duel import Duel
from tests.conftest import ROOT

PAGE = ROOT / "demo" / "web" / "duel.html"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run_pure(expr: str):
    """Evaluate `expr` after the page's pure block; return its JSON value."""
    html = PAGE.read_text()
    block = re.search(r"// ==PURE==.*?\n(.*?)// ==/PURE==", html, re.S)
    assert block, "the page lost its ==PURE== block"
    src = block.group(1) + f"\nprocess.stdout.write(JSON.stringify({expr}));\n"
    out = subprocess.run([NODE, "-e", src], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def test_page_script_parses():
    script = re.findall(r"<script>(.*?)</script>", PAGE.read_text(), re.S)[-1]
    subprocess.run([NODE, "--check", "-"], input=script, text=True, check=True,
                   capture_output=True, timeout=60)


def test_page_has_the_same_answers_and_feedback_as_the_game():
    got = run_pure('[ANSWERS, ["crane","whelp","eerie","geese"].map(g => '
                   '["speed","abbey","crane"].map(a => feedback(g, a)))]')
    assert got[0] == list(rules.ANSWERS)
    assert got[1] == [[rules.feedback(g, a) for a in ("speed", "abbey", "crane")]
                      for g in ("crane", "whelp", "eerie", "geese")]


def test_swap_options_match_the_core():
    """After MOIST and SLATE, and bob probing R, alice's options are the core's."""
    d = Duel({"alice": "crane", "bob": "whelp"}, "alice")
    d.guess("alice", "moist", 1)
    d.guess("bob", "slate", 2)
    d.guess("alice", "dough", 3)
    d.probe("bob", "r", 4)
    shown = [[t.word, t.shown("alice")] for t in d.turns if t.shown("alice") is not None]
    got = run_pure(f'swapOptions("crane", {json.dumps(shown)}, ["r"])')
    assert got == d.swap_options("alice") and got  # a non-empty, identical list


def test_their_candidates_match_the_cores_public_count_and_use_probes():
    """theirCandidates (demo 4's guesser) agrees with Duel.public_candidates, then a probe."""
    d = Duel({"alice": "crane", "bob": "whelp"}, "alice")
    for who, word in (("alice", "moist"), ("bob", "slate"), ("alice", "dough")):
        d.guess(who, word, 1)
    turns = [{"kind": "guess", "word": t.word, "p": {"bob": t.shown("bob")}} for t in d.turns]
    got = run_pure(f'[theirCandidates({json.dumps(turns)}, "bob", []), '
                   f'theirCandidates({json.dumps(turns)}, "bob", [["w", false]])]')
    assert len(got[0]) == d.public_candidates("bob") and "whelp" in got[0]
    assert got[1] == [w for w in got[0] if "w" not in w]


def test_demo_guessers_pick_from_the_candidates():
    got = run_pure('[splitBest(["whelp","wheel","shelf"]), splitBest(["abbey"]), '
                   'probeLetter(["crane","crate","grape","shape"], [])]')
    assert got[0] in ("whelp", "wheel", "shelf") and got[1] == "abbey"
    assert got[2] in "cgsrhtnp"  # a letter in some words but not all (a, e are in all four)


def test_expected_left_is_the_average_group_size():
    """expectedLeft = sum of squared group sizes / N: a word that splits 4 ways 2+1+1 -> (4+1+1)/4."""
    got = run_pure('[expectedLeft(["whelp","wheel","shelf","crane"], "whelp"), expectedLeft([], "whelp"), '
                   'expectedLeft(ANSWERS, "crane")]')
    groups = {}
    for a in rules.ANSWERS:
        groups[rules.feedback("crane", a)] = groups.get(rules.feedback("crane", a), 0) + 1
    assert got[1] == 0
    assert abs(got[2] - sum(n * n for n in groups.values()) / len(rules.ANSWERS)) < 1e-9
    assert 1 <= got[0] <= 4
