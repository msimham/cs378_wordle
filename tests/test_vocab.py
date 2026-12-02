"""The duel bot's human vocabulary (vocab="scowl60", DECISIONS.md D7)."""

from __future__ import annotations

import pytest

from bot.factory import BotSpec, make_bot
from bot.patterns import feedback_b
from bot.wordlists import DATA_DIR, WordLists


@pytest.fixture(scope="module")
def human():
    return make_bot(BotSpec(kind="duel", vocab="scowl60", pool="vocab", leak_weight=1.0))


@pytest.fixture(scope="module")
def vocab():
    return WordLists.load(vocab="scowl60")


def test_vocab_is_scowl60_plus_every_answer_and_only_legal_words(words, vocab):
    scowl = set((DATA_DIR / "scowl60.txt").read_text().split())
    assert len(scowl) == 5054
    assert set(vocab.answers) == scowl | set(words.answers)  # 5,114: every answer is possible
    assert set(vocab.answers) <= set(words.guesses)  # and every one is a legal guess
    assert vocab.guesses == words.guesses  # it can read any guess the opponent makes
    assert {"admin", "donut", "cyber"} <= set(vocab.answers) - scowl  # answers SCOWL lacks
    assert {"panda", "oasis", "lawns"} <= set(vocab.answers) - set(words.answers)  # decoys


def test_scowl60_file_is_checked_against_its_hash(tmp_path):
    for name in ("answers.txt", "allowed.txt"):
        (tmp_path / name).write_bytes((DATA_DIR / name).read_bytes())
    (tmp_path / "scowl60.txt").write_text("slate\n")
    with pytest.raises(ValueError, match="scowl60.txt"):
        WordLists.load(tmp_path, vocab="scowl60")


def test_spec_rejects_mixing_vocab_with_the_all_pool_or_the_race_bot():
    with pytest.raises(ValueError, match="pool='vocab'"):
        BotSpec(kind="duel", vocab="scowl60", pool="all")
    with pytest.raises(ValueError, match="kind='duel'"):
        BotSpec(kind="greedy", vocab="scowl60", pool="vocab")
    with pytest.raises(ValueError, match="unknown vocab"):
        BotSpec(kind="duel", vocab="webster")


def test_own_secret_is_always_a_real_answer(human, words):
    assert all(human.choose_secret(s) in words.answers for s in range(200))


@pytest.mark.parametrize("secret", ["admin", "donut", "slate", "watch", "fjord", "axion"])
def test_guesses_only_dictionary_words_and_still_finds_answers_outside_scowl(human, vocab,
                                                                            words, secret):
    """It never plays SOARE-style words, and an answer SCOWL lacks (ADMIN) is still found."""
    me = human.choose_secret(1)
    hist = []
    while not hist or hist[-1][0] != secret:
        g = human.next_move(me, hist)
        assert g in vocab.answers
        hist.append((g, feedback_b(g, me), feedback_b(g, secret)))
        assert len(hist) <= 10
    assert "soare" not in [h[0] for h in hist]


def test_careful_bot_never_stalls_on_blank_guesses(human):
    """With DONUT/DONGS left, every splitting guess leaked more than it gained, so the careful
    bot played words that tell it nothing (ABBEY, ABIDE, ...) forever. Now it splits them."""
    me, secret = "group", "donut"
    hist = [(g, feedback_b(g, me), feedback_b(g, secret)) for g in ("blind", "dandy", "keyed", "alloy")]
    g = human.next_move(me, hist)
    assert feedback_b(g, "donut") != feedback_b(g, "dongs")
