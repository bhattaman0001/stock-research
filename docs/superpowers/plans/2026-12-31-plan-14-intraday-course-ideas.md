# Plan 14: Intraday course ideas (volume, trend, 1:1 skip, shorts), tested on Yahoo's 60 days — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Test four intraday ideas from the beginner course (volume confirmation, trend filter, skip when reward < 1R, short
selling) on Yahoo's last 60 days of 5-minute bars. Rules are fixed first. Show the results on the Practice Scoreboard.

**Architecture:**
- `intraday.py` gets a `side` on every plan (`"long"` / `"short"`), six mirror short plans, and three pure filter helpers.
  `replay` takes optional filter switches. With none given, results are exactly as today.
- `practice.py` gets `course_test()`, which runs seven configurations over the same bars, splits the days into two halves, judges
  each filter, and saves the result.
- `practice_view.py` shows the table and a run button.

**Tech Stack:** Python 3, pandas, numpy, yfinance (5-minute, 60 days), SQLite via `storage.connect`, Streamlit 1.68 AppTest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-31-intraday-filters-and-shorts-design.md`

## Global Constraints

- **Fixed constants, never tuned after results:**
  - `VOL_BARS = 20`: volume above the mean of the 20 bars before the entry bar.
  - `TREND_EMA = 50`: the share's and the Nifty 50's daily close against their own 50-day EMA, from closes before the day.
  - `LEVEL_MIN_R = 1.0`: skip if the nearest level in the trade's direction is closer than 1 × risk.
  - Gap 0.5% (existing).
  - `RR = 2.0`, `EXIT = "15:15"`, `RISK = 0.005`, `MIN_STOP = 0.005`, `SLIPPAGE = 0.0005` (existing).
- **Levels for the skip rule:** yesterday's high and low, pivot P, R1, S1, R2, S2 (classic pivots from yesterday's high, low and
  close).
- **Shorts:**
  - Entry = raw × (1 − SLIPPAGE). The stop is at least `MIN_STOP` above the entry.
  - Target = entry − 2 × risk. Stop first if a bar touches both. Exit at 15:15 = that bar's open × (1 + SLIPPAGE).
  - Costs: `intraday.costs(buy_value=qty × exit, sell_value=qty × entry)`. STT goes on the short's sale.
  - P&L = qty × (entry − exit) − costs.
- **Judging:**
  - The days are split at the middle trading day into a first half and a second half.
  - A filter passes for a strategy only if its average R beats the baseline in **both** halves and it has ≥ 30 trades over the
    60 days. Under 30 trades: "too few to judge".
- **Practice planning is unchanged.** No live plan uses a filter or a short until you decide after the results.
- **Never places orders.** Data: Yahoo only, this plan.
- Tests: `cd stock-research && .venv/bin/python -m pytest -q`, run on its own (not piped into `&&`), stays green.

## Review Focus

1. A day with no Yahoo volume (all zeros): rule 1 must not trade, and must not crash on a mean of zero.
2. The first day of the 60, where fewer than 20 earlier bars exist: the average uses what exists, with at least 5 bars, or else no
   entry.
3. A short whose stop and target sit in one bar: the stop counts first, as for longs.
4. `replay(plan, bars, prev_close)` called the old way: byte-identical results to today (practice history must not change).
5. A share with no Nifty data for a day (index missing): trend = "mixed", meaning no trade, not an error.

---

### Task 1: Short plans and the short side of replay

**Files:**
- Modify: `stock-research/stock_research/intraday.py`
- Test: `stock-research/tests/test_intraday.py`

**Interfaces:**
- Produces:
  - `SHORTS = ("orb_s", "pdl_s", "vwap_s", "gap_s", "nr7_s", "pivot_s")` and `NAMES`/`RULES` entries for each, for example
    "Opening range breakdown (short)".
  - `plans(symbol, daily, capital, shorts=False) -> list[dict]`. Every plan carries `side`. With `shorts=True` it returns the
    six shorts after the six longs.
  - New `kind` values for `_entry`: `"orb_low"`, `"below"`, `"vwap_down"`, `"gap_down"`, `"touch_down"`, mirroring `"orb"`,
    `"above"`, `"vwap"`, `"gap"`, `"touch"`.
  - `replay` follows the plan's `side`. Every result key stays the same.

- [ ] **Step 1: Write the failing tests** (in `tests/test_intraday.py`, using the existing `_bars` and `_flat_open` helpers):

```python
def _splan(key, daily=None, capital=1_000_000):
    return next(p for p in it.plans("ABC", daily if daily is not None else _daily(), capital, shorts=True) if p["strategy"] == key)

def test_short_orb_sells_below_the_opening_range_low():
    path = _flat_open() + [(99.6, 99.7, 99.1, 99.2)]                                    # 9:30 breaks 99.5
    r = it.replay(_splan("orb_s"), _bars(path), prev_close=100.0)
    assert r["entry_time"] == "09:30" and r["entry"] == pytest.approx(99.5 * (1 - it.SLIPPAGE)) and r["stop"] > r["entry"]

