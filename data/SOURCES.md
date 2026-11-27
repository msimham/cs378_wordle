# Data sources

| File | Source | SHA-256 |
|---|---|---|
| `answers.txt` | https://gist.github.com/cfreshman/a03ef2cba789d8cf00c08f767e0fad7b | `f40e47975cf360ff9febe7d49c8e285054d8fa3fb9644cea575922060951d6ee` |
| `allowed.txt` | https://gist.github.com/cfreshman/cdcdf777450c5b5301e439061d29694c | `f012ef5ecdbeb94274186abcbbd5388d92bb86fe8ae0635fffcc5e9be4aa3d33` |

- 2,315 answers (alphabetical); 10,657 extra allowed guesses that exclude the answers.
  Legal guesses = answers ∪ allowed = 12,972. Both `game/rules.py` and `bot/wordlists.py`
  read these two files; there is no other copy.
- Checked 2026-11-27 against Selby's lists (github.com/alex1770/wordle @ 8fd3f1b):
  `answers.txt` is byte-identical to `wordlist_orig_hidden`, and answers ∪ allowed equals
  `wordlist_orig_all` exactly, so Selby's SALET tree and the 7,920 optimum apply as is.

## Selby's optimal SALET tree

| File | Source | SHA-256 |
|---|---|---|
| `selby_salet_tree.txt` | https://github.com/alex1770/wordle/blob/8fd3f1bdf884ff6757c24ad1227dc561fab7787d/salet.easy.origwords.tree | `32a8663403a8cee0d83a0fb59f10c66f3c16c96c597080f9a196c9f0a5853259` |

- Normal ("easy") mode, original word lists, opener SALET: 2,315 lines, one per answer,
  7,920 guesses in total (average 3.4212). This is the output of Selby's solver
  (`wordle.cpp` in the same repo), downloaded rather than regenerated; the file is
  byte-identical to `optimaltree.normalmode.txt` in that repo.
- Format: `guess PATTERNn guess PATTERNn ...`, where PATTERN is five of B (gray),
  Y (yellow), G (green) and n is the turn number. Leading spaces mean "same text as
  the line above, up to this column".
