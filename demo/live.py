"""Host a real race on localhost for the live demos: the race server plus the bot.

LiveRace runs game.server.RaceServer and the bot (bot.client.BotClient) on a background
thread, so the demo can open the game's terminal UI (game.tui) in the foreground for you to
play in. Other people can join from other terminals (or laptops, with --host 0.0.0.0):

    python -m game.tui --server ws://localhost:8765 --name bob
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
from pathlib import Path

from websockets.asyncio.server import serve

from bot.client import BotClient, BotRaceResult
from demo.common import board, bot
from game import rules
from game.server import RaceServer

ROOT = Path(__file__).resolve().parent.parent


class LiveRace:
    def __init__(self, secret: str, *, players: int = 2, host: str = "localhost",
                 port: int = 8765, bot_name: str = "bot", feedback=None) -> None:
        self.secret = secret
        self.feedback = feedback  # replaces game.rules.feedback on the server (demo 2's bug)
        self.players = players
        self.host = host
        self.port = port
        self.bot_name = bot_name
        self.server: RaceServer | None = None
        self.bot_result: BotRaceResult | None = None
        self.error: BaseException | None = None
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None

    @property
    def url(self) -> str:
        host = "localhost" if self.host in ("0.0.0.0", "::", "") else self.host
        return f"ws://{host}:{self.port}"

    def start(self) -> None:
        """Start the server and the bot; return once the server is listening."""
        bot("all"), bot("candidates")  # warm up (table load + openers) before listening
        self._thread = threading.Thread(target=lambda: asyncio.run(self._run()), daemon=True)
        self._thread.start()
        self._ready.wait()
        if self.error:
            raise self.error

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for the race to finish; True if it did."""
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def stop(self) -> None:
        if self._loop and self._stop and self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._stop.set)
            self._thread.join(5)

    def ranking(self) -> list[dict] | None:
        if self.server is None or not self.server.done.is_set():
            return None
        return [{"name": self.server.names[s.player_id], "guesses": s.guesses,
                 "solved": s.solved, "place": s.place, "dropped": s.dropped}
                for s in self.server.race.ranking()]

    async def _run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        self.server = RaceServer(self.secret, n_players=self.players)
        if self.feedback is not None:
            real, rules.feedback = rules.feedback, self.feedback  # the server colors with it
        try:
            await self._serve()
        finally:
            if self.feedback is not None:
                rules.feedback = real

    async def _serve(self) -> None:
        try:
            ws_server = await serve(self.server.handler, self.host, self.port)
        except OSError as e:
            self.error = OSError(f"could not start the race server on {self.host}:{self.port}: "
                                 f"{e.strerror or e} (is another server running? try --port)")
            self._ready.set()
            return
        self.port = ws_server.sockets[0].getsockname()[1]  # the real port if 0 was given
        self._ready.set()
        client = BotClient(bot("all"), hard_bot=bot("candidates"), name=self.bot_name)
        bot_task = asyncio.create_task(client.play(self.url))
        finished = asyncio.create_task(self.server.done.wait())
        stopped = asyncio.create_task(self._stop.wait())
        await asyncio.wait({finished, stopped}, return_when=asyncio.FIRST_COMPLETED)
        if self.server.done.is_set():
            try:  # the bot reads "results" (or has already left), then returns
                self.bot_result = await asyncio.wait_for(bot_task, 5)
            except Exception:
                pass
        bot_task.cancel()
        stopped.cancel()
        finished.cancel()
        ws_server.close()
        await ws_server.wait_closed()


def run_tui(url: str, name: str) -> int:
    """Open the game's terminal UI in this terminal, joined to the race at url."""
    return subprocess.call([sys.executable, "-m", "game.tui", "--server", url, "--name", name],
                           cwd=ROOT)


def default_name() -> str:
    return os.environ.get("USER") or "you"


def play_live(secret: str, *, name: str, players: int, host: str, port: int,
              intro: list[str], feedback=None) -> LiveRace | None:
    """Host the race, open the TUI for `name`, and print both boards and the ranking after."""
    if name == "bot":
        raise SystemExit("--name can't be 'bot' (that's the bot's name)")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit("the live demo needs a terminal to play in; use --scripted to just print")
    live = LiveRace(secret, players=players, host=host, port=port, feedback=feedback)
    try:
        live.start()
    except OSError as e:
        print(f"  {e}", file=sys.stderr)
        return None
    print(f"  race server running on {live.url}  ({players} players incl. the bot)")
    for line in intro:
        print(f"  {line}")
    if players > 2:
        print(f"  {players - 2} more player(s) must join before it starts, e.g. in another terminal:")
        print(f"      python -m game.tui --server ws://localhost:{live.port} --name bob")
        if host in ("0.0.0.0", "::"):
            print(f"  or from another laptop: ws://<this machine's IP>:{live.port}"
                  "  (ipconfig getifaddr en0)")
    input("\n  Press Enter to open the game (type 5-letter guesses, Enter to submit)... ")
    try:
        run_tui(live.url, name)
    except KeyboardInterrupt:
        pass
    if not live.wait(timeout=0.5):
        live.stop()  # you left before the race finished
    print_summary(live)
    return live


def print_summary(live: LiveRace) -> None:
    res = live.bot_result
    if res and res.history:
        print(f"\n  The bot's board (secret was {live.secret.upper()}):")
        print(board(res.history))
        if res.gave_up:
            print(f"    bot gave up and left: {res.gave_up}")
    ranking = live.ranking()
    if ranking is None:
        print("\n  The race didn't finish (someone quit before the end).")
        return
    print("\n  Server's final ranking (fewest guesses wins; equal guesses = draw):")
    for r in ranking:
        status = ("left (forfeit)" if r["dropped"] else
                  f"solved in {r['guesses']}" if r["solved"] else "did not solve")
        place = r["place"] if r["solved"] else "-"
        print(f"    place {place}  {r['name']:<10} {status}")


def add_live_args(ap) -> None:
    ap.add_argument("--scripted", action="store_true",
                    help="no live game: a scripted player stands in for you and it just prints")
    ap.add_argument("--name", default=default_name(), help="your name in the race")
    ap.add_argument("--players", type=int, default=2,
                    help="players including the bot (2 = you vs the bot)")
    ap.add_argument("--host", default="localhost",
                    help="0.0.0.0 lets other laptops on the network join")
    ap.add_argument("--port", type=int, default=8765)

