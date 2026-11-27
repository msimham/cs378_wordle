# Wordle Race — Bot Component Design (Partner B)

Status: design spec, pre-implementation · Scope: `bot/`, `bench/`, `checks/`, and their tests · Python 3.11+, NumPy, pytest, websockets

Partner B (Mahitha) owns:
- the solver bot and the random baseline
- the pattern table the bot uses
- the benchmark
- the independent checks on Partner A's code: the 30-million-pair feedback check, the Selby tree replay, and the reference ranker

Partner A (Tony) owns the rules engine (`feedback`), the race server, the terminal client, the generated-race tests, and the leak scan. This document treats A's code as a dependency with a fixed interface. Where it makes a recommendation that touches A's code, it says so.

---

## 0. Summary

- **The bot is a pure function of the history.**
  - `next_guess(history)` replays the history against a precomputed pattern table to find the remaining candidates.
  - It scores every word in the guess pool, then picks the best one with an explicit tie-break.
  - The bot stores no per-game state. Its only cache holds results of that pure function.
- **The table is self-checking, so it can't be stale or wrong without anyone noticing** (§4.2).
  - The file name encodes the word lists and the builder code. A small manifest stores the shape, encoding and a checksum. Every load runs about 30 ms of probe checks.
  - When the file is missing, stale, partly written or corrupt, the bot rebuilds it automatically instead of failing.
  - The one error left is a bug in the builder itself, and that is reported loudly.
- **Determinism comes from four rules:**
  1. Sorted word lists, with indices instead of sets.
  2. Entropy is summed over *sorted* group sizes, so equal splits get bit-identical scores.
  3. Ties are broken explicitly: still-possible answer first, then alphabetical.
  4. The baseline's "random" pick is SHA-256 of `(seed, history)`, so there is no random-generator state.
- **One command checks everything:** `./check.sh` (§10.1). It builds and validates the table, then runs the tests and the checks on A's code. Then it runs the benchmark twice, compares the two runs with each other and with the committed results, and enforces the 7,920 floor.

### 0.1 Settled decisions

| # | Decision | Owner | Settled as | Where |
|---|---|---|---|---|
| D1 | Where feedback is computed (server or client) | A | A's call. The bot never reads a secret either way. | §9.5 |
| D2 | **Bot guess pool:** `candidates` or `all` | **B (graded)** | Measured. `all` is expected to win: avg 3.465 with max 6, against 3.599 with 11 games over 6. | §7.4 |
| D3 | Winner rule | A (agreed with B) | **Decided: fewest guesses wins; equal guesses is a draw.** Time is never a tiebreak. Tell A, who owns the server code that implements it. | §9.1 |
| D4 | **Validation method:** own second implementation only, or also Selby's tree | **B (graded)** | Measured by mutation testing. "Both" is expected. | §8.2 |
| — | Who builds the pattern table | B | **Decided: the bot builds and owns it**, because only the bot uses it. A provides `feedback()` only. This differs from the proposal's work split, so tell A and note it in the README. | §3.2, §13 |
| — | Who does filtering | B | **Decided: only the bot filters** (`CandidateFilter`). Human players and the server don't need it, so it comes off A's list. There is no cross-check. Note it in the README next to the table change. | §4.3 |
| — | Message format | A | **Deferred until before integration (day 6).** §9.4 is a draft for that conversation. | §9.4 |
| — | Scorer | B | **Entropy only is graded.** `worst_case` is implemented as a tiny second class to show the extension point, but it is not part of the evidence. | §0.2 |
| — | Word lists | both | The committed alex1770 `wordlist_orig_*` files. On day 1, confirm they equal the cfreshman gists cited in the proposal. | §3.1 |

### 0.2 The scorer question, explained
- **What a scorer is.** For each candidate guess, the bot groups the remaining answers by the feedback each one would produce. The *scorer* turns those group sizes into one number.
  - **Entropy** rewards splitting the answers into many, even groups. It maximizes the expected information from the guess, which minimizes the *average* number of guesses.
  - **Worst case** rewards making the *largest* group as small as possible. It protects against the unluckiest outcome, but it ignores everything except that one group.
- **The question** is whether comparing the two counts as one of B's two graded design decisions.
  - The original bot brief said yes: `pool` and `scorer` were the two flags.
  - The submitted proposal says no. It lists "comparing scoring rules (entropy only)" under *Cut from scope*. It names B's two decisions as the **guess pool** and the **validation method**.
- **Why it matters.** The course grades "two design decisions backed by evidence" against what the proposal promised. Evidence for an unpromised decision earns nothing. Missing evidence for a promised one (validation method) costs points.
- **What this spec does.** It follows the proposal: D2 and D4 are the graded decisions.
  - The `Scorer` protocol stays, with both classes. `worst_case` is about 10 lines, and it keeps the brief's requirement that adding a scorer is one small class.
  - The `--scorer` flag stays, defaulting to `entropy`.
  - No `worst_case` results are required, committed, or checked.
  - If you later want the scorer comparison back, it means amending the proposal and adding two benchmark runs. No code changes.

---

## 1. Layout

```
cs378_wordle/
├── data/
│   ├── wordlist_orig_hidden        # 2,315 answers (committed)
│   ├── wordlist_orig_all           # 12,972 guesses (committed)
│   ├── selby_salet_tree.txt        # generated once by Selby's solver (committed)
│   └── SOURCES.md                  # URLs, upstream commits, generation command, sha256 of each file
├── bot/
│   ├── __init__.py                 # re-exports Player, BotSpec, make_bot
│   ├── types.py                    # History alias, Player Protocol
│   ├── wordlists.py                # WordLists
│   ├── patterns.py                 # feedback_b(), compute_patterns(), PatternTable; `python -m bot.patterns build`
│   ├── candidates.py               # CandidateFilter
│   ├── partition.py                # partition_counts() (chunked bincount)
│   ├── scorers.py                  # Scorer Protocol, EntropyScorer, WorstCaseScorer, SCORERS
│   ├── pools.py                    # GuessPool Protocol, CandidatesPool, AllWordsPool, POOLS
│   ├── selection.py                # pick_best() (tie-break rule)
│   ├── greedy.py                   # GreedyBot
│   ├── baseline.py                 # RandomCandidateBot
│   ├── factory.py                  # BotSpec, make_bot(): the only place that wires concrete classes
│   ├── async_adapter.py            # next_guess_async()
│   └── client.py                   # BotClient: joins a race over websockets
├── bench/
│   ├── __main__.py                 # python -m bench ...
│   ├── runner.py                   # play_game(), run_benchmark()
│   ├── report.py                   # GameResult, build_report(), canonical JSON
│   ├── verify.py                   # python -m bench.verify (gates used by check.sh)
│   └── summary.py                  # python -m bench.summary (evidence table)
├── checks/                         # B's independent checks on A's code
│   ├── allpairs.py                 # A's feedback vs B's table on all 30.0 M pairs
│   ├── selby_replay.py             # Selby's optimal tree through A's feedback and B's table
│   ├── ref_ranker.py               # reference ranking, every candidate winner rule
│   ├── mutants.py                  # deliberately broken feedback variants (D4 evidence)
│   ├── sums.py                     # verifies tests/handwritten/SHA256SUMS (portable, no sha256sum)
│   └── __main__.py                 # python -m checks {sums,allpairs,selby,ranker,mutation}
├── tests/
│   ├── conftest.py                 # tiny word-list fixtures; real table fixture (session scope)
│   ├── test_wordlists.py
│   ├── test_patterns.py            # builder correctness + load/rebuild robustness
│   ├── test_candidates.py
│   ├── test_scorers.py
│   ├── test_selection.py
│   ├── test_greedy.py
│   ├── test_baseline.py
│   ├── test_bruteforce.py          # tiny lists vs exhaustive search
│   ├── test_checks.py              # the checks themselves (parsers, ranker, mutants caught)
│   ├── test_async.py
│   ├── test_integration.py         # @pytest.mark.integration: the real websocket server
│   ├── test_benchmark.py           # @pytest.mark.slow: full-run regression targets
│   └── handwritten/                # cases agents may not edit
│       ├── test_bot_cases.py       # _atch tie, WATCH sequence, endgame, Selby parser lines
│       └── SHA256SUMS
├── results/                        # committed benchmark JSONs (the evidence)
├── .cache/                         # gitignored: patterns-<fingerprint>.npy + .json manifest
├── check.sh
├── DECISIONS.md
└── pyproject.toml                  # numpy pinned to an exact version; pytest markers
```

