"""Double Edge demo: two secret words, one shared list of guesses, every guess cuts both ways.

    python -m demo.duel                  # play the bot in your browser
    python -m demo.duel --web            # the same
    python -m demo.duel --scripted       # no browser: two bots play a match and it prints
    python -m demo.duel --example        # no browser: the worked CRANE / WHELP game

--scripted and --example use the game's rules core (game/duel.py), or the bot side's own
copy of the rules (checks/ref_duel.py) if it is missing, and say which one they used. --web
starts game/duel_server.py in bot mode and opens its page.
The landing page `python -m demo.showcase` also has Double Edge buttons (bot or friend).
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import socket
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass, field

from bot.duel import STYLES
from bot.factory import BotSpec, make_bot
from demo.common import banner, row, words_and_table

MAX_GUESSES = 7
CLOCK = 120.0
BOT_MOVE_SECONDS = 15.0  # the spec default: 7 moves x 15 s fits in 120 s

# The worked example (design §I.1, tests/fixtures/duel_example.jsonl): two people. You
# hide CRANE and move first, Rival hides WHELP. Times are seconds since the start.
EXAMPLE = {"secrets": {"you": "crane", "rival": "whelp"}, "first": "you",
           "guesses": ["moist", "slate", "dough", "pinch", "whelp"],
           "times": [10.0, 25.0, 40.0, 60.0, 72.0]}


# ------------------------------------------------------------------ the referee


class Referee:
    """The rules for one game: Tony's `game.duel.Duel` if it is merged, else the reference.

    A bot is charged BOT_MOVE_SECONDS per move whatever the time; a person is charged the
    time since their turn began. `t` is seconds since the start of the game.
    """

    def __init__(self, secrets: dict[str, str], first: str, bots: tuple[str, ...]) -> None:
        self.players = list(secrets)
        self.t = 0.0
        if importlib.util.find_spec("game.duel") is not None:
            duel = importlib.import_module("game.duel")
            self.source = "the game's rules (game/duel.py)"
            self._duel = duel.Duel(dict(secrets), first, max_guesses=MAX_GUESSES,
                                   clock_seconds=CLOCK, bots=bots,
                                   bot_move_seconds=BOT_MOVE_SECONDS)
            self._ref = None
        else:
            from checks.ref_duel import DuelSpec, RefDuel

            words, table = words_and_table()
            self.source = ("the bot side's copy of the rules (checks/ref_duel.py), "
                           "because game/duel.py isn't merged yet")
            spec = DuelSpec(dict(secrets), first, MAX_GUESSES, CLOCK, bots, BOT_MOVE_SECONDS)
            self._ref = RefDuel(spec, words, table.matrix)
            self._duel = None

    @property
    def to_move(self) -> str:
        return self._ref.to_move if self._ref else self._duel.to_move

    def smoke(self, player: str, t: float) -> None:
        """R7 Smoke (only with the game's rules; the reference has no power-ups here)."""
        if self._ref:
            raise RuntimeError("Smoke needs game/duel.py")
        self._duel.smoke(player, t)

    def guess(self, player: str, word: str, t: float) -> dict[str, int]:
        self.t = t
        if self._ref:
            from checks.ref_duel import Attempt

            step = self._ref.attempt(Attempt(player, word, t))
            if step.kind != "guess":
                raise RuntimeError(f"{player}'s guess {word!r} was not accepted ({step.kind})")
            return step.patterns
        r = self._duel.guess(player, word, t)
        if not r.legal:
            raise RuntimeError(f"{player}'s guess {word!r} was rejected: {r.reason}")
        return dict(r.patterns)

    def done(self) -> bool:
        return self._ref.over if self._ref else self._duel.done(self.t)

    def public_candidates(self, owner: str) -> int:
        return (self._ref or self._duel).public_candidates(owner)

    def outcome(self) -> tuple[str | None, str]:
        if self._ref:
            return self._ref.winner, self._ref.reason
        o = self._duel.outcome(self.t)
        return o.winner, o.reason

    def score(self) -> dict[str, dict[str, int]]:
        return self._ref.score() if self._ref else self._duel.score(self.t)


# ------------------------------------------------------------------ playing and printing


@dataclass
class Move:
    by: str
    word: str
    patterns: dict[str, int]  # secret owner -> colors on that word
    left: dict[str, int]  # secret owner -> answers still possible after this guess
    smoked: bool = False  # the colors on the guesser's own word were hidden from the other


@dataclass
class GameLog:
    secrets: dict[str, str]
    first: str
    source: str = ""
    moves: list[Move] = field(default_factory=list)
    winner: str | None = None
    reason: str = ""
    score: dict[str, dict[str, int]] = field(default_factory=dict)


def play_game(secrets: dict[str, str], first: str, choose, *, bots=None,
              times=None) -> GameLog:
    """Play one game. `choose(player, history)` returns that player's next word, or
    (word, smoke) to Smoke first. history is that player's view: (word, colors on my word as
    the other player saw them, colors on theirs as shown; None if smoked).
    By default both players are bots and move n happens at t = n seconds."""
    ref = Referee(secrets, first, bots=tuple(secrets) if bots is None else tuple(bots))
    log = GameLog(dict(secrets), first, ref.source)
    times = iter(times) if times is not None else (float(n) for n in range(1, 10_000))
    while not ref.done():
        p = ref.to_move
        o = next(q for q in secrets if q != p)
        history = [(m.word, None if m.smoked and m.by == p else m.patterns[p],
                    None if m.smoked and m.by == o else m.patterns[o]) for m in log.moves]
        choice = choose(p, history)
        word, smoke = choice if isinstance(choice, tuple) else (choice, False)
        t = next(times)
        if smoke:
            ref.smoke(p, t)
        pats = ref.guess(p, word, t)
        log.moves.append(Move(p, word, pats, {q: ref.public_candidates(q) for q in secrets},
                              smoked=smoke))
    log.winner, log.reason = ref.outcome()
    log.score = ref.score()
    return log


REASON_TEXT = {
    "solved": "guessed the other word",
    "defended": "both used all 7 guesses; more answers still fit the winner's word",
    "draw": "both used all 7 guesses and the same number of answers fit each word",
    "flag": "the other player ran out of time",
    "forfeit": "the other player left",
}


def print_game(log: GameLog, title: str) -> None:
    a, b = list(log.secrets)
    print(f"\n  {title}")
    print(f"  Secret words: {a} = {log.secrets[a].upper()}, {b} = "
          f"{log.secrets[b].upper()}. First move: {log.first}.")
    print("  Each guess is colored on both words. 'left' = answers that still fit the colors"
          " seen so far.\n")
    head_a = f"on {log.secrets[a].upper()} ({a})"
    head_b = f"on {log.secrets[b].upper()} ({b})"
    print(f"  {'turn':<5}{'who':<9}{head_a:<22}{head_b:<22}left: {a} / {b}")
    for i, m in enumerate(log.moves, 1):
        print(f"  {i:<5}{m.by:<9}{row(m.word, m.patterns[a]):<20}  "
              f"{row(m.word, m.patterns[b]):<20}  {m.left[a]:>5} / {m.left[b]}"
              + (f"   smoked: {m.by}'s colors hidden from the other" if m.smoked else ""))
    if log.winner is None:
        print(f"\n  Result: a draw ({REASON_TEXT[log.reason]}).")
    else:
        print(f"\n  Winner: {log.winner} ({REASON_TEXT[log.reason]}).")
    print("  Score:  " + "   ".join(
        f"{p} {s['total']} (win {s['win']}, speed {s['speed']}, clock {s['clock']}, "
        f"cover {s['cover']})" for p, s in log.score.items()))
    print(f"  Rules used: {log.source}.")


def run_example() -> GameLog:
    guesses = iter(EXAMPLE["guesses"])
    return play_game(EXAMPLE["secrets"], EXAMPLE["first"], lambda p, h: next(guesses),
                     bots=(), times=EXAMPLE["times"])


def run_match(style_a: str, style_b: str, games: int = 2, seed: int = 0,
              power_ups: bool = True) -> list[GameLog]:
    """Two bots play `games` games; who moves first alternates. Same seed, same match.
    With power_ups, a careful bot may Smoke once per game (DuelBot.next_action)."""
    name_a, name_b = (style_a, style_b) if style_a != style_b else (f"{style_a}-1",
                                                                     f"{style_b}-2")
    # The bot people play (DECISIONS.md D7): a person's vocabulary, not the answer list.
    def spec(style):
        return BotSpec(kind="duel", leak_weight=STYLES[style], vocab="scowl60", pool="vocab")

    bots = {name_a: make_bot(spec(style_a)), name_b: make_bot(spec(style_b))}
    logs = []
    for g in range(games):
        secrets = {name_a: bots[name_a].choose_secret(seed * 1000 + 2 * g),
                   name_b: bots[name_b].choose_secret(seed * 1000 + 2 * g + 1)}
        first = name_a if g % 2 == 0 else name_b
        used: set[str] = set()

        def choose(p, h, secrets=secrets, used=used):
            if not power_ups:
                return bots[p].next_move(secrets[p], h)
            word, smoke = bots[p].next_action(secrets[p], h, p not in used)
            if smoke:
                used.add(p)
            return word, smoke

        logs.append(play_game(secrets, first, choose))
    return logs


# ------------------------------------------------------------------ --web


def server_available() -> bool:
    return importlib.util.find_spec("game.duel_server") is not None


def start_web(*, seed: int, style: str, games: int, host: str, port: int,
              timeout: float = 30.0) -> tuple[subprocess.Popen, str]:
    """Start `python -m game.duel_server` in bot mode; return it once its port is open."""
    cmd = [sys.executable, "-m", "game.duel_server", "--seed", str(seed), "--opponent", "bot",
           "--bot-style", style, "--games", str(games), "--host", host, "--port", str(port)]
    proc = subprocess.Popen(cmd)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the duel server stopped (exit code {proc.returncode})")
        try:
            with socket.create_connection(("localhost", port), timeout=0.5):
                return proc, f"http://localhost:{port}/duel"
        except OSError:
            time.sleep(0.2)
    proc.terminate()
    raise RuntimeError(f"the duel server didn't open port {port} within {timeout:.0f} s")


def run_web(args) -> int:
    if not server_available():
        print("  The browser game needs the duel server (game/duel_server.py), which is Tony's\n"
              "  half and isn't merged yet. Until then, try:\n"
              "    python -m demo.duel --scripted    two bots play a match\n"
              "    python -m demo.duel --example     the worked CRANE / WHELP game")
        return 2
    proc, url = start_web(seed=args.seed, style=args.style, games=args.games,
                          host=args.host, port=args.port)
    print(f"  Duel server running. Open {url}")
    if args.host == "0.0.0.0":
        print(f"  (others on your network: http://<this laptop's IP>:{args.port}/duel)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        proc.wait()
        return 0


# ------------------------------------------------------------------ main


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m demo.duel", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--web", action="store_true",
                      help="play the bot in the browser (the default)")
    mode.add_argument("--scripted", action="store_true",
                      help="no browser: two bots play a match and it prints")
    mode.add_argument("--example", action="store_true",
                      help="no browser: the worked CRANE / WHELP game from the design")
    ap.add_argument("--style", choices=sorted(STYLES), default="careful",
                    help="--web: the bot you play")
    ap.add_argument("--styles", nargs=2, choices=sorted(STYLES), default=["plain", "careful"],
                    metavar=("A", "B"), help="--scripted: the two bots (default plain careful)")
    ap.add_argument("--games", type=int, default=2)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--host", default="localhost",
                    help="--web: 0.0.0.0 lets other laptops on the network join")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true",
                    help="--web: start the server but don't open a browser")
    args = ap.parse_args(argv)

    if args.example:
        banner("DOUBLE EDGE: the worked example (design §I.1)")
        print_game(run_example(), "You hunt WHELP while Rival hunts CRANE.")
        print("\n  PINCH found CRANE for Rival, but it also gave away WHELP, and you moved"
              " first.")
        return 0
    if args.scripted:
        a, b = args.styles
        banner(f"DOUBLE EDGE: {a} bot vs {b} bot, {args.games} game(s)")
        print("  plain plays like a normal Wordle solver. careful also avoids guesses that"
              " give\n  away its own word.")
        logs = run_match(a, b, games=args.games, seed=args.seed)
        for i, log in enumerate(logs, 1):
            print_game(log, f"Game {i}")
        totals = {p: sum(log.score[p]["total"] for log in logs) for p in logs[0].score}
        print("\n  Match total: " + ", ".join(f"{p} {n}" for p, n in totals.items()))
        return 0
    banner("DOUBLE EDGE: you vs the bot, in the browser")
    return run_web(args)


if __name__ == "__main__":
    raise SystemExit(main())
