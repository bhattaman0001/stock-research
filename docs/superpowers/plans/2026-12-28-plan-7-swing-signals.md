# Swing Signals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Four rule-based swing setups, each backtested on 10 years of daily prices with costs and an out-of-sample check, a daily scan of today's signals, and a Swing report page.

**Architecture:** `swing.py` holds pure functions on a price DataFrame (indicators, setups, trade simulation, stats). `swing_jobs.py` runs the delivery backfill and the full backtest in the background (same pattern as `ipo.start_build`). Results are saved in `research.db` (`swing_stats`, `swing_signals`). `swing_view.py` draws the page with `report_view._draw`.

**Tech Stack:** Python, pandas, SQLite, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-swing-signals-design.md`

## Global Constraints
- ATR(14), RSI(14) Wilder; 20/50/200-day simple averages; 52-week = 252 trading days.
- Entry next day's open; target +3×ATR, stop −2×ATR; both hit same day → stop; time exit at the 10th day's close.
- Costs 0.25% per round trip. Minimum 30 trades per period. Periods 2016–2022 and 2023–today.
- "No edge": 2023–today median return after costs not above Nifty's median over the same days.
- No network, no model in tests. Never place orders.

## Review Focus
1. Lookahead: a setup on day t must use only rows ≤ t; the entry is t+1's open; a results filing after market hours counts from t+1.
2. Missing days and a stock with gaps (suspended, new listing with < 252 days) — no signal, no crash.
3. A trade still open at the data's end — left out of stats, not counted as a time exit.
4. Delivery % missing for a day — delivery setups skip that day, price-only setups still run.
5. Shown entry/stop/target from adjusted vs unadjusted prices — shown from the unadjusted close, ATR scaled to it.

---

### Task 1: Indicators and the four setups

**Files:** Create `stock_research/swing.py`; Test `tests/test_swing.py`

**Produces:** `indicators(df) -> DataFrame` (adds atr, rsi, sma20/50/200, high252, deliv_avg20); `SETUPS: dict[str, callable]` with keys `breakout`, `pullback`, `delivery_surge`, `results_drift`; each `setup(df, results_days: set[date] = frozenset()) -> pd.Series[bool]` indexed by date.

- [ ] Failing tests on hand-made frames: `test_atr_and_rsi_match_wilder_on_known_series`; one true and one false case per setup; `test_setups_need_full_history` (< 252 rows → all False for breakout/pullback); `test_delivery_setups_skip_missing_delivery`; `test_results_drift_counts_after_hours_results_from_next_day`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 2: Trade simulation and statistics

**Files:** Modify `stock_research/swing.py`; Test `tests/test_swing.py`

**Produces:** `simulate(df, signals: pd.Series) -> list[dict]` (`{signal_date, entry_date, entry, exit_date, exit, reason: target|stop|time, ret}` after costs; open-at-end trades left out); `stats(trades, nifty: pd.Series) -> dict` per period (`n, win, median, p10, p90, days, nifty_median, edge: bool, shown: bool`).

- [ ] Failing tests: `test_target_stop_and_time_exits`; `test_stop_wins_when_both_hit_same_day`; `test_entry_is_next_open_not_signal_close`; `test_costs_taken_off_each_trade`; `test_open_trade_at_end_is_left_out`; `test_stats_split_periods_and_hide_small_samples`; `test_no_edge_when_recent_median_not_above_nifty`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 3: Delivery backfill and full backtest jobs

**Files:** Create `stock_research/swing_jobs.py`; Modify `storage`/schema for `swing_stats`, `swing_signals`; Test `tests/test_swing_jobs.py`

**Consumes:** `nse_data.bhavcopy`, `nse_data.latest_days`, `market_data` price history, results dates from stored filings.
**Produces:** `backfill_start(years=5) -> bool`, `backtest_start() -> bool`, `status() -> dict`, `stats_rows() -> list[dict]`, `today_signals() -> list[dict]` (symbol, setup, close, stop, target, hold_days, size_shares).

- [ ] Failing tests with fake `get`/prices: `test_backfill_skips_days_already_saved`; `test_backfill_refused_while_running`; `test_backtest_saves_stats_per_setup_and_period`; `test_today_signals_use_unadjusted_close_and_risk_one_percent`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit. Live: backfill 5 days, backtest 20 shares, check numbers by hand on one trade.

### Task 4: The Swing page

**Files:** Create `stock_research/swing_view.py`; Modify the app's navigation (sidebar tool like IPOs); Test `tests/test_swing_view.py` (AppTest)

- [ ] Failing tests: `test_page_shows_each_setup_record_both_periods`; `test_no_edge_setup_is_marked_and_its_signals_hidden`; `test_today_signals_table_with_stop_target_size`; `test_track_this_adds_to_journal`; `test_build_buttons_and_progress`; `test_limits_note_mentions_survivorship`.
- [ ] Run — FAIL. Implement (bold headings, ≤220 words of prose, tables, one chart of win rate by setup). Run full suite — PASS. Commit; README line.

### Task 5: Live run and review
- [ ] Run the full backfill and backtest on the laptop; record the real per-setup results in the plan's ledger; open the page.
- [ ] Final whole-branch review; fix Critical/Important; list deferred minors.