---

## 2. Class diagram

```mermaid
classDiagram
    class Player {
        <<Protocol>>
        +next_guess(history: History) str
    }
    class WordLists {
        +guesses: tuple[str, ...]
        +answers: tuple[str, ...]
        +answer_rows: NDArray[int32]
        +row_of(word) int
        +fingerprint() str
        +load(answers_path, guesses_path)$ WordLists
        +from_words(answers, guesses)$ WordLists
    }
    class PatternTable {
        +matrix: NDArray[uint8]  (G x A)
        +load(words, cache_dir)$ PatternTable
        +build(words)$ PatternTable
    }
    class CandidateFilter {
        +filter(history) NDArray[int32]
    }
    class GuessPool {
        <<Protocol>>
        +rows(candidate_cols) NDArray[int32]
    }
    class Scorer {
        <<Protocol>>
        +name: str
        +score(counts, n) NDArray[float64]
    }
    class GreedyBot {
        +opener: str
        +next_guess(history) str
    }
    class RandomCandidateBot {
        +next_guess(history) str
    }
    class BotSpec {
        <<frozen dataclass, picklable>>
    }
    class BotClient {
        +play(uri) None
    }

    Player <|.. GreedyBot
    Player <|.. RandomCandidateBot
    GuessPool <|.. CandidatesPool
    GuessPool <|.. AllWordsPool
    Scorer <|.. EntropyScorer
    Scorer <|.. WorstCaseScorer

    PatternTable --> WordLists
    CandidateFilter --> PatternTable
    CandidateFilter --> WordLists
    GreedyBot --> CandidateFilter
    GreedyBot --> GuessPool
    GreedyBot --> Scorer
    GreedyBot --> PatternTable
    RandomCandidateBot --> CandidateFilter
    BotClient --> Player
    BotSpec ..> GreedyBot : make_bot()
    BotSpec ..> RandomCandidateBot : make_bot()
```

`feedback_b`, `compute_patterns`, `partition_counts` and `pick_best` are plain functions. None of them holds state.

---

## 3. Components

```python
# bot/types.py
History = Sequence[tuple[str, int]]          # (guess, pattern 0..242)

class Player(Protocol):
    def next_guess(self, history: History) -> str: ...
```

### 3.1 `WordLists`: the vocabulary and the index space
**Job:** load, normalize, and validate the two lists, and define the integer indices that everything else uses.

```python
@dataclass(frozen=True)
class WordLists:
    guesses: tuple[str, ...]        # sorted, unique, 12,972; row index == alphabetical rank
    answers: tuple[str, ...]        # sorted, unique, 2,315; column index == alphabetical rank
    answer_rows: NDArray[np.int32]  # answer_rows[c] = row of answers[c] in guesses (increasing)

    @classmethod
    def load(cls, answers_path: Path, guesses_path: Path) -> "WordLists": ...
    @classmethod
    def from_words(cls, answers: Iterable[str], guesses: Iterable[str]) -> "WordLists": ...  # tests
    def row_of(self, word: str) -> int: ...      # ValueError("not a valid guess: ...")
    def fingerprint(self) -> str: ...            # sha256 over both sorted lists
```

- The loader strips whitespace and CRLF and lowercases every word. It asserts `[a-z]{5}`, removes duplicates, and sorts.
- The guess list is the union of the guesses and the answers. That way a guess list that leaves the answers out, like the cfreshman gists, works too.
- With the committed files, it asserts the counts are 2,315 and 12,972, and that the SHA-256 values match `SOURCES.md`.
- `row_of` uses a private `dict[str, int]` for lookups only. Nothing iterates over it.
- **Depends on:** nothing.

### 3.2 `bot/patterns.py`: the feedback for every guess–answer pair
**Job:** produce the `G × A` uint8 table in exactly the format below, and never hand out a table that has not been validated.

**Table format (the single definition; nothing else defines it):**
- `matrix[r, c] = feedback(guesses[r], answers[c])`, with rows and columns in the alphabetical order of `WordLists`.
- The pattern is base 3: gray = 0, yellow = 1, green = 2, and **position 0 is the most significant digit**. Greens are assigned first, then yellows from the unmatched letters, left to right. The value is in 0..242, and 242 means solved.
- The dtype is `uint8`, the shape is `(12972, 2315)`, and the array is C-contiguous.

```python
FORMAT_VERSION = 1

def feedback_b(guess: str, answer: str) -> int: ...          # scalar, letter counts; the readable spec
def compute_patterns(guess_codes: NDArray[np.uint8],         # (G, 5) letters as 0..25
                     answer_codes: NDArray[np.uint8],        # (A, 5)
                     chunk: int = 512) -> NDArray[np.uint8]: ...   # (G, A)

class TableError(RuntimeError): ...                          # only a builder bug can raise it

@dataclass(frozen=True)
class PatternTable:
    matrix: NDArray[np.uint8]

    @classmethod
    def load(cls, words: WordLists, cache_dir: Path = Path(".cache")) -> "PatternTable": ...
    @classmethod
    def build(cls, words: WordLists) -> "PatternTable": ...  # in memory, validated (tests, tiny lists)
```

- B writes both `feedback_b` and `compute_patterns` independently of A's code. Together they are the proposal's "second, independently written feedback function". §8.1 checks them against A's `feedback` on all 30.0 M pairs.
- **The bot depends only on this module, never on a file produced by A.** That removes any cross-team file format at runtime (§13).
- `python -m bot.patterns build` builds and validates the cache. `check.sh` calls it.
- **Depends on:** `WordLists`.

### 3.3 `CandidateFilter`: history to remaining answers
**Job:** return the sorted answer columns consistent with every `(guess, pattern)` pair.

```python
class CandidateFilter:
    def __init__(self, words: WordLists, table: PatternTable) -> None: ...
    def filter(self, history: History) -> NDArray[np.int32]: ...   # sorted ascending
```

It raises `ValueError` in four cases:
- a guess is not in the list
- a pattern is outside 0..242
- the history continues after a 242
- no candidates remain, which means an inconsistent history and usually a server or feedback bug

### 3.4 `partition_counts`: group sizes for many guesses at once
**Job:** for pool rows `P` and candidate columns `C`, give each row the number of candidates in each of the 243 groups.

```python
def partition_counts(table: PatternTable, rows: NDArray[np.int32], cols: NDArray[np.int32],
                     chunk_rows: int = 2048) -> Iterator[NDArray[np.int64]]:   # yields (k, 243)
```

### 3.5 `Scorer`: group sizes to "higher is better"
```python
class Scorer(Protocol):
    name: str
    def score(self, counts: NDArray[np.int64], n: int) -> NDArray[np.float64]: ...

class EntropyScorer:      name = "entropy"      # graded configuration
class WorstCaseScorer:    name = "worst_case"   # extension example, not graded (§0.2)
SCORERS: dict[str, type[Scorer]] = {"entropy": EntropyScorer, "worst_case": WorstCaseScorer}
```

To add a scorer, write one class and add one registry line. The CLI choices come from `sorted(SCORERS)`.

### 3.6 `GuessPool`: which words may be guessed
```python
class GuessPool(Protocol):
    name: str
    def rows(self, candidate_cols: NDArray[np.int32]) -> NDArray[np.int32]: ...   # sorted

class CandidatesPool:   # words.answer_rows[candidate_cols]
class AllWordsPool:     # np.arange(G), precomputed
POOLS: dict[str, Callable[[WordLists], GuessPool]] = {"candidates": ..., "all": ...}
```

### 3.7 `pick_best`: the tie-break, in one place
```python
def pick_best(rows: NDArray[np.int32], scores: NDArray[np.float64],
              is_candidate: NDArray[np.bool_]) -> int: ...
```
The rule: highest score, then a still-possible answer, then the lowest row (alphabetical order).

### 3.8 `GreedyBot`: the one-step lookahead player
```python
class GreedyBot:
    def __init__(self, words: WordLists, table: PatternTable, pool: GuessPool, scorer: Scorer,
                 *, memo_size: int = 50_000) -> None: ...   # computes self.opener eagerly
    @property
    def opener(self) -> str: ...
    def next_guess(self, history: History) -> str: ...
```

