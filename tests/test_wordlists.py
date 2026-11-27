import shutil

import numpy as np
import pytest

from bot.wordlists import ANSWERS_FILE, DATA_DIR, GUESSES_FILE, WordLists


def test_committed_lists(words):
    assert len(words.answers) == 2315
    assert len(words.guesses) == 12972
    assert list(words.answers) == sorted(set(words.answers))
    assert list(words.guesses) == sorted(set(words.guesses))
    assert set(words.answers) <= set(words.guesses)
    assert np.all(np.diff(words.answer_rows) > 0)
    assert all(words.guesses[r] == a for r, a in zip(words.answer_rows, words.answers))


def test_normalization_and_union():
    w = WordLists.from_words(["Crane\r\n", "crane", " slate "], ["TRACE"])
    assert w.answers == ("crane", "slate")
    assert w.guesses == ("crane", "slate", "trace")  # answers added to guesses


@pytest.mark.parametrize("bad", ["cran", "cranes", "cr4ne", "crané"])
def test_rejects_bad_words(bad):
    with pytest.raises(ValueError):
        WordLists.from_words([bad], [])


def test_row_of_unknown_word(words):
    with pytest.raises(ValueError, match="not a valid guess"):
        words.row_of("zzzzz")


def test_hash_check_rejects_modified_file(tmp_path):
    shutil.copy(DATA_DIR / ANSWERS_FILE, tmp_path / ANSWERS_FILE)
    (tmp_path / GUESSES_FILE).write_bytes((DATA_DIR / GUESSES_FILE).read_bytes() + b"zzzzz\n")
    with pytest.raises(ValueError, match="SHA-256"):
        WordLists.load(tmp_path)
    assert len(WordLists.load(tmp_path, check_hashes=False).guesses) == 12973  # + "zzzzz"


def test_fingerprint_changes_with_lists():
    a = WordLists.from_words(["crane"], ["slate"]).fingerprint()
    b = WordLists.from_words(["crane"], ["trace"]).fingerprint()
    assert a != b
