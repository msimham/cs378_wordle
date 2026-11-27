"""Call any Player from async code without blocking the event loop."""

from __future__ import annotations

import asyncio

from bot.types import History, Player


async def next_guess_async(bot: Player, history: History) -> str:
    snapshot = tuple(history)  # the caller may keep appending to its own list meanwhile
    return await asyncio.to_thread(bot.next_guess, snapshot)