### 3.9 `RandomCandidateBot`: the baseline
```python
class RandomCandidateBot:
    def __init__(self, words: WordLists, table: PatternTable, seed: int) -> None: ...
    def next_guess(self, history: History) -> str: ...
```
This is the naive bot committed at the `start` tag. It stays in the project as the baseline.

### 3.10 `BotSpec` / `make_bot`: the composition root
```python
@dataclass(frozen=True)
class BotSpec:
    kind: Literal["greedy", "random"] = "greedy"
    pool: str = "all"
    scorer: str = "entropy"
    seed: int = 0
    data_dir: Path = Path("data")
    cache_dir: Path = Path(".cache")

def make_bot(spec: BotSpec) -> Player: ...
```
`BotSpec` can be pickled, so benchmark workers receive a spec, not live objects.

### 3.11 `next_guess_async` and `BotClient`: the race server side
```python
async def next_guess_async(bot: Player, history: History) -> str: ...   # §6.1

class BotClient:
    def __init__(self, bot: Player, name: str = "bot") -> None: ...
    async def play(self, uri: str) -> None: ...   # connect, then loop: get feedback, think, send guess
```
- `BotClient` uses the same message protocol as human clients (§9.4), so the server has no special path for the bot.
- It reads only `start`, `feedback`, `race_over` and `error` messages. It never reads a `secret` field.

### 3.12 Benchmark (`bench/`)
```python
@dataclass(frozen=True)
class GameResult:
    answer: str
    guesses: tuple[str, ...]
    solved: bool

def play_game(bot: Player, answer: str, feedback: Callable[[str, str], int],
              max_turns: int = 20) -> GameResult: ...
def run_benchmark(spec: BotSpec, answers: Sequence[str], workers: int = 1) -> list[GameResult]: ...
def build_report(spec: BotSpec, results: Sequence[GameResult], meta: dict) -> dict: ...
def to_canonical_json(obj: dict) -> str: ...
```
The referee is **A's `feedback`**, not B's table. That makes every benchmark game an end-to-end cross-check between the two partners' implementations.

### 3.13 Checks on A's code (`checks/`)
These are specified in §8. Every check receives A's functions as parameters, so the mutation study (§8.2) can pass in broken versions without patching any files.

---

## 4. Algorithms and complexity

Notation:
- `G` = 12,972 guesses, `A` = 2,315 answers, `L` = 5
- `C` = candidate columns, `P` = pool rows, `h` = history length

### 4.0 One call, end to end
Example: `GreedyBot(pool=all, scorer=entropy).next_guess([("soare", 3), ("clint", 17)])`.

1. **Memo.** The key is `(("soare", 3), ("clint", 17))`. If it is stored, return the stored word. That is safe, because steps 2–7 are a pure function of the key.
2. **Filter (§4.3).** Check each pair, then narrow down from all 2,315 columns: keep the columns where `table[row("soare"), c] == 3`, then those where `table[row("clint"), c] == 17`. Say 4 remain. If none remain, raise `ValueError`.
3. **Endgame (§4.6).** With 1 candidate, return it. With 2, return the alphabetically first one. With 4, continue.
4. **Pool.** `AllWordsPool` gives all 12,972 rows. Build `is_candidate`: whether each pool row is one of the 4 candidates.
5. **Partition (§4.4).** For each row, count the candidates in each of the 243 groups, in chunks of 2048 rows.
6. **Score (§4.4).** Each row's counts become one float, and all chunks are joined into one array of scores.
7. **Pick (§4.5).** Take the highest score. Among the rows tied at that score, prefer candidates, then the lowest row. Store the result in the memo and return it.

The only inputs are the `history` argument and read-only objects made in `__init__`: the word lists, the table, the pool, the scorer and the opener.

### 4.1 Building the table: O(G·A·L²) vectorized, about 2–6 s
- Encode the words as `(N, 5)` uint8 letter codes.
- For each chunk of `k` guesses (default 512), let `g` be `(k, 1, 5)` and `a` be `(1, A, 5)`.
- Then four steps:
  1. **Greens:** `green[..., i] = g[..., i] == a[..., i]`.
  2. **Unmatched supply** of each guessed letter: `avail[..., i] = Σ_j (a[..., j] == g[..., i]) & ~green[..., j]`. This is a fixed 5×5 loop.
  3. **Yellows, left to right:** `yellow[..., i] = ~green[..., i] & (avail[..., i] > used_i)`, where `used_i` counts earlier yellows of the same letter. This is exactly the rule "greens first, then yellows from the unmatched letters, left to right". Repeated letters, as in SPEED or EERIE, use up only the letters still unmatched in the answer.
  4. **Encode:** `pattern = Σ_i (2·green_i + yellow_i) · 3^(4−i)`. Accumulate in **int16**, then cast to uint8 at the end.
- Memory per chunk is about 6 MB per intermediate. Without chunking, `(G, A, 5)` booleans alone would be 150 MB.

### 4.2 Loading the table: never stale, never partly written, never silently wrong
**The files.**
- `.cache/patterns-<fp>.npy` holds the matrix.
- `.cache/patterns-<fp>.json` is the manifest:
  ```json
  {"format_version": 1, "encoding": "base3,gray0,yellow1,green2,pos0-most-significant",
   "dtype": "uint8", "shape": [12972, 2315], "matrix_sha256": "…",
   "wordlists_fingerprint": "…", "builder_sha256": "…"}
  ```
- The fingerprint `fp = sha256(FORMAT_VERSION, WordLists.fingerprint(), sha256 of patterns.py source)`.
  - If the word lists change, or anyone edits the builder, the file name changes. The old file is then ignored, so a stale table can never be loaded.
  - The cost is one rebuild of about 5 s after each edit to `patterns.py`.

**`PatternTable.load(words, cache_dir)`:**
1. **Open.**
   - If the `.json` manifest is missing, go to step 4. The manifest is written last, so a missing manifest means no complete build exists.
   - Otherwise, open the `.npy` with `np.load(path, mmap_mode="r")`. Any exception at this point (a truncated file, a bad header, a missing file) goes to step 4.
2. **Validate the structure.** Check each of these against the manifest and against what is expected: format version, encoding string, dtype, shape `(len(guesses), len(answers))`, word-list fingerprint, and `sha256(matrix) == matrix_sha256`. Hashing 30 MB takes about 50 ms. Any mismatch goes to step 4.
3. **Probe.** Compare the table with `feedback_b` on a fixed set of pairs (about 25 ms in total):
   - every diagonal entry, `matrix[answer_rows[c], c] == 242`
   - the full rows of the repeated-letter guesses `speed`, `eerie`, `llama`, `mamma` and `geese`
   - 2,000 pairs from a fixed seed

   If all pass, return the read-only memory-mapped table. Any failure goes to step 4.
4. **Rebuild.**
   - Run `compute_patterns`, then validate the in-memory result with steps 2–3. If it fails, raise `TableError`. Only a bug in `feedback_b` or `compute_patterns` can cause this, and it must stop everything.
   - **Write atomically.**
     - Write the `.npy` to a unique temporary file in the same directory, then `os.replace` it into place.
     - Then write and `os.replace` the `.json`.
     - If two processes build at once, the last `replace` wins. Both files are identical and each replace is atomic, so a reader never sees a half-written file.
   - **If the cache directory can't be written to** (read-only, disk full, no permission), log a warning and return the in-memory table. The bot still works; it just doesn't cache.
5. **Old files** with another fingerprint are left alone. `python -m bot.patterns clean` removes them.

**What this guarantees.**
- A missing, stale, partly written, corrupt or wrong-shaped cache can never cause an error or a wrong answer. It is detected and rebuilt.
- The only error is `TableError`, which means the builder itself is wrong. Even then, `check.sh` (§8.1) independently compares the table with A's `feedback` on all 30.0 M pairs.
- The memory map is opened read-only, so code that writes to it by accident raises an error instead of corrupting the shared file.

**Why validate on every load?** It costs about 75 ms per process start, which is nothing next to the 1 s opener. It also catches the one failure the file name can't: a file damaged on disk after it was built.

### 4.3 Filtering: O(Σ|C_i|), under 1 ms
```
cols = arange(A)
for guess, pat in history:
    cols = cols[table[row_of(guess), cols] == pat]
```
Boolean masking keeps the columns sorted. The history is the only per-game state, and the caller holds it.

