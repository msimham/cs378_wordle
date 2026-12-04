"""The landing page: three Double Edge demos that play themselves, and Double Edge to play.

    python -m demo.showcase              # opens http://localhost:8765
    python -m demo.showcase --port 9000
    python -m demo.showcase --host 0.0.0.0   # a friend on the same network can join a duel

Everything on the page is Double Edge, run on Tony's real duel server (game/duel_server.py)
on a free port, with the real DuelBot. Only one runs at a time; starting one stops the last.

- Demos 1-3 (/duel/demo/N): one game against the bot. The duel page (?auto=1&demo=N) plays
  your side slowly, uses Smoke, Probe and Swap where they help, and captions what happens.
  1: a whole game. 2: the server colors with an injected bug, and the page's check catches
  it. 3: you hide QAJAQ (allowed for this demo only), which the bot can't handle.
- Play vs bot / Play vs friend (/duel/bot, /duel/friend): a 2-game match you play.

The Wordle Race demos are still there from the command line (python -m demo.race, ...).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from demo.catch_bug import buggy_feedback
from game import rules

HUB_PAGE = Path(__file__).resolve().parent / "web" / "showcase.html"
DUEL_GAMES = 2  # a short match: each player moves first once
# The self-playing demos: one game each, with the bot's secret fixed by `seed`.
DEMOS = {1: {"seed": 0},
         2: {"seed": 0, "feedback": buggy_feedback},   # the server colors with the bug
         3: {"seed": 0, "any_legal_secret": True}}     # you may hide QAJAQ


class LiveDuel:
    """game.duel_server.DuelServer on its own thread and event loop, until the match ends
    or stop() is called."""

    def __init__(self, opponent: str, *, seed: int = 0, host: str = "localhost",
                 games: int = DUEL_GAMES, feedback=None, any_legal_secret: bool = False) -> None:
        from game.duel_server import DuelServer

        self.server = DuelServer(seed, opponent=opponent, bot_style="careful", games=games,
                                 any_legal_secret=any_legal_secret)
        self.feedback = feedback  # replaces game.rules.feedback while it runs (demo 2's bug)
        self.host = host
        self.port = 0
        self._ready = threading.Event()
        self._stop: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=lambda: asyncio.run(self._run()), daemon=True)

    async def _run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        real = rules.feedback
        if self.feedback is not None:
            rules.feedback = self.feedback  # the server (game/duel.py) colors with it
        try:
            async with self.server.serving(self.host, 0) as url:
                self.port = int(url.rsplit(":", 1)[1])
                self._ready.set()
                await self._stop.wait()  # after the match too, so the end screen stays up
        except Exception as e:  # surfaced by start()
            self._error = e
            self._ready.set()
        finally:
            rules.feedback = real

    def start(self, timeout: float = 30.0) -> None:
        self._thread.start()
        if not self._ready.wait(timeout) or self._error is not None:
            raise OSError(f"the duel server didn't start: {self._error or 'timed out'}")

    def stop(self) -> None:
        if self._loop is not None and self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._stop.set)
        self._thread.join(timeout=5)


class Showcase:
    """Starts one duel at a time, each on a fresh port, for the hub page's buttons."""

    def __init__(self, host: str = "localhost", port: int = 8765) -> None:
        self.host, self.port = host, port
        self.current: LiveDuel | None = None
        self._lock = threading.Lock()
        self.http: ThreadingHTTPServer | None = None

    @property
    def url(self) -> str:
        return f"http://localhost:{self.port}"

    def start_duel(self, opponent: str, games: int = DUEL_GAMES, **options) -> LiveDuel:
        with self._lock:
            cur = self.current
            if (opponent == "friend" and cur is not None and cur.server.opponent == "friend"
                    and cur.server.phase == "lobby" and len(cur.server.names) < 2):
                return cur  # a friend game still waiting for its second player: join it
            if self.current is not None:
                self.current.stop()  # also puts game.rules.feedback back after demo 2
            live = LiveDuel(opponent, host=self.host, games=games, **options)
            live.start()
            self.current = live
            return live

    def serve(self) -> None:
        from bot.duel_client import _build

        # build and warm up the careful bot in the background, so the first click is quick
        threading.Thread(target=_build, args=("careful",), daemon=True).start()
        showcase = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if path in ("/", "/index.html"):
                    return self._send(200, HUB_PAGE.read_bytes(), "text/html; charset=utf-8")
                demo = path[len("/duel/demo/"):] if path.startswith("/duel/demo/") else None
                if path in ("/duel/bot", "/duel/friend") or demo in ("1", "2", "3"):
                    # a demo: one game against the bot; the page plays itself (?auto=1&demo=N)
                    try:
                        live = (showcase.start_duel("bot", games=1, **DEMOS[int(demo)]) if demo
                                else showcase.start_duel(path[6:]))
                    except OSError as e:
                        return self._send(500, json.dumps({"error": str(e)}).encode(),
                                          "application/json")
                    host = self.headers.get("Host", "localhost").rsplit(":", 1)[0]
                    url = (f"http://{host}:{live.port}/duel?hub={showcase.url}"
                           + (f"&auto=1&demo={demo}" if demo else ""))
                    if "go=1" in self.path.partition("?")[2]:
                        # a plain link (the duel page's end-of-demo buttons): go straight there
                        self.send_response(302)
                        self.send_header("Location", url)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    return self._send(200, json.dumps({"url": url}).encode(), "application/json")
                self._send(404, b"not found\n", "text/plain")

            def _send(self, code, body, ctype):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):  # keep the terminal quiet
                pass

        self.http = ThreadingHTTPServer((self.host, self.port), Handler)
        self.port = self.http.server_address[1]  # the real port if 0 was given

    def close(self) -> None:
        if self.current is not None:
            self.current.stop()
        if self.http is not None:
            self.http.server_close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m demo.showcase")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser")
    args = ap.parse_args(argv)
    show = Showcase(args.host, args.port)
    try:
        show.serve()
    except OSError as e:
        raise SystemExit(f"could not start on port {args.port}: {e.strerror or e} (try --port)")
    print(f"  Double Edge on {show.url}: click a demo to watch it play itself,")
    print("  or Play vs bot / Play vs friend.")
    print("  Ctrl-C to stop.")
    if not args.no_browser:
        webbrowser.open(show.url)
    try:
        show.http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        show.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
