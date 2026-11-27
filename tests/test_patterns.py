"""Table builder correctness and PatternTable.load robustness (design §4.2)."""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from bot import patterns
from bot.patterns import (
    PatternTable,
    TableError,
    compute_patterns,
    decode,
    encode_words,
    feedback_b,
)
from bot.wordlists import WordLists
from tests.conftest import ROOT

TINY_ANSWERS = ["speed", "eerie", "geese", "llama", "mamma", "abbey", "kebab", "crane", "watch"]
TINY_GUESSES = ["aaaaa", "eeeee", "soare", "salet", "lemma"]


@pytest.fixture
def tw() -> WordLists:
    return WordLists.from_words(TINY_ANSWERS, TINY_GUESSES)


def test_whole_tiny_table_matches_scalar(tw):
    m = compute_patterns(encode_words(tw.guesses), encode_words(tw.answers))
    for r, g in enumerate(tw.guesses):
        for c, a in enumerate(tw.answers):
            assert m[r, c] == feedback_b(g, a), (g, a)


@pytest.mark.parametrize("chunk", [1, 7, 512])
def test_chunk_size_does_not_matter(tw, chunk):
    ref = compute_patterns(encode_words(tw.guesses), encode_words(tw.answers), chunk=512)
    got = compute_patterns(encode_words(tw.guesses), encode_words(tw.answers), chunk=chunk)
    assert np.array_equal(ref, got)


def test_real_table_matches_scalar_on_sample(words, table):
    m = table.matrix
    assert m.dtype == np.uint8 and m.shape == (12972, 2315) and int(m.max()) <= 242
    assert np.all(m[words.answer_rows, np.arange(2315)] == 242)
    rng = random.Random(1234)
    for _ in range(20_000):
        r, c = rng.randrange(12972), rng.randrange(2315)
        assert m[r, c] == feedback_b(words.guesses[r], words.answers[c])
    for w in ("speed", "eerie", "llama", "mamma", "geese"):
        r = words.row_of(w)
        assert [int(x) for x in m[r]] == [feedback_b(w, a) for a in words.answers]


def test_table_is_read_only(table):
    with pytest.raises(ValueError):
        table.matrix[0, 0] = 0


def test_decode():
    assert decode(242) == "GGGGG" and decode(0) == "-----" and decode(81) == "Y----"


# ------------------------------------------------------------------ load robustness


def _files(cache: Path):
    npy = sorted(cache.glob("patterns-*.npy"))
    js = sorted(cache.glob("patterns-*.json"))
    return npy, js


def _expected(tw):
    return compute_patterns(encode_words(tw.guesses), encode_words(tw.answers))


def _no_rebuild(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("table was rebuilt")

    monkeypatch.setattr(patterns, "compute_patterns", boom)


def test_first_load_builds_and_caches(tw, tmp_path):
    t = PatternTable.load(tw, tmp_path)
    assert np.array_equal(t.matrix, _expected(tw))
    npy, js = _files(tmp_path)
    assert len(npy) == 1 and len(js) == 1
    meta = json.loads(js[0].read_text())
    assert meta["shape"] == [len(tw.guesses), len(tw.answers)] and meta["dtype"] == "uint8"


def test_second_load_uses_cache(tw, tmp_path, monkeypatch):
    PatternTable.load(tw, tmp_path)
    _no_rebuild(monkeypatch)
    assert np.array_equal(PatternTable.load(tw, tmp_path).matrix, _expected(tw))


@pytest.mark.parametrize(
    "damage",
    ["missing_manifest", "missing_npy", "truncated", "flipped_byte", "bad_manifest_shape",
     "garbage_manifest"],
)
def test_damaged_cache_is_rebuilt(tw, tmp_path, damage):
    PatternTable.load(tw, tmp_path)
    (npy,), (js,) = _files(tmp_path)
    if damage == "missing_manifest":
        js.unlink()
    elif damage == "missing_npy":
        npy.unlink()
    elif damage == "truncated":
        npy.write_bytes(npy.read_bytes()[:-10])
    elif damage == "flipped_byte":
        b = bytearray(npy.read_bytes())
        b[-1] ^= 0xFF
        npy.write_bytes(bytes(b))
    elif damage == "bad_manifest_shape":
        meta = json.loads(js.read_text())
        meta["shape"] = [1, 1]
        js.write_text(json.dumps(meta))
    elif damage == "garbage_manifest":
        js.write_text("{not json")
    t = PatternTable.load(tw, tmp_path)
    assert np.array_equal(t.matrix, _expected(tw))
    # and the cache is healthy again
    assert np.array_equal(PatternTable.load(tw, tmp_path).matrix, _expected(tw))


def test_stale_fingerprint_is_ignored(tw, tmp_path):
    other = WordLists.from_words(TINY_ANSWERS[:-1], TINY_GUESSES)
    PatternTable.load(other, tmp_path)
    t = PatternTable.load(tw, tmp_path)  # different lists -> different file, never confused
    assert t.matrix.shape == (len(tw.guesses), len(tw.answers))
    assert np.array_equal(t.matrix, _expected(tw))
    assert len(_files(tmp_path)[0]) == 2
    assert len(patterns.clean(tw, tmp_path)) == 2  # the other table's .npy and .json
    assert len(_files(tmp_path)[0]) == 1


def test_builder_edit_changes_fingerprint(tw, monkeypatch):
    before = patterns.table_fingerprint(tw)
    monkeypatch.setattr(patterns, "_builder_sha256", lambda: "edited")
    assert patterns.table_fingerprint(tw) != before


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")
def test_unwritable_cache_dir_falls_back_to_memory(tw, tmp_path, caplog):
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        t = PatternTable.load(tw, ro)
        assert np.array_equal(t.matrix, _expected(tw))
        assert "could not cache" in caplog.text
    finally:
        ro.chmod(0o700)


def test_concurrent_builds_leave_one_valid_table(tw, tmp_path):
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from pathlib import Path; from bot.wordlists import WordLists;"
        "from bot.patterns import PatternTable;"
        f"w = WordLists.from_words({TINY_ANSWERS!r}, {TINY_GUESSES!r});"
        "PatternTable.load(w, Path(sys.argv[2]))"
    )
    procs = [
        subprocess.Popen([sys.executable, "-c", code, str(ROOT), str(tmp_path)]) for _ in range(4)
    ]
    assert all(p.wait(timeout=60) == 0 for p in procs)
    npy, js = _files(tmp_path)
    assert len(npy) == 1 and len(js) == 1
    assert not list(tmp_path.glob("*.tmp"))
    assert np.array_equal(PatternTable.load(tw, tmp_path).matrix, _expected(tw))


def test_broken_builder_raises_table_error(tw, tmp_path, monkeypatch):
    real = patterns.compute_patterns

    def broken(g, a, chunk=512):
        m = real(g, a, chunk)
        m[0, 0] = (int(m[0, 0]) + 1) % 243
        return m

    monkeypatch.setattr(patterns, "compute_patterns", broken)
    with pytest.raises(TableError):
        PatternTable.load(tw, tmp_path)
    assert not _files(tmp_path)[0]  # nothing bad was cached
