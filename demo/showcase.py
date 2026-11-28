"""Watch demos 1-3 play themselves in the browser.

    python -m demo.showcase              # opens http://localhost:8765
    python -m demo.showcase --port 9000

The page at http://localhost:8765 has one button per demo. A click starts that demo's real
race (the race server and the bot, as in `python -m demo.race --web`) on a free port and
opens the usual race page. The page plays your side by itself: it types a scripted list
of guesses one letter at a time, so you can watch the whole demo without typing.
Only one race runs at a time; starting a demo stops the one before it.
"""

from __future__ import annotations

import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from demo import cannot_handle, catch_bug, race
from demo.common import bot
from demo.live import LiveRace
from game import rules

HUB_PAGE = Path(__file__).resolve().parent / "web" / "showcase.html"
NAME = "you"


def configs() -> dict[int, dict]:
    """Each demo's live race: secret, feedback, what the page shows, and the guesses played."""
    return {1: race.live_config(rules.pick_secret(1124)),
            2: catch_bug.live_config(),
            3: cannot_handle.live_config()}


class Showcase:
    """Starts one demo race at a time, each on a fresh port, for the hub page's buttons."""

    def __init__(self, host: str = "localhost", port: int = 8765) -> None:
        self.host, self.port = host, port
        self.configs = configs()
        self.current: LiveRace | None = None
        self._lock = threading.Lock()
        self.http: ThreadingHTTPServer | None = None

    @property
    def url(self) -> str:
        return f"http://localhost:{self.port}"

    def start_demo(self, n: int) -> LiveRace:
        cfg = self.configs[n]
        with self._lock:
            if self.current is not None:
                self.current.stop()  # also puts game.rules.feedback back after demo 2
            page = {"title": cfg["title"], "intro": cfg["intro"], **cfg["page"],
                    "autoplay": cfg["autoplay"], "hub": self.url, "demo": n}
            # linger: keep serving the bot's board after the race, for the end-of-race reveal
            live = LiveRace(cfg["secret"], host=self.host, port=0, feedback=cfg["feedback"],
                            linger=600, page=page,
                            show_bot=True)  # nobody competes here, so the bot's board is live
            live.start()
            self.current = live
            return live

    def serve(self) -> None:
        bot("all"), bot("candidates")  # build the table once, before the first click
        showcase = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if path in ("/", "/index.html"):
                    return self._send(200, HUB_PAGE.read_bytes(), "text/html; charset=utf-8")
                if path == "/demos.json":  # the guesses each demo plays, for the buttons
                    body = {n: c["autoplay"] for n, c in showcase.configs.items()}
                    return self._send(200, json.dumps(body).encode(), "application/json")
                if path.startswith("/start/") and path[7:] in ("1", "2", "3"):
                    try:
                        live = showcase.start_demo(int(path[7:]))
                    except OSError as e:
                        return self._send(500, json.dumps({"error": str(e)}).encode(),
                                          "application/json")
                    url = f"http://localhost:{live.port}/?name={NAME}&auto=1"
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
    print(f"  Demo showcase on {show.url}: click a demo to watch it play itself.")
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