### 4.4 Scoring: O(|P|·|C|) time, O(chunk·|C| + |P|) memory
- **Partition:** compute `flat = sub.astype(np.int32) + 243 * arange(k)[:, None]`, then `np.bincount(flat.ravel(), minlength=243*k).reshape(k, 243)`. For each chunk, score it immediately and keep only the scores.
- **Entropy:** `CLOGC[c] = c·log2(c)` is precomputed for c in 0..A. Per chunk:
  - `s = CLOGC[np.sort(counts, axis=1)].sum(axis=1)`
  - `H = log2(n) − s/n`
- **Worst case:** `-counts.max(axis=1)`, which is a whole number and exact in float64.

**Why sort before summing: exact ties.**
- **The problem.** Floating-point addition depends on order: `0.1 + 0.2 + 0.3 == 0.6000000000000001`, while `0.3 + 0.2 + 0.1 == 0.6`.
  - Take two guesses that split 14 candidates into groups of 3, 5 and 6, but under different patterns.
  - Each sums the same three numbers `f(3)`, `f(5)` and `f(6)` in a different bin order, where `f(c) = c·log2(c)` and the values are irrational.
  - Their entropies are mathematically equal, but the floats can differ in the last bit.
- **Why it matters.** `pick_best` would see a strict maximum instead of a tie. The tie rule would never run, and the pick would come down to rounding.
  - The bot would not become random: the same machine gives the same result every run.
  - But it would not follow its stated rule. The brute-force tests (§11.5), which add in plain Python order, would fail on some inputs for no visible reason. A change to NumPy's internal summation could change which guess is picked.
- **The fix.**
  1. Sort each row's counts, so both guesses become `[0, …, 0, 3, 5, 6]`.
  2. Look up `CLOGC`, which gives bit-identical values for equal counts.
  3. Sum the rows, which now adds identical arrays in the same order.
  4. Compute `H` with the same `n` for every row in the move.
  5. `pick_best` uses exact `==`.

  Genuinely different splits still score differently. There is no tolerance, which matters: `a≈b` and `b≈c` do not imply `a≈c`, so a tolerance could make the winner depend on the order rows are compared. Sorting costs O(243 log 243) per row.

### 4.5 Tie-breaking: O(|P|)
```python
best = scores.max()
tied = scores == best
pref = tied & is_candidate
pick = pref if pref.any() else tied
return int(rows[np.flatnonzero(pick)[0]])       # rows are sorted, so this is alphabetical
```

### 4.6 Endgame
- `|C| == 1`: return that word.
- `|C| == 2`: return the alphabetically first candidate.
- These shortcuts give exactly what the general rule would give.
  - With 2 candidates, any candidate guess reaches the best possible score on both scorers (1 bit for entropy, largest group 1 for worst case).
  - A non-candidate can at best tie, and ties prefer candidates.
  - A test asserts that the shortcut and the general path agree.
- `|C| ≥ 3`: use the general path. A non-candidate can win when it splits the answers into more groups. For example, with 7 `_atch` words left, `pool=all` spends one guess to tell them apart, while `pool=candidates` has to step through them one by one. That is how WATCH takes 8 guesses.
- **The bot never repeats a guess.** A guess already played puts every remaining candidate in one group, so its entropy is 0. When `|C| ≥ 2`, any candidate guess scores higher. Worst case behaves the same way: a repeated guess's largest group is all `|C|` candidates, and any candidate guess does better.
- **A known limitation, not a bug.** One-step entropy gives no bonus for "this guess might win right now". That explains most of the gap between 3.465 and 3.4212.

### 4.7 The opener
`__init__` computes `opener = choose(cols = arange(A))` once: about 1 s with `pool=all` and about 0.1 s with `candidates`. After that, `next_guess([])` returns it immediately. A server or worker builds the bot once, so this cost is paid once per process.

### 4.8 No per-game state, plus the memo
**Why the bot stores no per-game state.** Games are independent. Moves *within* a game depend on each other, but the history captures that completely, and the caller passes the history every time. Here are two interleaved games on one instance:

```
bot.next_guess([])                              -> "soare"   (game A)
bot.next_guess([])                              -> "soare"   (game B)
bot.next_guess([("soare", 3)])                  -> filter from scratch for A
bot.next_guess([("soare", 81)])                 -> filter from scratch for B
bot.next_guess([("soare", 3), ("clint", 17)])   -> filter from scratch for A
```

The alternative is to narrow the candidates incrementally on the bot object. That would need a "new game" call, which the interface doesn't have, and one bot per game. It would also break if the server retried a move. Rebuilding from the history costs under 1 ms.

**The memo.**
- A `dict[tuple[tuple[str, int], ...], str]` maps a history to the guess chosen for it. It holds up to `memo_size` entries and is cleared completely when full.
- It caches a pure function, so results are the same with it on or off, and a test asserts that.
- In the benchmark, all 2,315 games share the opener, and there are at most 243 different second moves, so most move-2 states repeat and the memo answers them.
- It is safe to share between threads: dict get and set are atomic under the GIL, and the worst case is computing the same move twice.
- It is not `functools.lru_cache` on a method. That would hold a reference to `self` and be shared at class level.

### 4.9 The baseline
**The requirement:** a random still-possible word from a fixed seed, where the same history always gives the same guess.

**Why the obvious version fails.** The obvious version creates `random.Random(seed)` in `__init__` and calls `rng.choice` on each move. The generator's state then moves forward with every draw:
- **It depends on game order.** Game 2 depends on how many draws game 1 used.
- **It depends on how games are split across processes.** Each benchmark worker starts its own generator, so the results don't match a single-process run.
- **It has no reset point.** The interface has no "new game" call. Resetting whenever the history is empty breaks when moves from concurrent games interleave.

**The fix:**
```python
key = f"{seed}|" + "|".join(f"{g}:{p}" for g, p in history)     # e.g. "0|soare:3|clint:17"
idx = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big") % len(C)
return answers[C[idx]]                                          # C is sorted
```
- The opener comes from all answers, with `history = []`.
- Python's built-in `hash()` is not used, because it is salted per process.
- `np.random.default_rng(seed)` is not used either. It has state, and NumPy does not promise the same random streams across versions.
- The modulo bias is below 10⁻¹⁵.
- Seeds 0, 1 and 2 are all reported, to show greedy's win isn't one lucky seed.

### 4.10 The 3.4212 floor check
- **The problem with comparing averages.** The published 3.4212 is rounded. The proven optimum is 7,920 guesses over 2,315 answers, and 7920 / 2315 = 3.421166…, which is *below* 3.4212. So `average < 3.4212` would flag a perfect bot as a bug.
- **The check, in exact integers:**
  1. `total_guesses = Σ len(game.guesses)`.
  2. `below_optimum = total_guesses < 7920`. When true, `bench` and `bench.verify` exit with code 1.
  3. The floor applies to every configuration, the baseline included, because no strategy can beat the optimum.
  4. A `--limit N` run covers a subset whose optimum is unknown, so it reports `below_optimum: null`.
- `average` is rounded to 4 places for display only, and no check uses it.
- The Selby replay (§8.1b) independently confirms the 7,920 total on these exact word lists.

---

## 5. Performance

| Item | Size / time | Notes |
|---|---|---|
| Pattern table | 12,972 × 2,315 × 1 B = **30.0 MB** | memory-mapped, read-only; workers share the OS page cache |
| Table build | ~2–6 s, once per builder or word-list change | chunked; peak memory under 100 MB |
| Table load and validate | ~75 ms per process | hash + probes (§4.2) |
| Partition working set | 2048 × \|C\| × 4 B ≈ 19 MB at \|C\| = A | plus (2048, 243) int64 ≈ 4 MB |
| Opener | `all` ~0.5–1 s; `candidates` ~0.1 s | once per process |
| Move 2, `pool=all` | \|C\| ≲ 200, so ~2.6 M cells, **~10–40 ms** | the bulk of benchmark time |
| Move 3+, `pool=all` | **~2–5 ms** | |
| Any move, `pool=candidates` | **< 2 ms** | |
| Full benchmark, `all` | ~10–40 s in one process (the prototype took 40 s) | the memo should reduce this |
| Full benchmark, `candidates` / baseline | a few seconds each | |
| All-pairs check (§8.1a) | 30 M calls to A's Python `feedback`: ~1–3 min on one core, **~15–40 s with 8 workers** | the one place multiprocessing clearly pays |

The timings are estimates. Every benchmark JSON records the measured times in `meta` (§7.2).

**Caches:**

