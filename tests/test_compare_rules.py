"""The winner-rule comparison behind DECISIONS.md D3 (python -m game.compare_rules)."""

from game.compare_rules import bot_games, compare, opponents, race_once


def _rows(human_seconds):
    return {(r["name"], r["rule"]): r for r in compare(human_seconds)}


def test_first_to_solve_gives_the_bot_every_race_but_fewest_guesses_does_not():
    rows = _rows(5.0)
    for name in opponents():
        fewest, first = rows[name, "fewest_guesses"], rows[name, "first_to_solve"]
        assert (first["opponent"], first["draw"], first["bot"]) == (0, 0, 2315)
        # every race the opponent wins on guesses, it loses on speed
        assert first["robbed"] == fewest["opponent"] > 0
        assert fewest["robbed"] == 0
    perfect = rows["perfect player (Selby)", "fewest_guesses"]
    assert (perfect["opponent"], perfect["draw"], perfect["bot"]) == (551, 1304, 460)
    rand = rows["random player (seed 0)", "fewest_guesses"]
    assert (rand["opponent"], rand["draw"], rand["bot"]) == (415, 840, 1060)


def test_fewest_guesses_ignores_speed_and_first_to_solve_is_decided_by_it():
    slow, fast = _rows(5.0), _rows(0.01)  # 0.01 s per guess: faster than the bot
    for name in opponents():
        assert slow[name, "fewest_guesses"] == fast[name, "fewest_guesses"]
    assert fast["perfect player (Selby)", "first_to_solve"]["opponent"] == 2315


def test_one_race_by_hand():
    """WATCH: the bot needs 5 guesses and Selby's player 4, so the opponent guessed better."""
    bot, selby = bot_games()["watch"], opponents()["perfect player (Selby)"]["watch"]
    assert bot == ["soare", "clint", "bumph", "hatch", "watch"]
    assert selby == ["salet", "corby", "humph", "watch"]
    assert race_once("watch", "fewest_guesses", bot, selby, 5.0) == "opponent"
    assert race_once("watch", "first_to_solve", bot, selby, 5.0) == "bot"
