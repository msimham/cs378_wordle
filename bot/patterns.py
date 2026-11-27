"""The pattern table: feedback(guess, answer) for every guess-answer pair, precomputed.

Table format (the only definition of it):
    matrix[r, c] = feedback(guesses[r], answers[c])   rows/cols in WordLists' alphabetical order
    pattern = sum(color_i * 3**(4 - i)), gray=0 yellow=1 green=2, position 0 most significant
    greens first, then yellows from the answer's unmatched letters, left to right
    dtype uint8, shape (len(guesses), len(answers)), values 0..242, 242 = solved

`feedback_b` and `compute_patterns` are B's independent implementations of the rules (the
proposal's "second feedback function"); checks/allpairs.py compares them with A's feedback.

`PatternTable.load` never returns an unvalidated table: a missing, stale, partly written or
corrupt cache file is rebuilt. The only error it raises is TableError, which means the builder
itself is wrong.

    python -m bot.patterns build     build (or validate) the cache for the committed word lists
    python -m bot.patterns clean     delete cache files for other fingerprints
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from bot.wordlists import WordLists

log = logging.getLogger(__name__)

FORMAT_VERSION = 1
ENCODING = "base3,gray0,yellow1,green2,pos0-most-significant"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache"

#: Guesses with repeated letters whose full rows are probed on every load.
PROBE_WORDS = ("speed", "eerie", "llama", "mamma", "geese")
PROBE_RANDOM_PAIRS = 2000
PROBE_SEED = 20261127


class TableError(RuntimeError):
    """The table builder produced a table that fails validation: a bug in this module."""


# --------------------------------------------------------------------------- rules


def feedback_b(guess: str, answer: str) -> int:
    """Scalar feedback, written from the rules text. The readable spec for compute_patterns."""
    colors = [0, 0, 0, 0, 0]
    unmatched: Counter[str] = Counter()
    for i in range(5):
        if guess[i] == answer[i]:
            colors[i] = 2
        else:
            unmatched[answer[i]] += 1
    for i in range(5):
        if colors[i] == 0 and unmatched[guess[i]] > 0:
            colors[i] = 1
            unmatched[guess[i]] -= 1
    return sum(c * 3 ** (4 - i) for i, c in enumerate(colors))


def decode(pattern: int) -> str:
    """242 -> 'GGGGG', 0 -> '-----'; for readable error messages."""
    out = []
    for i in range(5):
        out.append("-YG"[(pattern // 3 ** (4 - i)) % 3])
    return "".join(out)


def encode_words(words: tuple[str, ...]) -> NDArray[np.uint8]:
    """(N, 5) array of letter codes 0..25."""
    buf = np.frombuffer("".join(words).encode("ascii"), dtype=np.uint8)
    return (buf.reshape(len(words), 5) - ord("a")).astype(np.uint8)


def compute_patterns(
    guess_codes: NDArray[np.uint8], answer_codes: NDArray[np.uint8], chunk: int = 512
) -> NDArray[np.uint8]:
    """Vectorized feedback for every (guess, answer) pair. Returns (G, A) uint8."""
    n_g, n_a = len(guess_codes), len(answer_codes)
    out = np.empty((n_g, n_a), dtype=np.uint8)
    a = answer_codes[None, :, :]  # (1, A, 5)
    for start in range(0, n_g, chunk):
        g = guess_codes[start : start + chunk, None, :]  # (k, 1, 5)
        k = g.shape[0]
        green = g == a  # (k, A, 5)
        not_green = ~green
        yellow = np.zeros((k, n_a, 5), dtype=bool)
        for i in range(5):
            gi = g[:, :, i]  # (k, 1)
            # how many of the answer's letters equal guess[i] and are not already green
            avail = np.zeros((k, n_a), dtype=np.int8)
            for j in range(5):
                avail += (a[:, :, j] == gi) & not_green[:, :, j]
            # how many earlier positions of the guess, same letter, already took a yellow
            used = np.zeros((k, n_a), dtype=np.int8)
            for m in range(i):
                used += (g[:, :, m] == gi) & yellow[:, :, m]
            yellow[:, :, i] = not_green[:, :, i] & (avail > used)
        pattern = np.zeros((k, n_a), dtype=np.int16)  # int16: never overflow before the cast
        for i in range(5):
            color = green[:, :, i].astype(np.int16) * 2 + yellow[:, :, i]
            pattern += color * (3 ** (4 - i))
        out[start : start + k] = pattern.astype(np.uint8)
    return out


# --------------------------------------------------------------------------- table


def _builder_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def table_fingerprint(words: WordLists) -> str:
    h = hashlib.sha256()
    for part in (str(FORMAT_VERSION), ENCODING, words.fingerprint(), _builder_sha256()):
        h.update(part.encode())
        h.update(b"\x00")
    return h.hexdigest()


def _matrix_sha256(matrix: NDArray[np.uint8]) -> str:
    return hashlib.sha256(memoryview(np.ascontiguousarray(matrix)).cast("B")).hexdigest()


def _probe_pairs(words: WordLists) -> list[tuple[int, int]]:
    """Fixed probe set: the diagonal, repeated-letter rows, and seeded random pairs."""
    n_g, n_a = len(words.guesses), len(words.answers)
    pairs = [(int(words.answer_rows[c]), c) for c in range(n_a)]
    for w in PROBE_WORDS:
        if w in words._row:
            r = words.row_of(w)
            pairs.extend((r, c) for c in range(n_a))
    rng = random.Random(PROBE_SEED)
    pairs.extend((rng.randrange(n_g), rng.randrange(n_a)) for _ in range(PROBE_RANDOM_PAIRS))
    return pairs


def _problems(matrix: NDArray[np.uint8], words: WordLists) -> list[str]:
    """Everything wrong with a candidate matrix; empty list means valid."""
    expected = (len(words.guesses), len(words.answers))
    if matrix.dtype != np.uint8:
        return [f"dtype {matrix.dtype}, expected uint8"]
    if matrix.shape != expected:
        return [f"shape {matrix.shape}, expected {expected}"]
    if not matrix.flags.c_contiguous:
        return ["matrix is not C-contiguous"]
    bad = []
    for r, c in _probe_pairs(words):
        got, want = int(matrix[r, c]), feedback_b(words.guesses[r], words.answers[c])
        if got != want:
            bad.append(
                f"{words.guesses[r]} vs {words.answers[c]}: table {decode(got)} ({got}), "
                f"rules {decode(want)} ({want})"
            )
            if len(bad) >= 10:
                break
    return bad


def _atomic_write(path: Path, write) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            write(f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class PatternTable:
    matrix: NDArray[np.uint8]

    @classmethod
    def build(cls, words: WordLists) -> PatternTable:
        """Build in memory and validate. Raises TableError if the builder is wrong."""
        matrix = compute_patterns(encode_words(words.guesses), encode_words(words.answers))
        problems = _problems(matrix, words)
        if problems:
            raise TableError("freshly built table fails validation:\n  " + "\n  ".join(problems))
        matrix.flags.writeable = False
        return cls(matrix)

    @classmethod
    def load(cls, words: WordLists, cache_dir: Path = DEFAULT_CACHE_DIR) -> PatternTable:
        """Load the cached table if it validates; otherwise rebuild (and cache if possible)."""
        fp = table_fingerprint(words)
        npy = cache_dir / f"patterns-{fp[:16]}.npy"
        manifest = cache_dir / f"patterns-{fp[:16]}.json"

        reason = cls._try_cached(npy, manifest, fp, words)
        if isinstance(reason, PatternTable):
            return reason
        log.info("building pattern table (%s)", reason)

        table = cls.build(words)
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write(npy, lambda f: np.save(f, table.matrix, allow_pickle=False))
            meta = {
                "format_version": FORMAT_VERSION,
                "encoding": ENCODING,
                "dtype": "uint8",
                "shape": list(table.matrix.shape),
                "fingerprint": fp,
                "wordlists_fingerprint": words.fingerprint(),
                "builder_sha256": _builder_sha256(),
                "matrix_sha256": _matrix_sha256(table.matrix),
            }
            data = (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode()
            _atomic_write(manifest, lambda f: f.write(data))  # written last: "complete" marker
        except OSError as e:
            log.warning("could not cache pattern table in %s (%s); using it from memory", cache_dir, e)
        return table

    @classmethod
    def _try_cached(
        cls, npy: Path, manifest: Path, fp: str, words: WordLists
    ) -> PatternTable | str:
        """The validated cached table, or a string saying why it can't be used."""
        try:
            meta = json.loads(manifest.read_text())
        except (OSError, ValueError):
            return "no complete cache"
        expected = {
            "format_version": FORMAT_VERSION,
            "encoding": ENCODING,
            "dtype": "uint8",
            "shape": [len(words.guesses), len(words.answers)],
            "fingerprint": fp,
        }
        if not isinstance(meta, dict) or any(meta.get(k) != v for k, v in expected.items()):
            return "manifest does not match"
        try:
            matrix = np.load(npy, mmap_mode="r", allow_pickle=False)
        except (OSError, ValueError) as e:
            return f"unreadable cache file ({e})"
        if _matrix_sha256(matrix) != meta.get("matrix_sha256"):
            return "cache file checksum mismatch"
        problems = _problems(matrix, words)
        if problems:
            return "cache file fails probes: " + problems[0]
        return cls(matrix)


def clean(words: WordLists, cache_dir: Path = DEFAULT_CACHE_DIR) -> list[Path]:
    """Remove cache files whose fingerprint is not the current one."""
    keep = f"patterns-{table_fingerprint(words)[:16]}"
    removed = []
    for p in sorted(cache_dir.glob("patterns-*")):
        if not p.name.startswith(keep):
            p.unlink()
            removed.append(p)
    return removed


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cmd = argv[0] if argv else "build"
    words = WordLists.load()
    if cmd == "build":
        table = PatternTable.load(words)
        print(f"pattern table ok: shape {table.matrix.shape}, fingerprint {table_fingerprint(words)[:16]}")
        return 0
    if cmd == "clean":
        for p in clean(words):
            print(f"removed {p}")
        return 0
    print("usage: python -m bot.patterns [build|clean]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
