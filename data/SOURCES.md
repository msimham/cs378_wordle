# Data sources

| File | Source | SHA-256 |
|---|---|---|
| `wordlist_orig_hidden` | https://github.com/alex1770/wordle/blob/8fd3f1bdf884ff6757c24ad1227dc561fab7787d/wordlist_orig_hidden | `f40e47975cf360ff9febe7d49c8e285054d8fa3fb9644cea575922060951d6ee` |
| `wordlist_orig_all` | https://github.com/alex1770/wordle/blob/8fd3f1bdf884ff6757c24ad1227dc561fab7787d/wordlist_orig_all | `fb66d9b47e0dad70e7c6c886cf76a6f453af3aa75003dcfa129c8326938e7c66` |

- 2,315 answers; 12,972 allowed guesses (answers included). `wordlist_orig_all` is not
  alphabetical upstream; `bot.wordlists.WordLists` sorts on load.
- Checked 2026-11-27 against the lists cited in the proposal
  (cfreshman gists `a03ef2cb…` answers, `cdcdf777…` allowed guesses):
  the answers are identical (2,315), and answers ∪ allowed-guesses (2,315 + 10,657, disjoint)
  equals `wordlist_orig_all` exactly.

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
