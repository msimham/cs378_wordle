"""Websocket server for Double Edge, a two-player Wordle mode (INTERFACES section 6)."""

import argparse
import asyncio
import contextlib
import json
import time
from pathlib import Path
from secrets import token_hex

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from game import rules
from game.duel import Duel, DuelError, Match

PAGE = Path(__file__).resolve().parent.parent / "demo" / "web" / "duel.html"
SECRET_SECONDS = 40
POLL = 0.05  # real seconds between timer checks; decisions use clock() only


class DuelServer:
    def __init__(self, seed, *, opponent="friend", bot_style="careful", games=4, max_guesses=7,
                 clock_seconds=120, bot_move_seconds=15, clock=time.monotonic, start_bot=None,
                 any_legal_secret=False, bot_names=()):
        if opponent not in ("friend", "bot"):
            raise ValueError("opponent must be 'friend' or 'bot'")
        self.seed = seed
        self.opponent = opponent
        self.bot_style = bot_style
        self.games = games
        self.max_guesses = max_guesses
        self.clock_seconds = clock_seconds
        self.bot_move_seconds = bot_move_seconds
        self.clock = clock
        self.start_bot = start_bot
        # A house rule for the showcase's demo 3 only: a secret may be any legal guess, not
        # just an answer (R1). Off everywhere else.
        self.any_legal_secret = any_legal_secret
        self.done = asyncio.Event()
        self.lock = asyncio.Lock()
        self.names = {}    # player_id -> name, in join order
        self.conns = {}    # player_id -> websocket
        # Names charged bot clocks (a fixed bot_move_seconds per move, R6). Never taken from a
        # client's join message: `bot_names` is for local code (tests, demos) that runs bots on
        # purpose, and the server-started bot's seat is recognised by `self.bot_token`.
        self.bot_names = set(bot_names)
        self.bot_token = None   # bot mode: secret in the URL the server hands its own bot
        self.bots = set()  # names
        self.next_id = 1   # never reused, even after a lobby leave
        self.match = None
        self.duel = None
        self.phase = "lobby"   # lobby | secrets | playing | over
        self.secrets = {}      # name -> word, this game's choices
        self.phase_t0 = 0.0    # clock() when the current phase began
        self.game_t0 = 0.0
        self.game_t = 0.0      # t at which the last game ended
        self.timer = None
        self.bot_task = None

    # ---- sending ----

    async def _send(self, ws, msg):
        await ws.send(json.dumps(msg))

    async def _fail(self, ws, reason):
        await self._send(ws, {"type": "error", "reason": reason})
        await ws.close()

    async def _broadcast(self, msg):
        for ws in list(self.conns.values()):  # copy: a disconnect can edit conns mid-loop
            try:
                await self._send(ws, msg)
            except ConnectionClosed:
                pass

    # ---- connections ----

    async def handler(self, ws):
        try:
            await self._run(ws)
        except ConnectionClosed:
            pass

    async def _run(self, ws):
        try:
            msg = json.loads(await ws.recv())
        except ValueError:
            msg = None
        if not (isinstance(msg, dict) and msg.get("type") == "join"
                and isinstance(msg.get("name"), str)):
            return await self._fail(ws, "expected join")
        async with self.lock:
            if self.phase != "lobby" or len(self.names) >= 2:
                return await self._fail(ws, "duel full")
            # In bot mode the second seat is the server-started bot's: only a connection that
            # carries its token may take it, and nobody else may take the name "bot".
            is_bot = (self.opponent == "bot" and self.bot_token is not None
                      and f"seat={self.bot_token}" in ws.request.path)
            if self.opponent == "bot":
                if not is_bot and self.names and self.bot_token is not None:
                    return await self._fail(ws, "duel full")  # the seat is held for the bot
                if not is_bot and msg["name"] == "bot":
                    return await self._fail(ws, "name taken")
            if msg["name"] in self.names.values():
                return await self._fail(ws, "name taken")
            pid = f"p{self.next_id}"
            self.next_id += 1
            self.names[pid] = msg["name"]
            self.conns[pid] = ws
            if is_bot or msg["name"] in self.bot_names:
                self.bots.add(msg["name"])
            if self.opponent == "bot" and self.bot_task is None:  # the first join is the human's
                start_bot = self.start_bot
                if start_bot is None:
                    from bot.duel_client import run_duel_bot as start_bot
                self.bot_token = token_hex(8)
                url = f"ws://localhost:{ws.local_address[1]}/?seat={self.bot_token}"
                self.bot_task = asyncio.create_task(
                    start_bot(url, name="bot", style=self.bot_style, seed=self.seed))
            await self._send(ws, {"type": "joined", "player_id": pid,
                                  "max_guesses": self.max_guesses,
                                  "clock_seconds": float(self.clock_seconds),
                                  "games": self.games, "opponent": self.opponent})
            if len(self.names) == 2:
                self.match = Match(list(self.names.values()), self.games)
                await self._begin_secrets()
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    msg = None
                async with self.lock:
                    await self._message(ws, pid, msg)
        finally:
            async with self.lock:
                await self._leave(pid)

    async def _message(self, ws, pid, msg):
        kind = msg.get("type") if isinstance(msg, dict) else None
        word = msg.get("word") if isinstance(msg, dict) else None
        if kind in ("secret", "guess", "swap") and isinstance(word, str):
            if kind == "secret":
                return await self._secret(ws, pid, word)
            return await self._move(ws, pid, kind, word)
        if kind == "smoke":
            return await self._move(ws, pid, kind, None)
        if kind == "probe" and isinstance(msg.get("letter"), str):
            return await self._move(ws, pid, kind, msg["letter"])
        await self._send(ws, {"type": "invalid", "reason": "unknown message type"})

    async def _leave(self, pid):
        if self.phase == "over":
            return
        name = self.names[pid]
        del self.conns[pid]
        if self.phase == "lobby":
            del self.names[pid]
            self.bots.discard(name)
            return
        await self._broadcast({"type": "left", "name": name})
        if self.phase == "playing":
            self.duel.drop(name, self.clock() - self.game_t0)
            await self._end_game()
        else:  # no game under way, so no forfeit to score; just end the match
            await self._close_all()

    # ---- a game ----

    async def _begin_secrets(self):
        self.phase = "secrets"
        self.secrets = {}
        self.phase_t0 = self.clock()
        game = len(self.match.duels) + 1
        await self._broadcast({"type": "choose_secret", "game": game,
                               "seconds_left": SECRET_SECONDS})
        if self.timer is None or self.timer.done():
            self.timer = asyncio.create_task(self._watch())

    async def _secret(self, ws, pid, word):
        if self.phase != "secrets":
            return await self._send(ws, {"type": "invalid", "reason": "not choosing a secret"})
        name = self.names[pid]
        if name in self.secrets:
            return await self._send(ws, {"type": "invalid", "reason": "secret already set"})
        word = rules.normalize(word)
        if word not in rules.ANSWERS and not (self.any_legal_secret
                                              and rules.check_guess(word, [], False) is None):
            return await self._send(ws, {"type": "invalid", "reason": "not an answer"})
        self.secrets[name] = word
        await self._send(ws, {"type": "secret_set", "word": word})
        if len(self.secrets) == 2:
            await self._start_game()

    async def _start_game(self):
        game = len(self.match.duels) + 1
        names = list(self.names.values())
        self.duel = self.match.new_game(
            {n: self.secrets[n] for n in names}, max_guesses=self.max_guesses,
            clock_seconds=self.clock_seconds, bots=self.bots,
            bot_move_seconds=self.bot_move_seconds)
        self.phase = "playing"
        self.game_t0 = self.clock()
        await self._broadcast({"type": "start", "game": game, "players": names,
                               "first": self.duel.to_move})
        await self._turn(0.0)

    async def _turn(self, t):
        await self._broadcast({"type": "turn", "to_move": self.duel.to_move,
                               "clocks": self.duel.clocks(t)})

    def _ws(self, name):
        return self.conns.get(next(p for p, n in self.names.items() if n == name))

    async def _to(self, name, msg):
        ws = self._ws(name)
        if ws is not None:
            with contextlib.suppress(ConnectionClosed):
                await self._send(ws, msg)

    async def _move(self, ws, pid, kind, arg):
        """A guess or a power-up from the player on `ws`."""
        if self.phase != "playing":
            return await self._send(ws, {"type": "invalid", "reason": "not your turn"})
        t = self.clock() - self.game_t0
        name = self.names[pid]
        try:
            turn_used = await getattr(self, f"_do_{kind}")(ws, name, arg, t)
        except DuelError as e:
            await self._send(ws, {"type": "invalid", "reason": str(e)})
            turn_used = False
        if self.duel.done(t):
            await self._end_game()
        elif turn_used:
            await self._turn(t)

    async def _do_guess(self, ws, name, word, t):
        result = self.duel.guess(name, word, t)
        if not result.legal:
            await self._send(ws, {"type": "invalid", "reason": result.reason})
            return False
        word = rules.normalize(word)
        counts = {n: self.duel.public_candidates(n) for n in self.names.values()}
        for viewer in self.names.values():  # a smoked pattern is hidden from the opponent only
            patterns = dict(result.patterns)
            if result.smoked and viewer != name:
                patterns[name] = None
            await self._to(viewer, {"type": "guessed", "by": name, "word": word,
                                    "patterns": patterns, "smoked": result.smoked,
                                    "public_candidates": counts})
        return True

    async def _do_smoke(self, ws, name, _, t):
        self.duel.smoke(name, t)
        await self._send(ws, {"type": "smoke_set"})  # the opponent learns it with the guess
        return False

    async def _do_probe(self, ws, name, letter, t):
        present = self.duel.probe(name, letter, t)
        letter = letter.strip().lower()
        await self._broadcast({"type": "probed", "by": name, "letter": letter})
        await self._send(ws, {"type": "probe_result", "letter": letter, "present": present})
        return True

    async def _do_swap(self, ws, name, word, t):
        reason = self.duel.swap(name, word, t)
        if reason is not None:
            await self._send(ws, {"type": "invalid", "reason": reason})
            return False
        self.secrets[name] = self.duel.secret(name)
        await self._send(ws, {"type": "secret_set", "word": self.secrets[name]})
        await self._broadcast({"type": "swapped", "by": name})
        return True

    async def _end_game(self):
        t = self.clock() - self.game_t0
        self.game_t = t
        duel = self.duel
        out = duel.outcome(t)
        await self._broadcast({
            "type": "game_over", "game": len(self.match.duels),
            "secrets": dict(self.secrets),
            "outcome": {"winner": out.winner, "reason": out.reason},
            "score": duel.score(t)})
        if len(self.match.duels) >= self.games or out.reason == "forfeit":
            await self._broadcast({"type": "results", "match": self.match.totals(t)})
            await self._close_all()
        else:
            await self._begin_secrets()

    async def _close_all(self):
        self.phase = "over"
        self.done.set()
        if self.timer is not None and self.timer is not asyncio.current_task():
            self.timer.cancel()
        for ws in list(self.conns.values()):
            await ws.close()

    async def _watch(self):
        """Secret-choice timeout and clock flag. Sleeps in real time, decides by clock()."""
        while self.phase != "over":
            await asyncio.sleep(POLL)
            async with self.lock:
                if self.phase == "secrets" and self.clock() - self.phase_t0 >= SECRET_SECONDS:
                    game = len(self.match.duels) + 1
                    for seat, name in enumerate(self.names.values()):
                        if name not in self.secrets:
                            # game 1 seat 0 gets pick_secret(seed); others a seed-derived variant
                            word = rules.pick_secret(self.seed + 2 * (game - 1) + seat)
                            self.secrets[name] = word
                            ws = self.conns[next(p for p, n in self.names.items() if n == name)]
                            with contextlib.suppress(ConnectionClosed):
                                await self._send(ws, {"type": "secret_set", "word": word})
                    await self._start_game()
                elif self.phase == "playing" and self.duel.done(self.clock() - self.game_t0):
                    await self._end_game()

    # ---- http and lifecycle ----

    def process_request(self, connection, request):
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        if request.path.split("?")[0] != "/duel":
            return None
        if not PAGE.exists():
            return connection.respond(404, "not found\n")
        body = PAGE.read_bytes()
        return Response(200, "OK", Headers([("Content-Type", "text/html; charset=utf-8"),
                                            ("Content-Length", str(len(body))),
                                            ("Cache-Control", "no-store")]), body)

    @contextlib.asynccontextmanager
    async def serving(self, host="localhost", port=0):
        async with serve(self.handler, host, port, process_request=self.process_request) as srv:
            url = f"ws://{host}:{srv.sockets[0].getsockname()[1]}"
            try:
                yield url
            finally:
                if self.bot_task is not None:
                    self.bot_task.cancel()
                    with contextlib.suppress(BaseException):
                        await self.bot_task
                if self.timer is not None:
                    self.timer.cancel()
                    with contextlib.suppress(BaseException):
                        await self.timer


async def _serve(args):
    server = DuelServer(args.seed, opponent=args.opponent, bot_style=args.bot_style,
                        games=args.games, max_guesses=args.max_guesses,
                        clock_seconds=args.clock, bot_move_seconds=args.bot_move_seconds)
    async with server.serving(args.host, args.port) as url:
        print(f"Double Edge on {url} (page: /duel)", flush=True)
        await server.done.wait()
        await asyncio.sleep(0.2)  # let the final messages flush


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--opponent", choices=["friend", "bot"], required=True)
    p.add_argument("--bot-style", choices=["plain", "careful"], default="careful")
    p.add_argument("--games", type=int, default=4)
    p.add_argument("--max-guesses", type=int, default=7)
    p.add_argument("--clock", type=float, default=120)
    p.add_argument("--bot-move-seconds", type=float, default=15)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8765)
    asyncio.run(_serve(p.parse_args()))


if __name__ == "__main__":
    main()