| Cache | Where | Invalidated by |
|---|---|---|
| Pattern table | `.cache/patterns-<fp>.npy` + `.json` | a word-list change, an edit to `patterns.py`, or `FORMAT_VERSION` (all part of the name), and corruption (found by hash and probes) |
| Opener | `GreedyBot.opener` (memory) | the process ending |
| History → guess | `GreedyBot._memo` (memory, bounded) | the process ending |

---

## 6. Concurrency

### 6.1 The bot in the async race server
```python
async def next_guess_async(bot: Player, history: History) -> str:
    snapshot = tuple(history)                                 # the server may change its list meanwhile
    return await asyncio.to_thread(bot.next_guess, snapshot)
```
- **Warm-up:** at startup, run `bot = await asyncio.to_thread(make_bot, spec)` before the race begins. That loads the table and computes the opener (about 1 s) away from the event loop.
- **Latency after warm-up:** under 50 ms per move with `all`, under 2 ms with `candidates`, and the opener is instant.
- **GIL:** some NumPy work holds the GIL, so other coroutines may wait up to one move's time (tens of ms). That's fine for a word game. If a measurement ever shows otherwise, a `ProcessPoolExecutor(1)` with the table memory-mapped is a one-line change.
- **Sharing:** one bot can serve every game at once, because it has no per-game state and its memo is thread-safe (§4.8).
- **No artificial delay.** The winner rule (§9.1) takes speed out of ranking. A delay just to make the UI watchable could go in `BotClient` after the guess is computed, and it would never affect results.

### 6.2 The benchmark
```python
def run_benchmark(spec, answers, workers=1):
    if workers == 1:
        bot = make_bot(spec)
        return [play_game(bot, a, feedback) for a in answers]
    chunks = contiguous_chunks(answers, n=workers * 4)        # contiguous answers share memo entries
    with ProcessPoolExecutor(workers, initializer=_init_worker, initargs=(spec,)) as ex:
        parts = list(ex.map(_play_chunk, chunks))             # map() keeps submission order
    return [r for part in parts for r in part]
```
**Why the output can't change:**
- Each game depends only on `(spec, answer)`. The bot is stateless and its memo cannot change results; the baseline uses a hash; the referee is a pure function.
- Results come back in submission order, and `build_report` also sorts them by answer.
- No mutable state is shared. Each worker builds its own bot from the `BotSpec`, all of them map the same read-only table, and only the parent writes files.
- Nothing that varies between runs goes in `results`: no timestamps, timings, worker count or hostname.
- It works the same with the `spawn` start method (the macOS default) and with `fork`, because each worker loads everything in its initializer.

**Is it worth it?** Only a little, and only for `all`. Each worker loses the shared memo, so 4 workers give maybe 2–3×. The default is `--workers 1`, and the option is gold-plating.

### 6.3 The all-pairs check (§8.1a)
- Calling A's scalar `feedback` 30 million times is the one CPU-heavy job that splits cleanly.
- Split the guess rows into 64 blocks. Each worker:
  1. computes its block with A's `feedback`
  2. compares it with B's memory-mapped table
  3. returns its mismatches, as a list of `(row, col, a_value, b_value)`, capped at 20 per block
- The parent puts the blocks back in order and sorts the mismatches, so the report is the same for any number of workers.
- `--workers` defaults to `os.cpu_count()`. The result is the same either way; only the time changes.

---

## 7. Benchmark

### 7.1 CLI
```
python -m bench \
  --bot {greedy,random}          # default greedy
  --pool {candidates,all}        # default all
  --scorer {entropy,worst_case}  # default entropy; choices = sorted(SCORERS)
  --seed INT                     # baseline only; default 0
  --workers INT                  # default 1
  --limit INT                    # first N answers (alphabetical), for quick runs
  --max-turns INT                # default 20; a game that hits it is "unsolved"
  --out PATH                     # default results/<name>.json, see below
```
Default output names:
- `results/greedy_all_entropy.json`
- `results/greedy_candidates_entropy.json`
- `results/random_seed0.json` (and the same for seeds 1 and 2)

`python -m bench.summary` prints the evidence table (§7.4) from `results/*.json`.

`python -m bench.verify` is the gatekeeper used by `check.sh` (§10.1).

### 7.2 Output (one JSON per run)
```json
{
  "meta": {
    "commit": "97174f2…", "dirty": false,
    "python": "3.11.9", "numpy": "2.1.3",
    "wordlists_fingerprint": "sha256:…", "table_fingerprint": "sha256:…",
    "runtime_seconds": 38.2, "move_ms_p50": 4.1, "move_ms_p95": 31.0
  },
  "results_sha256": "sha256 of the canonical JSON of the 'results' object",
  "results": {
    "config": {"bot": "greedy", "pool": "all", "scorer": "entropy", "seed": null,
               "max_turns": 20, "limit": null},
    "summary": {
      "games": 2315, "solved": 2315,
      "total_guesses": 8022, "average": 3.4652, "max": 6,
      "distribution": [0, 0, 0, 0, 0, 0, 0],
      "failures": [], "unsolved": [],
      "opener": "soare", "below_optimum": false
    },
    "games": [ {"answer": "aback", "guesses": ["soare", "…", "aback"]} ]
  }
}
```
The numbers above are placeholders, and the `games` array is cut short.

- **Canonical JSON:** `json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=True) + "\n"`, with integers wherever possible.
- **`distribution[k]`:** the number of games solved in exactly `k` guesses. It is a list, so the JSON key order doesn't matter.
- **`failures`:** sorted answers that took more than 6 guesses. Games continue until solved, up to `max_turns`.
- **`unsolved`:** games that hit the cap. A run with any unsolved game is invalid.
- **`meta`:** holds everything that changes between runs or commits: the commit hash, versions and timings. The determinism hash and the committed-results comparison use `results_sha256` only, so they ignore `meta` by design.

### 7.3 The determinism check
`bench.verify` gets two full `all` runs from `check.sh` and fails if their `results_sha256` values differ. It also fails if a run's `results_sha256` differs from the committed file in `results/`. That is the proposal's "any run that differs from the last". To change results on purpose, commit the new JSON together with a `DECISIONS.md` entry explaining why.

### 7.4 Evidence for D2 (guess pool)
`bench.summary` prints this table. Values marked "proto" come from the prototype, and `?` means not measured yet.

| bot | pool | opener | avg | max | >6 | run time | move p95 |
|---|---|---|---|---|---|---|---|
| greedy | all | SOARE (proto) | 3.465 (proto) | 6 | 0 | ~40 s (proto) | ? |
| greedy | candidates | RAISE (proto) | 3.599 (proto) | 8 | 11 | ? | ? |
| random, seeds 0/1/2 | n/a | ? | ? | ? | ? | ? | ? |
| *optimum (published)* | | SALET | 3.4212 | | | | |

The proposal claims "never more than six guesses". That holds for `pool=all` only. So `check.sh` gates `max ≤ 6` on the `all` run, and the 11 `candidates` games over 6 are part of the evidence for choosing `all`.

---

## 8. B's checks on A's code, and the D4 evidence

The proposal's rule is that no one validates their own work. Everything here is written from the rules text without reading A's implementation, and it receives A's functions as parameters.

### 8.1 The checks

**(a) All pairs: A's `feedback` against B's table, on all 30.0 M pairs** (`python -m checks allpairs`).
- Run A's scalar `feedback` on every `(guess, answer)` and compare with `PatternTable.load(words).matrix`, in parallel (§6.3).
- **Pass condition:** zero mismatches.
- **On failure,** print the first 20 mismatches, sorted, as `guess answer A=GY--G B=GY-YG`.
- This is exactly the proposal's claim: "a second, independently written feedback function must agree on all 30 million pairs".
- If A also builds a table of their own, add `np.array_equal(table_A, table_B)` as an instant extra. Align the two by word order first, so an ordering difference can't give a false failure.

**(b) Selby tree replay** (`python -m checks selby`).
- Run Selby's solver once to produce the SALET tree, then commit it, with the exact command, the solver commit and the file's SHA-256 in `SOURCES.md`.
- `parse(path) -> list[Path]` turns the file into one path per answer, each a list of `[(guess, expected_pattern), …]`. Write the parser against the real generated file. Three lines from it, copied by hand, go in `tests/handwritten/`.
- `replay(paths, feedback) -> ReplayReport` runs **twice**: once with A's `feedback`, and once with a lookup in B's table. Each run must show:
  - every step's feedback equals the tree's pattern
  - every answer appears exactly once
  - the total is **7,920 guesses**
  - **zero mismatches**