def test_short_target_is_two_r_below_and_pays_when_price_falls():
    path = _flat_open() + [(99.6, 99.7, 99.1, 99.2)] + [(99.0, 99.0, 95.0, 95.5)]
    r = it.replay(_splan("orb_s"), _bars(path), prev_close=100.0)
    assert r["status"] == "target" and r["pnl"] > 0 and r["r"] > 1.5

def test_short_stop_first_when_a_bar_touches_both():
    path = _flat_open() + [(99.6, 99.7, 99.1, 99.2), (99.2, 200, 1, 99)]
    assert it.replay(_splan("orb_s"), _bars(path), prev_close=100.0)["status"] == "stop"

def test_short_costs_put_stt_on_the_entry_sale():
    path = _flat_open() + [(99.6, 99.7, 99.1, 99.2)]
    r = it.replay(_splan("orb_s"), _bars(path), prev_close=100.0)                         # closes at 15:15
    assert r["costs"] == pytest.approx(it.costs(r["qty"] * r["exit"], r["qty"] * r["entry"]))

def test_long_plans_unchanged_without_shorts():
    assert [p["strategy"] for p in it.plans("ABC", _daily(), 1_000_000)] == list(it.STRATEGIES)
    assert all(p["side"] == "long" for p in it.plans("ABC", _daily(), 1_000_000))
```

  Add one test per remaining short (`pdl_s`, `vwap_s`, `gap_s`, `nr7_s`, `pivot_s`), each mirroring its long test already in the
  file. Use the same path with prices reflected around 100, so 100 + x becomes 100 − x.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_intraday.py -q`. Expected: the new tests FAIL (no `shorts=`
  keyword); the old ones still pass.
- [ ] **Step 3: Implement.** Mirror each plan's levels:
  - `pdl_s`: entry yesterday's low, stop at yesterday's high or yesterday's low + 0.5 × ATR, whichever is lower.
  - `nr7_s`: yesterday's low, stop at most 1% above it.
  - `pivot_s`: R1 = 2P − L, stop R1 + 0.25 × ATR.
  - `gap_s`: opens ≥ 0.5% below yesterday's close and stays below it until 9:30.
  - `vwap_s`: falling VWAP, a pop to VWAP that closes back below it.

  In `replay`, branch on `side` for slippage direction, stop/target tests (`high >= stop`, `low <= target`), the costs argument
  order and the P&L sign. `kept_plan`: bought back at the stop or better.
- [ ] **Step 4: Run** the file, then the whole suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Intraday: mirror short plans and the short side of replay"`.

### Task 2: The three filters

**Files:**
- Modify: `stock-research/stock_research/intraday.py`
- Test: `stock-research/tests/test_intraday.py`

**Interfaces:**
- Produces:
  - `volume_ok(bars: pd.DataFrame, history: pd.DataFrame | None = None) -> np.ndarray[bool]`. Each bar's volume is compared
    with the mean of the `VOL_BARS` bars before it (history first, then the day). It needs at least 5 bars before it, and a
    mean > 0.
  - `trend(share_daily: pd.DataFrame, nifty_close: pd.Series) -> str` returns `"up"`, `"down"` or `"mixed"`, from the last
    close of each against its `TREND_EMA` EMA.
  - `levels(daily: pd.DataFrame) -> list[float]` gives yesterday's high and low, plus P, R1, S1, R2, S2.
  - `level_skip(entry: float, risk: float, side: str, lv: list[float]) -> bool` is True when a level sits strictly between the
    entry and 1R in the trade's direction.
  - `replay(plan, bars, prev_close, vol_ok=None, skip_levels=None)`:
    - `vol_ok` (array) limits the bars an entry may happen on.
    - `skip_levels` (list) makes a found entry return status `"skipped_level"`, which counts as no trade.

- [ ] **Step 1: Write the failing tests:**

```python
def test_volume_filter_waits_for_a_bar_above_its_20_bar_average():
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 101.0, 100.7, 100.9)])
    b["volume"] = 1000.0
    b.iloc[16, b.columns.get_loc("volume")] = 5000.0                                     # 9:31 is the first heavy bar
    r = it.replay(_plan("orb"), b, prev_close=100.0, vol_ok=it.volume_ok(b))
    assert r["entry_time"] == "09:31"

def test_no_volume_means_no_entry_and_no_crash():
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8)]).assign(volume=0.0)
    assert it.replay(_plan("orb"), b, prev_close=100.0, vol_ok=it.volume_ok(b))["status"] == "not_triggered"

def test_trend_needs_the_share_and_the_nifty_on_the_same_side():
    up, down = _daily(n=80, close=100.0), _daily(n=80, close=100.0)
    up.iloc[-1, up.columns.get_loc("close")] = 120.0
    down.iloc[-1, down.columns.get_loc("close")] = 80.0
    assert it.trend(up, up["close"]) == "up" and it.trend(down, down["close"]) == "down"
    assert it.trend(up, down["close"]) == "mixed" and it.trend(up, pd.Series(dtype=float)) == "mixed"

def test_skip_when_a_level_is_closer_than_one_r():
    assert it.level_skip(100.0, 1.0, "long", [100.5, 103.0])                             # 0.5R above: skip
    assert not it.level_skip(100.0, 1.0, "long", [101.5])                                # 1.5R: keep
    assert it.level_skip(100.0, 1.0, "short", [99.4])                                     # mirror

def test_replay_called_the_old_way_is_unchanged():
    p, b = _plan("orb"), _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 103, 100.7, 102.9)])
    assert it.replay(p, b, prev_close=100.0) == it.replay(p, b, prev_close=100.0, vol_ok=None, skip_levels=None)
```

