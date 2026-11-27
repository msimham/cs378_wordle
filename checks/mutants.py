"""Deliberately broken feedback functions, each a realistic bug (design §8.2, decision D4).

Used to measure which validation method catches what: the all-pairs comparison with B's
independent table, and the replay of Selby's tree.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable


def _encode(colors: list[int]) -> int:
    return sum(c * 3 ** (4 - i) for i, c in enumerate(colors))


def m1_yellow_before_green(guess: str, answer: str) -> int:
    """One left-to-right pass: a letter's supply can be used up by a yellow before its green."""
    supply = Counter(answer)
    colors = []
    for i in range(5):
        if supply[guess[i]] > 0:
            supply[guess[i]] -= 1
            colors.append(2 if guess[i] == answer[i] else 1)
        else:
            colors.append(0)
    return _encode(colors)


def m2_supply_never_used_up(guess: str, answer: str) -> int:
    """Every non-green copy of a letter that is unmatched somewhere turns yellow."""
    unmatched = {answer[i] for i in range(5) if guess[i] != answer[i]}
    return _encode([2 if g == a else (1 if g in unmatched else 0) for g, a in zip(guess, answer)])


def m3_yellows_right_to_left(guess: str, answer: str) -> int:
    colors = [2 if guess[i] == answer[i] else 0 for i in range(5)]
    supply = Counter(answer[i] for i in range(5) if colors[i] != 2)
    for i in reversed(range(5)):
        if colors[i] == 0 and supply[guess[i]] > 0:
            colors[i] = 1
            supply[guess[i]] -= 1
    return _encode(colors)


def _correct_colors(guess: str, answer: str) -> list[int]:
    colors = [2 if guess[i] == answer[i] else 0 for i in range(5)]
    supply = Counter(answer[i] for i in range(5) if colors[i] != 2)
    for i in range(5):
        if colors[i] == 0 and supply[guess[i]] > 0:
            colors[i] = 1
            supply[guess[i]] -= 1
    return colors


def m4_digits_reversed(guess: str, answer: str) -> int:
    """Position 0 as the least significant digit."""
    return _encode(_correct_colors(guess, answer)[::-1])


def m5_green_yellow_swapped(guess: str, answer: str) -> int:
    return _encode([{2: 1, 1: 2, 0: 0}[c] for c in _correct_colors(guess, answer)])


def m6_repeat_letter_always_gray(guess: str, answer: str) -> int:
    """A letter that already appeared earlier in the guess is always gray, even if green."""
    colors = _correct_colors(guess, answer)
    return _encode([0 if guess[i] in guess[:i] else colors[i] for i in range(5)])


MUTANTS: dict[str, Callable[[str, str], int]] = {
    "M1 yellows before greens": m1_yellow_before_green,
    "M2 yellow supply never used up": m2_supply_never_used_up,
    "M3 yellows right to left": m3_yellows_right_to_left,
    "M4 digit order reversed": m4_digits_reversed,
    "M5 green/yellow swapped": m5_green_yellow_swapped,
    "M6 repeated letter always gray": m6_repeat_letter_always_gray,
}
