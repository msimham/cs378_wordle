"""Host a real race on localhost for the live demos: the race server plus the bot.

LiveRace runs game.server.RaceServer and the bot (bot.client.BotClient) on a background
thread, so the demo can open the game's terminal UI (game.tui) in the foreground for you to
play in. Other people can join from other terminals (or laptops, with --host 0.0.0.0):

    python -m game.tui --server ws://localhost:8765 --name bob

The same port also serves a browser client (demo/web/index.html): with --web you play at
http://localhost:8765 instead of in the terminal, and friends join by opening that page.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import webbrowser
from urllib.parse import quote
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response

from bot.client import BotClient, BotRaceResult
from demo.common import board, bot
from game import rules
from game.server import RaceServer

ROOT = Path(__file__).resolve().parent.parent
PAGE = Path(__file__).resolve().parent / "web" / "index.html"


def _http(body: bytes, content_type: str) -> Response:
    return Response(200, "OK", Headers([("Content-Type", content_type),
                                        ("Content-Length", str(len(body))),
                                        ("Cache-Control", "no-store")]), body)


class LiveRace:
    def __init__(self, secret: str, *, players: int = 2, host: str = "localhost",
                 port: int = 8765, bot_name: str = "bot", feedback=None,
                 show_bot: bool = False, linger: float = 0, page: dict | None = None) -> None:
        self.secret = secret
        # What the browser shows about this demo (/demo.json): its title and intro, and
        # demo-specific extras ("check_secret" = show the correct colors beside yours,
        # "outro" = lines shown once the race is over).
        self.page = page or {}
        self.linger = linger  # seconds to keep serving after the race, so a browser can
                              # still fetch the bot's board for the end-of-race reveal
        # The browser gets the bot's board only once the race ends. Its colors alone would
        # give away the secret (see bot_view). show_bot shows the board live, for races
        # nobody is competing in (the showcase).
        self.show_bot = show_bot
        self.bot_live = BotRaceResult()  # the bot's history, filled in as it plays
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

    @property
    def web_url(self) -> str:
        return "http" + self.url[2:]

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

    def bot_view(self) -> dict:
        """What the browser may see of the bot's board. During the race: nothing but why it
        gave up, if it did. Once the race is over (or with show_bot): everything.

        Not even its colors: the bot is deterministic, so replaying it on the colors gives
        its words, and its last word is the secret (INTERFACES.md leak rule; fixed in 08788c9).
        The give-up message is cut before the history it lists."""
        over = self.server is not None and self.server.done.is_set()
        gave_up = self.bot_live.gave_up
        if not (self.show_bot or over):
            return {"name": self.bot_name, "visible": False,
                    "gave_up": gave_up and gave_up.split(": [")[0]}
        return {"name": self.bot_name, "visible": True, "gave_up": gave_up,
                "history": [list(h) for h in self.bot_live.history]}

    def _process_request(self, connection, request):
        """Websocket upgrades go to the race; plain HTTP gets the browser client."""
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        path = request.path.split("?")[0]
        if path in ("/", "/index.html"):
            return _http(PAGE.read_bytes(), "text/html; charset=utf-8")
        if path == "/demo.json":
            return _http(json.dumps(self.page).encode(), "application/json")
        if path == "/bot.json":
            return _http(json.dumps(self.bot_view()).encode(), "application/json")
        return connection.respond(404, "not found\n")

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
            ws_server = await serve(self.server.handler, self.host, self.port,
                                    process_request=self._process_request)
        except OSError as e:
            self.error = OSError(f"could not start the race server on {self.host}:{self.port}: "
                                 f"{e.strerror or e} (is another server running? try --port)")
            self._ready.set()
            return
        self.port = ws_server.sockets[0].getsockname()[1]  # the real port if 0 was given
        self._ready.set()
        client = BotClient(bot("all"), hard_bot=bot("candidates"), name=self.bot_name)
        bot_task = asyncio.create_task(client.play(self.url, result=self.bot_live))
        finished = asyncio.create_task(self.server.done.wait())
        stopped = asyncio.create_task(self._stop.wait())
        await asyncio.wait({finished, stopped}, return_when=asyncio.FIRST_COMPLETED)
        if self.server.done.is_set():
            try:  # the bot reads "results" (or has already left), then returns
                self.bot_result = await asyncio.wait_for(bot_task, 5)
            except Exception:
                pass
            if self.linger:
                try:
                    await asyncio.wait_for(self._stop.wait(), self.linger)
                except asyncio.TimeoutError:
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
              intro: list[str], feedback=None, web: bool = False,
              show_bot: bool = False, title: str = "", page: dict | None = None) -> LiveRace | None:
    """Host the race, open the TUI (or the browser, with web) for `name`, and print both
    boards and the ranking after. In the browser the page shows `title` and `intro`, plus
    `page`'s extras (see LiveRace)."""
    if name == "bot":
        raise SystemExit("--name can't be 'bot' (that's the bot's name)")
    if web or show_bot:
        return _play_web(secret, name=name, players=players, host=host, port=port,
                         intro=intro, feedback=feedback, show_bot=show_bot,
                         page={"title": title, "intro": intro, **(page or {})})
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


def _play_web(secret: str, *, name: str, players: int, host: str, port: int,
              intro: list[str], feedback=None, show_bot: bool = False,
              page: dict | None = None) -> LiveRace | None:
    live = LiveRace(secret, players=players, host=host, port=port, feedback=feedback,
                    show_bot=show_bot, linger=3, page=page)
    try:
        live.start()
    except OSError as e:
        print(f"  {e}", file=sys.stderr)
        return None
    page = f"{live.web_url}/?name={quote(name)}"
    print(f"  race server running on {live.web_url}  ({players} players incl. the bot)")
    for line in intro:
        print(f"  {line}")
    print(f"\n  Play in your browser: {page}")
    print("  The bot's board is beside yours: " + ("shown live (--show-bot)." if show_bot
          else "it is revealed when the race ends."))
    if players > 2:
        print(f"  {players - 2} more player(s) must join before it starts: open {live.web_url}")
        if host in ("0.0.0.0", "::"):
            print(f"  or from another laptop: http://<this machine's IP>:{live.port}"
                  "  (ipconfig getifaddr en0)")
    print("  Waiting for the race to finish (Ctrl-C to stop)...")
    webbrowser.open(page)
    try:
        while not live.wait(timeout=0.5):
            pass
    except KeyboardInterrupt:
        live.stop()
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
    ap.add_argument("--web", action="store_true",
                    help="play in the browser at http://localhost:PORT instead of the terminal")
    ap.add_argument("--show-bot", action="store_true",
                    help="(browser) show the bot's board live; this gives away the secret")
    ap.add_argument("--name", default=default_name(), help="your name in the race")
    ap.add_argument("--players", type=int, default=2,
                    help="players including the bot (2 = you vs the bot)")
    ap.add_argument("--host", default="localhost",
                    help="0.0.0.0 lets other laptops on the network join")
    ap.add_argument("--port", type=int, default=8765)