**(c) Reference ranker** (`checks/ref_ranker.py`).
- Its interface:
  ```python
  @dataclass(frozen=True)
  class PlayerResult:
      name: str; is_bot: bool; solved: bool; guesses: int
      finish_time: float | None; disconnected: bool

  Rule = Literal["draw", "guesses_then_time", "clock"]   # "draw" is the decided rule
  def rank(results: Sequence[PlayerResult], rule: Rule) -> list[list[str]]: ...   # groups; >1 name = tie
  ```
- Each rule is a few lines that sort by a key, written to be obviously correct.
- A's 1,000 generated races and scripted races compare the server's ranking with `rank(..., rule=<A's chosen rule>)`.
- Keeping every rule lets A's "races where the rules disagree" run against each of them. A's generators should include:
  - exact timestamp ties
  - every player unsolved
  - a player who disconnects after solving
  - the bot tying a human

### 8.2 D4: is a second implementation enough, or is Selby's tree also needed?
The proposal measures this by coverage, run time, and "whether the outside source catches anything ours misses".

**The mutants** (`checks/mutants.py`) are broken copies of `feedback`, each one a realistic bug:

| Mutant | Bug |
|---|---|
| M1 | yellows assigned before greens |
| M2 | yellow supply never used up, so every repeated letter turns yellow |
| M3 | yellows assigned right to left |
| M4 | digit order reversed: position 0 is least significant |
| M5 | green and yellow codes swapped |
| M6 | a repeated guess letter is always gray after its first use |

**The method.** `python -m checks mutation` runs once, as a study (it is not in `check.sh`; about 5–10 min with workers). For each mutant M, it passes M in place of A's `feedback` and runs:
1. the all-pairs check against B's correct table
2. the Selby replay

**How to read it:**
- **Independent bug.** Only A is wrong. Check 1 measures whether the second implementation catches it, and check 2 whether Selby does.
- **Shared misreading.** Both partners misread the rules in the same way. The second implementation can't catch this *by construction*, because the two implementations would agree. So check 2's result is the only protection.

**Output, for `DECISIONS.md` D4:**

| Mutant | All-pairs mismatches | Selby mismatches |
|---|---|---|
| M1 … M6 | ? | ? |
| **Coverage** | 30.0 M pairs | 7,920 steps on optimal paths |
| **Run time** | ? s | ? s |

**What it will probably show:**
- All-pairs catches every mutant.
- Selby catches most mutants, but can miss ones that only show up in pairs its tree never visits. M3 is a likely example.
- Selby is the only check that would catch a shared misreading.

Expected decision: **use both**. They cover different failures, and the Selby replay costs well under a second.

`tests/test_checks.py` asserts that every mutant is caught by at least one of the two checks. That keeps the study honest as the code changes.

---

## 9. Race-level items (response to proposal feedback)

The feedback made two points:
1. No check runs the real server.
2. An earliest-finish tiebreak hands the bot every tie.

The server and its tests belong to A. The winner rule is decided (D3, below), and A's server implements it. The rest of this section is B's recommendation to A, plus the pieces on the bot side.

### 9.1 Winner rule (D3): equal guesses is a draw
**The problem it solves.** The bot takes 1–50 ms per move, and a human takes 10–60 s. With an earliest-finish tiebreak, the bot would win every tie on reaction time, not Wordle skill.

**The rule.**
1. Solved players rank by guess count, fewest first.
2. **Players with the same guess count draw**: they share that place. Finish time is never compared.
3. The winners are everyone in first place. One winner is a win, and two or more is a draw.
4. Unsolved players (all 6 guesses used, idle at the deadline, or disconnected before solving) share last place, marked DNF.
5. If nobody solves, the result is "no winner".

**Examples:**

| Players (guesses) | Result |
|---|---|
| Alice 3, Bot 4, Bob 5 | Alice wins |
| Alice 4, Bot 4, Bob 5 | **Draw: Alice and Bot** |
| Alice 4, Bob 4, Bot 4 | **Three-way draw** |
| Alice DNF, Bob DNF, Bot 6 | Bot wins |
| Alice DNF, Bob DNF, Bot DNF | No winner |

**Why this rule:**
- It matches "fewest guesses wins" exactly.
- Arrival order can't change the result, so same-moment guesses can't be unfair.
- The result depends only on guess counts, so tests can assert it exactly.
- The bot wins only by guessing better.

Time is shown on the results screen but never used to rank.

**Rejected alternatives:**
- **An earliest-finish tiebreak:** the bot wins every tie.
- **An artificial bot delay:** the winner would depend on an arbitrary number, and tests would need real sleeps.
- **Lockstep rounds:** it stops being a race.

### 9.2 When a race ends
A race ends at the first of these:
1. **All players are done.** A player is done when they have solved, used 6 guesses, or disconnected.
2. **The result is decided** (optional). Every player not yet done has already used at least `k` guesses, where `k` is the best solve so far.
3. **The deadline passes.** The default is 5 minutes, configurable, and about 1 s in tests. Any player not done becomes **DNF**.

Other rules:
- **A disconnected player is done**, and keeps a solve they already made. Otherwise they are DNF. There is no reconnection, as in the proposal ("a dropped player forfeits").
- **A guess after the race ends** gets `{"type": "error", "reason": "race_over"}`. It is not counted.

### 9.3 Server structure that makes this testable (recommendation to A)
- **A pure `RaceState` class.** Its inputs are `guess(player, word, t)`, `disconnect(player, t)` and `tick(t)`. Its outputs are each player's feedback, whether the race is over, and the standings. Because the time `t` is passed in, unit tests can run any interleaving with no sockets and no sleeping.
- **A thin websocket layer.** One asyncio task per connection feeds events into `RaceState`, and the event loop handles them one at a time. "The same moment" then means consecutive events with the same `t`.

### 9.4 Messages the bot needs (draft; finalize with A before integration)
This is a starting point, not a settled spec. Nothing before day 6 depends on it: the bot, benchmark and checks all call `next_guess(history)` directly. Only `BotClient` and the integration tests need the final format.

The bot joins the race over websockets like a human player, so it must speak the exact message format A's server uses. A owns the format. The bot needs these messages, and A's human client needs the same ones:

| Direction | Message | Example |
|---|---|---|
| bot → server | join | `{"type": "join", "name": "bot"}` |
| server → bot | race start | `{"type": "start", "race_id": "r1", "player_id": "p3", "max_guesses": 6}` |
| bot → server | guess | `{"type": "guess", "word": "soare"}` |
| server → bot | feedback for its own guess | `{"type": "feedback", "word": "soare", "pattern": 3, "guess_number": 1}` |
| server → bot | rejected guess | `{"type": "error", "reason": "not_a_word" \| "race_over" \| "already_done"}` |
| server → bot | race over | `{"type": "race_over", "standings": [...]}` |

**How the bot uses them:**
1. After `start`, the bot computes its opener and sends a `guess`.
2. On each `feedback`, it appends `(word, pattern)` to its history and returns if the pattern is 242 (solved) or `guess_number == max_guesses`. Otherwise it computes the next guess and sends it.
3. On `race_over`, it closes the connection.
4. It never needs to wait for anyone else. In a race, every player plays at their own pace.

**What must match exactly** (otherwise the bot fails silently):
- **How `pattern` is written.** The bot expects the same 0–242 integer that `feedback()` returns, with position 0 as the most significant digit. If A's server sends colors another way, such as `"GY--G"` or a list `[2, 1, 0, 0, 2]`, `BotClient` must convert it with one shared function from A's rules engine. Then there is only one definition of the encoding.
- **Lowercase words** in both directions.
- **The `type` names and field names.**

If any of these differs, the bot builds a wrong history. It either raises "no candidates left" or keeps guessing badly. The integration test "the bot matches the offline benchmark" (§9.5) catches any mismatch, because the bot's guesses through the server must equal its offline guesses exactly.

**What the bot never reads:** the secret word, other players' feedback, or any field not listed above. Even if A sends extra fields, `BotClient` ignores them.

### 9.5 Integration tests on the real websocket server (`pytest -m integration`)
**Setup.**
- The real server starts on `localhost:0`, so the OS picks a free port.
- Scripted clients use `websockets`.
- Every test is wrapped in `asyncio.wait_for(..., timeout=10)`, so a hang fails the test instead of freezing it.
- A writes the server-side assertions; B supplies `BotClient` and the bot-specific tests.

