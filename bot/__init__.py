"""Wordle Race solver bot (Partner B).

Names are imported lazily so `python -m bot.patterns` / `python -m bot.client` don't import
their own module twice.
"""

__all__ = ["BotSpec", "History", "Player", "make_bot"]


def __getattr__(name: str):
    if name in ("BotSpec", "make_bot"):
        from bot import factory

        return getattr(factory, name)
    if name in ("History", "Player"):
        from bot import types

        return getattr(types, name)
    raise AttributeError(name)