- [ ] **Step 2: Run** the file. Expected: the five new tests FAIL.
- [ ] **Step 3: Implement.** `_entry` gains an `ok` mask (default all True). Each kind ignores bars where `ok` is False, so a
  breakout waits for the first qualifying bar.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Intraday: volume, trend and 1:1 skip filters (off unless asked)"`.

### Task 3: The seven-run test, judged in two halves

**Files:**
- Modify: `stock-research/stock_research/practice.py`
- Test: `stock-research/tests/test_practice.py`

**Interfaces:**
- Consumes: Tasks 1–2; `practice._yahoo_5m`; `market_data.load_prices("^NSEI")`.
- Produces:
  - `RUNS = ("baseline", "volume", "trend", "skip", "shorts", "long_all", "all")`
  - `course_test(symbols, bars_fn=None, daily_fn=None, nifty=None, capital=None) -> dict`. It returns
    `{run: {strategy: {"trades", "wins", "avg_r", "worst_r", "first": {"trades", "avg_r"}, "second": {...}}}}` plus
    `"verdict": {run: {strategy: "passed" | "did not help" | "too few to judge"}}` for the filter runs `volume`, `trend`, `skip`,
    `long_all` (each judged against baseline) and `all` (judged against baseline, longs plus shorts per strategy).
    `"days"` and `"split_day"` are included.
  - The result is saved to table `practice_course_test (key TEXT PRIMARY KEY, at TEXT, stats TEXT)`.
  - `course_record() -> dict` returns the saved result, or `{}` if none.
- `shorts` runs the six shorts with the trend rule only (shorts only on "down" days). `long_all` = longs with volume + trend +
  skip. `all` = longs and shorts with all three filters.

- [ ] **Step 1: Write the failing tests:**
  - With injected `bars_fn`/`daily_fn`/`nifty`, `course_test` returns every run in `RUNS`, with both halves split at the middle
    day.
  - A filter that only removes losing trades is `"passed"` when the trade counts are ≥ 30. Build a fake where the volume filter
    drops the losing entries.
  - Under 30 trades it is `"too few to judge"`.
  - A filter that helps in only one half is `"did not help"`.
  - `course_record()` reads back what was saved.
  - The baseline run's trades equal `replay_test`'s trades on the same inputs (same code path).
- [ ] **Step 2: Run** `tests/test_practice.py`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
  - Volume history for a day = the previous day's bars from the same 60-day frame.
  - Trend uses `_before(daily, day)` and the Nifty closes before the day.
  - Levels come from `_before(daily, day)`.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Practice: test the course's four ideas in seven runs, judged in two halves"`.

### Task 4: Scoreboard table and run button

**Files:**
- Modify: `stock-research/stock_research/practice_view.py`, `stock-research/stock_research/swing_jobs.py`,
  `stock-research/README.md`
- Test: `stock-research/tests/test_practice_view.py`

**Interfaces:**
- Consumes: `practice.course_test`, `practice.course_record`, `swing_jobs._start`.
- Produces: `swing_jobs.course_start() -> bool`. It runs `course_test` on Nifty 100 members in the background (about 100 Yahoo
  downloads).

- [ ] **Step 1: Write the failing AppTest tests:**
  - With no record, the Scoreboard tab shows "Run the course-ideas test" (key `course_run`), and clicking it calls
    `course_start` (monkeypatched).
  - With a saved record, a table titled "60-day test of the course's ideas" has columns Run, Strategy, Trades, Average R
    (first 30 days), Average R (last 30 days), Average R, Worst R, and Verdict.
  - The caption mentions "Yahoo", "60 days", "both halves", "assumes every short can be placed" and "not a licensed advisor".
  - Empty cells are blank (`placeholder=""`).
- [ ] **Step 2: Run** `tests/test_practice_view.py`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** a `_course()` section at the end of `_scoreboard()`, and add a README line.
- [ ] **Step 4: Run** the view tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Practice: show the course-ideas test on the Scoreboard"`.

### Final checks (no code)

- Run the real test once on Nifty 100 with Yahoo's 60 days. Show the user every run's table and verdicts before merging. Do not
  change any constant after seeing them.
- Live-check the Scoreboard in the running app.
- Run a fresh multi-reviewer Workflow review of the branch, and fix Critical/Important findings test-first.
- Clean any test rows. Run tests on their own, never piped into a commit chain.