| Test | Script | Assert |
|---|---|---|
| **Guesses at the same moment** | 3 clients wait on an `asyncio.Barrier`, then send together. Repeat 20 times, with the order shuffled from a seeded generator. | Every guess is accepted. Each client gets the correct pattern for its own guess. The standings are identical in every repetition. |
| **Tie with the bot** | A human and the bot both solve in 4, and the bot finishes first. | A draw between the human and the bot. |
| **Guess after the race ends** | The race ends, then a client sends a guess. | `race_over`. The standings are unchanged. The server stays up. |
| **Disconnect mid-race** | A client closes its connection after 2 guesses. | That client is DNF. The race still ends normally. No server exception. |
| **A player who never finishes** | A client connects and goes idle, with a 1 s deadline. | The race ends at the deadline with that player DNF. Players who solved keep their results. |
| **Early decided end** (if implemented) | Player 1 solves in 3. Player 2 has used 3 guesses without solving. | The race ends without waiting. |
| **The bot matches the offline benchmark** | 20 seeded bot-only races. | For each secret `w`, the bot's guesses equal `games[w].guesses` in `results/greedy_all_entropy.json`. |
| **The bot doesn't stall others** | A heartbeat coroutine runs during the bot's moves. | The largest gap between heartbeats is under ~100 ms. |
| **Bad input** | A word not on the list, a malformed message, a guess for another player. | An error response, and the race continues. |

**Why the equivalence test matters.** It is the strongest single check on the bot side. It tests at once:
- A's server feedback
- the message format
- `BotClient`
- that the bot doesn't cheat

The offline benchmark never gives the bot the secret, so matching it proves the bot used only its feedback. This holds even if A chooses client-side feedback (D1), where the secret would reach the bot's process.

---

## 10. `check.sh`, the `start` tag, `DECISIONS.md`, and agent rules

### 10.1 `check.sh`
```bash
#!/usr/bin/env bash
set -euo pipefail
OUT=$(mktemp -d); trap 'rm -rf "$OUT"' EXIT

python -m checks sums                                  # hand-written tests untouched (§10.4)
python -m bot.patterns build                           # build or validate the table (§4.2)
pytest -m "not slow and not integration"               # unit, property, tiny-list, async, checks
python -m checks allpairs selby ranker                 # §8.1
pytest -m integration                                  # real websocket server (§9.5)

python -m bench --pool all        --out "$OUT/all_1.json"
python -m bench --pool all        --out "$OUT/all_2.json"
python -m bench --pool candidates --out "$OUT/candidates.json"
for s in 0 1 2; do python -m bench --bot random --seed "$s" --out "$OUT/random_seed$s.json"; done

python -m bench.verify --runs "$OUT" --committed results/ \
    --identical all_1.json all_2.json \
    --floor 7920 --max-guesses all_1.json:6 \
    --beats all_1.json:random_seed0.json,random_seed1.json,random_seed2.json
python -m bench.summary "$OUT"
```

**`bench.verify` fails if any of these holds:**
- the two `all` runs differ
- any run differs from its committed file
- any `total_guesses < 7920`
- any game unsolved
- the `all` run has a game longer than 6 guesses
- greedy's `total_guesses` is not strictly lower than every baseline seed's

The hash check is in Python (`checks sums`), so the script works on macOS, where there is no `sha256sum`. Expected run time is about 3–5 minutes.

### 10.2 The `start` tag
- Commit the word lists, `RandomCandidateBot` as "the bot", `check.sh`, `bench`, and the hand-written tests, then tag the commit `start`.
- `check.sh` fails there for real reasons:
  - the bot *is* the baseline, so it doesn't beat it
  - its maximum guess count is over 6
  - there are no committed results yet
- Paste the failing output into `DECISIONS.md` as proof that the checks have teeth.

### 10.3 `DECISIONS.md`
```markdown
## D2. Bot guess pool — candidates vs all   (owner: B)
Options: … · Evidence: results/greedy_all_entropy.json, results/greedy_candidates_entropy.json @ <commit link>
<table pasted from python -m bench.summary>
Decision: all · Why: … · Cost accepted: …
```
**Entries B writes:**
- full entries for D2 (guess pool) and D4 (validation method)
- one line each for:
  - the table ownership change (§13)
  - the scorer scope (§0.2)
  - the tie-break (§4.5)
  - the stateless bot (§4.8)
  - the hash-based baseline (§4.9)
  - the integer floor (§4.10)
  - D3, the draw rule (A owns the server code, B wrote the reference ranker)

### 10.4 Agent rules that touch B's code
- **Hand-written cases agents may not edit** live in `tests/handwritten/`:
  - the `_atch` tie
  - the WATCH sequence
  - the endgame cases
  - the Selby parser lines

  `SHA256SUMS` lists their hashes, and `checks sums` enforces it. Humans update the sums in a separate commit of their own.
- **Agent-written parts of B's side** (per the proposal): the baseline bot, the benchmark runner, and the vectorized table code. Each is one commit, must pass `check.sh`, and is reviewed by A.
- **Written by hand:** `feedback_b`, the entropy scorer, `pick_best`, and `checks/`. These carry the correctness and independence claims.

### 10.5 Demo and fallback
- **Demo:**
  - The server picks the secret from a fixed seed.
  - The bot joins through `BotClient` and is warmed up before the start, so its first move is instant.
  - The results screen uses A's winner rule.
- **Hot-seat fallback:** the bot calls `next_guess(history)` directly on its turn. Nothing else on the bot side changes.

---

## 11. Test plan for the bot and benchmark

`pytest` uses seeded `random.Random(1234)` sampling and `parametrize`, with no extra dependencies. Markers: `slow` (full benchmark) and `integration` (real server).

### 11.1 Unit tests
- **WordLists**
  - The lists are sorted, unique and lowercase, with answers ⊆ guesses.
  - The counts are 2,315 and 12,972, and the SHA-256 values match `SOURCES.md`.
  - CRLF, uppercase and duplicate input is normalized.
  - Bad words raise an error.
  - A guess list that excludes the answers loads to the same result.
- **patterns: correctness**
  - `feedback_b` matches hand-worked patterns. These are the hand-written cases, including SPEED/EERIE-style repeated letters.
  - `compute_patterns` equals `feedback_b` on the whole table of a tiny list, on 20,000 seeded pairs, and on the repeated-letter rows.
  - The dtype is uint8, every value is ≤ 242, and the diagonal is 242.
  - The results are identical for chunk sizes 1, 7 and 512.
- **patterns: load robustness.** Each case must end in a correct table with no error:
  - no cache
  - manifest missing (an interrupted build)
  - `.npy` truncated
  - one byte flipped in the matrix (the hash catches it)
  - wrong shape or dtype
  - an old fingerprint (stale)
  - cache directory read-only (the table comes back in memory, with a warning)
  - two processes building at once (one valid file; both get correct tables)
  - Plus: `TableError` is raised **only** when the builder is replaced by a broken one.
- **CandidateFilter**
  - The true answer is never eliminated.
  - The output is sorted.
  - It raises an error on an unknown word, a pattern outside 0..242, a move after 242, and an empty result.
- **partition_counts**
  - Each row's counts sum to `|C|`.
  - The results don't depend on chunk size.
  - They equal a `Counter` built in plain Python.
  - The shape is always `(k, 243)` (the `minlength` case).
- **Scorers**
  - Entropy of `[1, 1, 1, 1]` is 2.0, and of `[4]` is 0.
  - **Permuting a row's counts gives a bit-identical score.**
  - Worst case of `[3, 1]` is −3.
  - Every class in `SCORERS` passes a shared contract test.
- **pick_best**
  - A candidate beats a non-candidate on a tie.
  - The lowest row wins among tied candidates.
  - With no tied candidate, the lowest tied row wins.

### 11.2 Bot properties (about 200 seeded answers, both pools)
- The guess is valid. With `candidates`, it is also one of the remaining candidates.
- No guess repeats within a game.
- With `candidates`, the candidate set strictly shrinks after every non-winning move. With `all`, it never grows.
- The endgame shortcut equals the general path for `|C| ≤ 2`, on both scorers.
- Every game ends within `max_turns`.

### 11.3 Determinism
- The same history gives the same guess:
  - on repeated calls
  - from two fresh bots
  - with the memo on or off
  - when games are played A then B, or B then A
