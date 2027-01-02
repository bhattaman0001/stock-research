# Plan 19: Load years of intraday history into bars.db — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Years of checked 5-minute bars for the Nifty (2017 → today) and about 100 F&O shares (about 2013/2017 → Feb
2023) in a separate `data/bars.db`, read by `intraday.load_5m`. Then rerun the intraday tests on them with no rule
changes.

**Architecture:**
- A new module, `stock_research/history.py`, does four jobs:
  - it lists the source files and their sizes (for your approval)
  - it downloads only approved files into `data/imports/`
  - it turns 1-minute rows into 5-minute bars, cleans them and checks them against our daily prices
  - it writes one compressed row per symbol per day into `data/bars.db`
- `intraday.load_5m` joins the history with the app's own saved days, and the saved day wins.
- The tests gain a "shares with bars that day" universe for history days.
- The Practice page shows an import report and the periods each test used.

**Tech Stack:** Python 3, pandas, numpy, SQLite (WAL), zlib, urllib, Streamlit 1.68 AppTest, pytest.

**Spec:** `docs/superpowers/specs/2027-01-02-intraday-history-design.md`

## Global Constraints

- **Sources, fixed:**
  - `NIFTY_REPO = "technovusin/nifty50-historical-data"`: the files are `1min/<year>/NIFTY50_1min_<YYYY or YYYY-MM>.csv`,
    with the columns `Epoch,Timestamp,Open,High,Low,Close`, timestamps at the **start** of each minute, in IST.
  - `SHARES_REPO = "aeron7/nifty-banknifty-intraday-data"`: `.txt` files with the rows
    `SYMBOL,YYYYMMDD,HH:MM,O,H,L,C,V,OI` and timestamps at the **end** of each minute.
    - The folders are either month bundles (`<year>/<MON>/<bundle>/<bundle>/<SYM>.txt`) or day folders
      (`<year>/<MON>/<DDMON>/<DDMON>/<SYM>.txt`).
    - Files ending `_F1`/`_F2` (futures) are skipped, along with commodity, currency and option folders.
- **Downloads:**
  - only through `raw.githubusercontent.com`, into `data/imports/<repo-name>/`, mirroring the repo path
  - never cloned, nothing run
  - each file is downloaded once (kept if present)
  - **no download starts without the user's yes on the printed list and total size**
- **Only symbols that matter are downloaded:** every symbol that was ever a Nifty 200 member (`members.py` plus
  `renames()`), plus `NIFTY`, `BANKNIFTY` and `INDIAVIX`.
- **The 5-minute bars:**
  - labelled at the bar's start, at 09:15, 09:20 … 15:25
  - built from minutes 09:15–15:29 only
  - aeron7 minutes are shifted back 1 minute first, so 09:16 becomes 09:15
  - O = the first open, H = the max, L = the min, C = the last close, V = the sum
  - a day must have at least 70 of its 75 bars, or it is left out (reason `short_day`)
- **Storage:**
  - `data/bars.db`, in WAL mode
  - the table `bars (symbol TEXT, day TEXT, source TEXT, data BLOB, PRIMARY KEY (symbol, day))`, where `data` is
    `zlib.compress` of the same JSON `load_5m` reads today
  - the table `history_runs (at TEXT, source TEXT, report TEXT)`
  - `config.BARS_DB = DATA_DIR / "bars.db"`, isolated in conftest like the other databases
- **Adjusting and checking:**
  - Prices before a break in `market_data.ADJUSTMENTS` are multiplied by its factor, and volume is divided by it.
  - Each day's close from the 5-minute bars is compared with the daily close we hold (`market_data.load_prices`,
    adjusted). Anything more than 1% off is left out (`daily_mismatch`).
  - A run of 3 or more mismatched days that share one steady ratio is reported as a **possible uncovered split**
    (symbol, date, ratio). It is never applied automatically.
  - The glitch filter applies through the daily comparison.
  - A symbol missing from our daily prices gets its daily prices downloaded with `market_data.update_prices` first.
    It is left out if that fails (`no_daily`).
