# Plan 17: Test the intraday picker against random picks — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Find out whether `intraday.pick`'s 3 shares do better than random Nifty 100 shares, and which of its rules help.

**Architecture:**
- A new module, `stock_research/picker_test.py`, replays the 6 live long rules **once per (share, day)** on the saved 5-minute prices and keeps each share-day's trade results.
- Every group is then just a choice of shares per day: the picker, 200 random draws, all shares, and the picker with one rule off. So the 200 draws cost almost nothing.
- `intraday.pick` gains an `off=` switch for the one-rule-off runs. It stays unchanged when the switch is not passed.
- The result is saved in `research.db` and shown on the Practice page with a background Run button.

**Tech Stack:** Python 3, pandas, numpy, SQLite, Streamlit 1.68 AppTest, pytest.

**Spec:** `docs/superpowers/specs/2027-01-01-intraday-picker-test-design.md`

## Global Constraints

- **Same rules as live:**
  - strategies `intraday.STRATEGIES` (the 6 longs)
  - plans from `intraday.plans(sym, prior, capital)` with `shorts=False`
  - results from `intraday.replay`
  - only `target`, `stop` and `time` trades count
  - capital `paper.account()["start"]`
- **No look-ahead:** the picker and the plans see only daily prices before the day (`practice._before`). `pick` gets `now=datetime.combine(day, time(9, 0))`.
- **Random draws:**
  - 200 per day, drawn with `random.Random(SEED)`, where `SEED = 17`
  - 3 shares, one per sector, drawn from the same day's shares that have 5-minute prices and at least 20 prior daily bars
  - no range or setup filter
- **Verdict:**
  - Fewer than 40 days or 100 picker trades gives `"not enough days yet"`.
  - Otherwise the result is `"passed"` only if **both** of these hold; if not, it is `"no better than random"`:
    - the picker's average R is above the median draw's average R in **both halves** (split at the middle day)
    - the picker beats ≥ 80% of the draws overall
- A rule whose removal raises average R by more than 0.02 R is flagged `"this rule hurts"`.
- **Data sources:**
  - 5-minute prices from `intraday.load_5m` only. The test never downloads bars.
  - daily prices from `market_data.load_prices`
  - members and sectors from `scanner.members("nifty100")` plus their `industry`
- **The live picker and live plans are unchanged.**
- **Never places orders.**
- Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`, never piped into a commit chain.

## Review Focus

1. **A day where some shares have no 5-minute prices:** the random draws and "all shares" use only the shares that have prices; the picker's missing share simply adds no trades. Nothing crashes.
2. **A sector with only one share:** the random draw never repeats it and never loops forever. A day with fewer than 3 sectors draws as many as exist.
3. **Look-ahead:** the picker on day D must not use D's daily bar. Test with a D bar that would change the pick.
4. **`pick(...)` without `off`** gives exactly today's picks, because the live morning plan relies on it.
5. **Reruns give the same numbers,** because the seed is fixed and draws follow sorted symbol order.

---

### Task 1: `intraday.pick` with one rule off

**Files:**
- Modify: `stock-research/stock_research/intraday.py`
- Test: `stock-research/tests/test_intraday.py`

**Interfaces:**
- Produces: `pick(frames, sectors, n=3, now=None, off: str | None = None) -> list[str]`, where `off` is one of `"range"`, `"setup"`, `"turnover"` or `"sector"`:
  - `range`: skip the 1.5–4% band.
  - `setup`: every share ranks as if it had no setup.
  - `turnover`: ties are broken by symbol instead of rupees traded.
  - `sector`: no one-per-sector limit.
  - An unknown value raises `ValueError`.

- [ ] **Step 1: Write the failing tests:**
  - `test_pick_off_range_keeps_a_wild_share`: a share with a 6% average range is picked only with `off="range"`.
  - `test_pick_off_sector_allows_two_banks`: two top-turnover shares in the same sector both get picked only with `off="sector"`.
  - `test_pick_off_setup_and_turnover_change_the_order`: one case each.
  - `test_pick_rejects_an_unknown_off`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_intraday.py -q`. Expected: the new tests FAIL (unexpected keyword).
- [ ] **Step 3: Implement.** Add the parameter and four `if` checks inside the existing loop and sort key. The `off=None` path stays byte-for-byte the same logic.
- [ ] **Step 4: Run** the file, then the suite. Expected: PASS, with the existing pick tests unchanged.
- [ ] **Step 5: Commit** `"Intraday picker: switch off one rule at a time, for testing"`.

