"""Hand-written cases for the Double Edge bot (bot/duel.py), design §I.5. Agents may not edit
this file (checked by `python -m checks sums`).

AUTHORSHIP: §I.5 asks Tony (a person) to write these for Mahitha's bot. They were written by
the agent (Claude), at Mahitha's request, on 2026-12-01, and the same agent wrote much of
bot/duel.py. Treat this file as weaker evidence than a person's; Tony should review it
(see DECISIONS.md D8).
"""

from __future__ import annotations

import pytest

from bot.factory import BotSpec, make_bot
from bot.greedy import GreedyBot
from game import rules

LAMBDAS = [0.0, 0.5, 2.0]


def history(guesses, mine, theirs):
    """The bot's view: (guess, colors on my word, colors on theirs)."""
    return [(g, rules.feedback(g, mine), rules.feedback(g, theirs)) for g in guesses]


def answers_left(guesses, word):
    return [a for a in rules.ANSWERS
            if all(rules.feedback(g, a) == rules.feedback(g, word) for g in guesses)]


@pytest.fixture(scope="module")
def duel_bot(words, table):
    cache = {}

    def get(lam):
        if lam not in cache:
            cache[lam] = make_bot(BotSpec(kind="duel", leak_weight=lam), words, table)
        return cache[lam]

    return get


@pytest.mark.parametrize("lam", LAMBDAS)
def test_one_answer_left_on_their_word_the_bot_guesses_it(duel_bot, lam):
    # The §I.1 example from CRANE's side: after these four, only WHELP fits.
    guesses = ["moist", "slate", "dough", "pinch"]
    assert answers_left(guesses, "whelp") == ["whelp"]
    assert duel_bot(lam).next_move("crane", history(guesses, "crane", "whelp")) == "whelp"


@pytest.mark.parametrize("lam", LAMBDAS)
def test_own_word_fully_exposed_the_bot_guesses_a_candidate(duel_bot, lam):
    # The bot hides WHELP; the same four guesses pin it down (nothing left to hide), while
    # the opponent's JAZZY still has ARRAY, JAZZY and KAYAK. Hiding is pointless now, so the
    # bot should go for a word that can still be theirs.
    guesses = ["moist", "slate", "dough", "pinch"]
    assert answers_left(guesses, "whelp") == ["whelp"]
    assert answers_left(guesses, "jazzy") == ["array", "jazzy", "kayak"]
    move = duel_bot(lam).next_move("whelp", history(guesses, "whelp", "jazzy"))
    assert move in ("array", "jazzy", "kayak")


@pytest.mark.parametrize("guesses", [[], ["slate"], ["moist", "slate"], ["moist", "slate", "dough"]])
def test_lambda_zero_plays_greedybots_guess(duel_bot, bots, guesses):
    # With λ = 0 the bot ignores its own word: it should play exactly what the race bot
    # (GreedyBot, all guesses, entropy) plays on the colors of the opponent's word.
    greedy = bots("all")
    assert isinstance(greedy, GreedyBot)
    race = [(g, rules.feedback(g, "whelp")) for g in guesses]
    want = greedy.next_guess(race) if guesses else greedy.opener
    assert duel_bot(0.0).next_move("crane", history(guesses, "crane", "whelp")) == want