- **Reading:** `intraday.load_5m(symbol)` returns the history rows joined with `bars_5m`. On a day in both, `bars_5m`
  wins. The output is unchanged for days that exist only in `bars_5m`.
- **Which shares count on a history day:** the symbols that have bars that day (aeron7's F&O list), mapped to current
  names. On the app's own saved days, the list is as it is today.
- **Rules are unchanged:** no strategy constants change, and every test keeps its fixed rules and its pass rules.
- **Never places orders.** Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`.

## Review Focus

1. **A minute-stamp shift that is off by one** would move every bar's open and close. A test pins 09:16 → the 09:15
   bar for aeron7, and 09:15 → the 09:15 bar for the Nifty.
2. **A split inside the history that `ADJUSTMENTS` lacks** must be left out and reported, never silently used. A test
   with a 1:1 bonus checks this.
3. **A symbol that was renamed** (for example `TATAGLOBAL` → `TATACONSUM`) is stored under its current name and checked
   against the current name's daily prices.
4. **`load_5m` on a day present in both sources** returns the app's own bars, byte for byte. The existing
   `load_5m` tests still pass.
5. **A history day with very few shares** (early years) still runs the tests without errors. The picker and the random
   draws shrink to what exists.

---

### Task 1: bars.db and load_5m joining

**Files:**
- Modify: `stock-research/stock_research/config.py` (`BARS_DB`), `stock-research/stock_research/storage.py`
  (`enable_wal` also covers `BARS_DB`), `stock-research/stock_research/intraday.py` (`load_5m`),
  `stock-research/tests/conftest.py` (isolate `BARS_DB`)
- Create: `stock-research/stock_research/history.py` (the storage part: `_connect()`, `save(symbol, day, source, bars)`,
  `load(symbol) -> pd.DataFrame`)
- Test: `stock-research/tests/test_history.py`, `stock-research/tests/test_intraday.py`

- [ ] **Step 1: Write the failing tests:**
  - `save` then `load` round-trips a day's bars exactly (floats).
  - `load_5m` joins history days with saved days, in date order.
  - On a shared day, the saved bars win.
  - With an empty history, `load_5m` is unchanged.
  - conftest keeps tests away from the real `bars.db`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files and the suite. Expected: PASS, with the golden tests unchanged.
- [ ] **Step 5: Commit** `"History: a separate bars.db, joined into load_5m with the app's own days winning"`.

### Task 2: Turning minutes into checked 5-minute bars

**Files:**
- Modify: `stock-research/stock_research/history.py`
- Test: `stock-research/tests/test_history.py`

**Interfaces:**
- Produces:
  - `parse_nifty(text) -> pd.DataFrame`, parsing the 1-minute rows (index = the IST start time)
  - `parse_aeron(text) -> pd.DataFrame`, which shifts stamps back 1 minute and drops rows outside 09:15–15:29
  - `to_5m(minutes) -> dict[date, pd.DataFrame]`, which keeps only days with at least 70 bars
  - `adjust(symbol, bars_by_day) -> dict`, which applies `ADJUSTMENTS`
  - `check(symbol, bars_by_day, daily) -> (kept: dict, left_out: list[{day, reason}], splits: list[{symbol, day, ratio}])`

- [ ] **Step 1: Write the failing tests:**
  - For aeron7, 09:16 → the 09:15 bar, a 09:08 pre-open row is dropped, and 15:30 is dropped. For the Nifty, 09:15 →
    the 09:15 bar.
  - The 5-minute O, H, L, C and V values match hand-worked numbers.
  - A day with 60 bars is left out as `short_day`.
  - An `ADJUSTMENTS` break scales the prices before it and divides the volume.
  - A day whose close is 2% off the daily close is left out as `daily_mismatch`.
  - Five days at a steady 0.5 ratio produce one reported split and are left out.
  - Duplicate rows (the same minute twice) keep one.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"History: minutes to checked 5-minute bars, with adjustments and split reports"`.

### Task 3: Listing, the approved download, and the import

**Files:**
- Modify: `stock-research/stock_research/history.py`, and `stock-research/stock_research/reference/renames.csv`
  (additions needed by the old names found, each with a note)
- Test: `stock-research/tests/test_history.py`

**Interfaces:**
- Produces:
  - `listing(source) -> list[{path, size, symbol}]`, built from the GitHub tree API (the contents API per folder where
    the tree is truncated) and keeping only the wanted symbols and non-futures files
  - `download(files, get=None) -> dict`, giving the counts downloaded, kept and failed
  - `import_source(source, get=None) -> dict`, which reads the downloaded files, runs Task 2 and saves to `bars.db`.
    Its report (symbols, days kept, days left out by reason, reported splits, period) is saved to `history_runs`.
- A one-off command, `python -m stock_research.history list|download|import <nifty|shares>`. `download` refuses unless
  run with `--yes` after `list`.

- [ ] **Step 1: Write the failing tests** (the network is injected):
  - The listing keeps `INFY.txt` and skips `INFY_F1.txt` and `CRUDEOIL_F1`.
  - The listing walks both folder shapes.
  - `download` skips files already present and counts one failing file without stopping.
  - `import_source` saves the kept days and writes a report.
  - Old names are saved under current names.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"History: list, approved download and import of the two repos"`.

### Task 4: History days in the tests

**Files:**
- Modify: `stock-research/stock_research/picker_test.py`, `stock-research/stock_research/rules_search.py`,
  `stock-research/stock_research/practice.py` (`course_test`), `stock-research/stock_research/options.py`
  (`estimated_test`), and `stock-research/stock_research/swing_jobs.py` (each job uses every symbol with bars)
- Test: the matching test files

**Interfaces:**
- Produces: `history.symbols() -> list[str]` (every symbol in `bars.db`).
  - The `*_start` jobs pass `sorted(set(nifty100) | set(history.symbols()))`.
  - On each day, a test uses only the symbols with bars that day. This is already true because the loaders skip
    missing share-days.
  - Each record gains `"periods": [[first, last], ...]`, the runs of days actually used.
- [ ] **Step 1: Write the failing tests:**
  - With injected history, a share that exists only in history is used on its days and never on others.
  - The random draws on a day with 2 shares draw 2.
  - `periods` shows a gap as two runs.
  - The options estimated test uses history Nifty days when present.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Tests use the history days, with the shares that traded each day"`.

### Task 5: Page and README

**Files:**
- Modify: `stock-research/stock_research/practice_view.py`, `stock-research/README.md`, and `AGENTS.md` (the bars.db
  line)
- Test: `stock-research/tests/test_practice_view.py`

- [ ] **Step 1: Write the failing AppTest tests:**
  - The Scoreboard shows an "Intraday history" note: for each source, the symbols, the days kept and left out (by
    reason), reported splits, and the period.
  - Each test section's caption names the periods used and states the gap.
  - The known limits and the "not a licensed advisor" line are present.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement,** and add the README and AGENTS.md lines.
- [ ] **Step 4: Run** the view tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Practice page: the intraday history and the periods each test used"`.

### Final checks (no code)

- **Stage 1 (Nifty):**
  - `list nifty`: show the files and the total size (about 60 MB), then **wait for the user's yes**
  - `download --yes`, then `import`
  - show the report, then rerun the options estimated test and show the result
- **Stage 2 (shares):**
  - `list shares`: show the file count and total size, then **wait for the user's yes**
  - download, then import
  - show the report: days kept and left out, and any reported splits, each of which gets a line in `ADJUSTMENTS` only
    after checking it against NSE's corporate actions, followed by a rerun
  - rerun the picker test, the rules search and the course ideas, and show them **before merging**
- Live-check the page. Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately.
