"""Hand-copied lines from Selby's tree. Agents may not edit this file."""

from pathlib import Path

from checks.selby_replay import parse, parse_pattern

LINES = (Path(__file__).parent / "selby_lines.txt").read_text().splitlines()


def test_parse_pattern():
    assert parse_pattern("GGGGG") == 242
    assert parse_pattern("BBBBB") == 0
    assert parse_pattern("YBBBB") == 81
    assert parse_pattern("BBBBY") == 1


def test_parse_hand_copied_lines():
    paths = parse(LINES)
    assert [p[-1][0] for p in paths] == ["whiff", "pygmy", "fizzy", "jiffy"]
    assert paths[0] == [("salet", 0), ("courd", 0), ("nymph", 1), ("whiff", 242)]
    # indentation reuses the line above: pygmy's path starts salet BBBBB, courd BBBBB
    assert paths[1][:2] == [("salet", 0), ("courd", 0)]
    assert paths[1][2] == ("nymph", parse_pattern("BGYYB"))
    assert paths[3] == [("salet", 0), ("courd", 0), ("nymph", parse_pattern("BYBBB")),
                        ("fizzy", parse_pattern("YGBBG")), ("jiffy", 242)]