### Task 2: The picker test

**Files:**
- Create: `stock-research/stock_research/picker_test.py`
- Test: `stock-research/tests/test_picker_test.py`

**Interfaces:**
- Consumes: `intraday.pick(..., off=)` from Task 1.
- Produces:
  - `results(symbols, bars_fn=None, daily_fn=None, capital=None) -> dict[(date, str), list[float]]`: the R of every closed trade, per share-day.
  - `run(symbols, sectors, bars_fn=None, daily_fn=None, capital=None, draws=200) -> dict`. The dict holds:
    - `groups`: `{"picker" | "random" | "all" | "off_range" | "off_setup" | "off_turnover" | "off_sector": {avg_r, trades, win_rate}}`. For `random`, these are the medians across the draws.
    - `beats`: the share of draws the picker beats, from 0 to 1.
    - `halves`: `{"first": {picker, median}, "second": {picker, median}}`.
    - `hurts`: a list of the rule names flagged "this rule hurts".
    - `verdict`, `days`, `split_day`, `at`.

    The dict is saved to table `picker_test (key TEXT PRIMARY KEY, at TEXT, stats TEXT)` under the key `"last"`.
  - `record() -> dict | None`.

- [ ] **Step 1: Write the failing tests** (tiny injected bars and daily frames, 6–8 shares across 3–4 sectors):
  - `test_each_share_day_is_replayed_once`: count `intraday.replay` calls. It must equal (share-days × plans), not × draws.
  - `test_picker_uses_only_the_days_before`: a D-day daily bar that would change the pick does not change it.
  - `test_random_draws_are_one_per_sector_and_repeatable`: two runs give identical `groups["random"]`, and no draw holds two shares of one sector.
  - `test_a_sector_with_one_share_and_a_day_with_two_sectors_do_not_hang`.
  - `test_missing_5m_prices_for_a_picked_share_adds_no_trades`.
  - `test_verdict_not_enough_days_below_40_days`.
  - `test_verdict_passed_only_when_both_halves_and_80_percent` (with injected `results`: one case passes, one fails on a half, one fails on 80%).
  - `test_a_rule_whose_removal_helps_is_flagged`.
  - `test_record_returns_the_saved_run` (uses the conftest-isolated `research.db`).
- [ ] **Step 2: Run** `tests/test_picker_test.py`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.**
  - `results` loads bars and daily prices in parallel with `ThreadPoolExecutor(practice.DOWNLOADS)`, keeping results in their original order. It then replays, like `course_test`, with longs only and no filters.
  - `run` works out the picker's choice per day by calling `pick` on the frames cut with `_before`. Its average R is the mean over the chosen share-days' trades.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Picker test: the 3 picks against 200 random draws, all shares, and one rule off"`.

### Task 3: Practice page section and background job

**Files:**
- Modify: `stock-research/stock_research/swing_jobs.py` (`picker_start()`, kind `"picker"`), `stock-research/stock_research/practice_view.py`, `stock-research/README.md`
- Test: `stock-research/tests/test_practice_view.py`

**Interfaces:**
- Consumes: `picker_test.run`, `picker_test.record`.
- Produces: `swing_jobs.picker_start() -> bool`, which passes the Nifty 100 symbols and their `industry` as sectors.

- [ ] **Step 1: Write the failing AppTest tests:**
  - With no record, the intraday section shows "Is the picker any good?" and a "Run it" button.
  - With a saved record, a table shows the rows Picker, Random (median of 200), All shares, with the columns Avg R, Trades and Win rate. The caption "better than N% of random picks" appears along with the verdict text.
  - With `verdict == "not enough days yet"`, that text shows with the day count.
  - The one-rule-off table marks hurt rules "this rule hurts".
  - With a record older than 30 days, the monthly reminder shows.
  - While the job is running, the running note shows.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement,** following `_course()`'s pattern (job status, reminder, `placeholder=""` on dataframes). Add the limits caption and the "not a licensed advisor" line. Add a README line.
- [ ] **Step 4: Run** the view tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Practice page: is the intraday picker any good?"`.

### Final checks (no code)

- Run the real test on the 61+ saved days. Show the user the table, the rank among random draws, the verdict and the one-rule-off results **before merging**. No rule changes after seeing them.
- Live-check the Practice page. Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately.