- The baseline gives the same guesses under `PYTHONHASHSEED=0` and `PYTHONHASHSEED=1`, run in subprocesses.
- With `--limit 150`, the `results` section is byte-identical across two runs, and across `workers=1` and `workers=2`.
- The all-pairs report is identical with 1 worker and with 4 (on a tiny list).

### 11.4 Against outside numbers (slow)
- **Floor:** every configuration has `total_guesses >= 7920`.
- **Prototype targets:**
  - `all`: opener `soare`, avg 3.465, max 6, 0 games over 6.
  - `candidates`: opener `raise`, avg 3.599, max 8, 11 games over 6.
  - The WATCH game is exactly `raise tangy caput batch hatch latch match watch`.
  - The prototype may have broken ties differently. If a clean build disagrees, check the tie rule and the table first. Only then accept the new value and pin its `results_sha256`.
- **Beats the baseline:** greedy's total is lower than each of seeds 0, 1 and 2.

### 11.5 Brute force on tiny lists (fast)
- **Greedy against a plain-Python reference.**
  - The setup is 10–20 lists, each with about 6–12 answers and about 20 guesses.
  - The reference partitions with A's `feedback` (and separately with `feedback_b`), scores with `math.log2`, and applies the written tie rule.
  - The bot's choice must equal the reference's.
- **Against the exhaustive optimum.**
  - `opt(C) = |C| + min_g Σ_{groups S not solved} opt(S)`, memoized on frozensets.
  - Greedy's total must be ≥ the optimum on every list.
  - Optionally, pin one list where greedy is strictly worse.
- **The tie scenario** (hand-written): the answers are `{batch, catch, hatch, latch, match, patch, watch}`.
  - With `candidates`, every guess splits them into groups of {1, 6}, which is an exact tie, so the bot must return `batch`.
  - With `all`, it must return a non-candidate with a strictly higher score.

### 11.6 Async
- `next_guess_async` returns the same result as `next_guess`.
- The heartbeat gap stays under ~100 ms during 20 moves.

---

## 12. Pitfalls and how the design avoids them

| Pitfall | Avoided by |
|---|---|
| Equal entropies differ in the last bit, so the tie rule never runs | Sort counts per row, then use `CLOGC` and exact `==` (§4.4) |
| The same NumPy code gives different floats on different versions | NumPy pinned exactly; version recorded in `meta.numpy` |
| `uint8` overflow in `table + 243*row` | Cast to int32 before adding the offset; encode patterns in int16, cast last |
| `bincount` output too short for `reshape` | `minlength=243*k`, with a unit test |
| Float floor false alarm (3.42116 < 3.4212) | Integer `total_guesses >= 7920` (§4.10) |
| Repeated-letter feedback bugs | Left-to-right yellow supply (§4.1); load probes; all-pairs check against A; Selby replay; the benchmark referee is A's `feedback` |
| **Stale table** after a word-list or builder change | The fingerprint covers the lists, `patterns.py` and the format version, so the file name changes (§4.2) |
| **Partly written table** from a crash or concurrent build | Temporary file + `os.replace`; manifest written last as the "complete" marker |
| **Corrupt table** on disk | `matrix_sha256` and probes on every load, with rebuild on mismatch |
| **Table layout mismatch** between partners | The bot never loads A's file; the format has one definition (§3.2); A's code is checked through `feedback` itself |
| **Cache directory can't be written** | Build in memory, warn, and continue |
| Accidental writes to the shared table | Memory map opened read-only |
| Set or dict iteration order | Sorted tuples and arrays only; dicts used only for lookup |
| `hash()` randomization | SHA-256; subprocess test with two values of `PYTHONHASHSEED` |
| A random generator with state | None exists in `bot/`; tests use an explicit `random.Random(1234)` |
| State leaking between games | Rebuild from the history every call; an explicit, bounded memo, tested on and off; no `lru_cache` on methods |
| Multiprocessing reorders results | `Executor.map` order, a final sort, and only the parent writes |
| Timestamps or timings in the hashed results | They live only in `meta` |
| Memory blowups: `(G, A, 5)` broadcast, or a 30 M-cell int64 offset array | Chunked build (512 rows) and chunked partition (2048 rows) |
| Every worker loads its own 30 MB | `mmap_mode="r"` |
| Bot loops forever | It can't repeat a guess (§4.6); `max_turns` cap; capped games reported as `unsolved` |
| Event loop blocked; slow first move | `asyncio.to_thread`; warm-up; history frozen into a tuple |
| The bot wins every tie on speed | Equal guesses is a draw; time is never compared (§9.1) |
| Greedy's gap to 3.4212 mistaken for a bug | Documented (§4.6); the floor test proves we never go below it |

---

## 13. Trade-offs

| Chosen | Alternative | Why |
|---|---|---|
| **The bot side owns the table, built by B's code** | Load A's table, as the proposal listed | The bot is the table's only user. Owning it removes any cross-team file format at runtime. Independence is kept, because the all-pairs check compares it with A's `feedback`, which is exactly the proposal's claim. A's server needs only `feedback` per guess. *Decided; tell A and note it in the README.* |
| Stateless `next_guess` that rebuilds from the history | A per-game object that narrows incrementally | Under 1 ms per call, and in return no hidden state, safe for concurrent games, and an exact match for the interface |
| Dense G × A uint8 table, memory-mapped `.npy` | An A × A table plus on-the-fly patterns; `.npz`; pickle | `all` needs every row. `.npz` can't be memory-mapped. Pickle is unsafe. |
| Validate the table on every load (~75 ms) | Trust the file name | Catches damage on disk, the one failure a file name can't |
| Sort counts, then exact `==` | Integer-only scoring; an epsilon | A one-line fix for the real cause, which is the order of the sum |
| Strategy `Protocol`s + small registries | `if` chains; abstract base classes | One class per option, and each is testable alone |
| Entropy graded; `worst_case` ungraded | Grade both scorers | That is what the proposal says (§0.2) |
| Thread executor in the server | Process executor | Moves take milliseconds; switching later is one line |
| Opener cached in memory | `openers.json` on disk | ~1 s once per process |
| SHA-256(seed, history) baseline | A seeded random generator | No state; stable across versions, game orders and processes |
| A's `feedback` as the benchmark referee | B's table | A free end-to-end cross-check |
| A draw on equal guesses (decided) | A time tiebreak; a bot delay | Arrival order can't matter; the bot wins only by guessing well |
| Committed word lists, Selby tree and results | Download or regenerate at grading time | No network; graders compare against the committed `results_sha256` |
| Seeded sampling tests | Hypothesis | No new dependency |

**Gold-plating, cut first if time runs short:**
1. `--workers` for the benchmark (the all-pairs check keeps its workers)
2. `worst_case` benchmark runs
3. the async heartbeat test
4. ending a decided race early
5. the "greedy strictly worse than optimum" pinned list
6. `bot.patterns clean`

**Never cut** — the proposal's claims depend on these:
- the floor
- the determinism and committed-results checks
- beating the baseline
- the all-pairs check
- the Selby replay
- the bot-matches-benchmark integration test

---

## 14. Build order (one week)

1. **Day 1:**
   - Tell A the decisions: the bot builds the table (§13), and equal guesses is a draw (§9.1).
   - Tell A that filtering comes off A's list as well (§0.1).
   - Agree with A on the `feedback` function signature.
   - Check the word lists against the gists and fill in `SOURCES.md`.
   - Commit `RandomCandidateBot`, a minimal `bench`, `check.sh` and the hand-written tests, then tag `start`.
2. **Day 2:**
   - `WordLists` and `bot/patterns.py`: `feedback_b`, `compute_patterns`, and the robust `load` with its tests.
   - Generate the Selby tree.
3. **Day 3:**
   - `CandidateFilter`, `partition_counts`, the scorers, `pick_best` and `GreedyBot`.
   - The unit, brute-force, property and determinism tests.
4. **Day 4:**
   - The full `bench`: canonical JSON, `verify`, `summary`.
   - The full runs and the commits to `results/`.
   - `DECISIONS.md` D2.
5. **Day 5:**
   - `checks/`: all-pairs, Selby replay, reference ranker.
   - The mutation study and `DECISIONS.md` D4.
6. **Days 6–7:**
   - Finalize the message format with A (§9.4), then write `BotClient` to match it.
   - `next_guess_async`, and the integration tests with A (§9.5).
   - Demo rehearsal and the README.
   - Gold-plating only if time is left.
