# Swing Filters, 2-Day Plans and Nifty 500 Checklist Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the trader's checklist as tested filters, support and pivot trade plans with a reward-to-risk gate and a 2-day time limit, and a Nifty 500 checklist table with entry, stop, target, reward-to-risk and time limit for every share.

**Architecture:** `swing.py` gains filter columns, trade-plan levels and a generalised `simulate(df, signals, plan, hold)`. A new `swing_market.py` builds the market frame (Nifty trend, VIX) and equal-weight industry lines from Nifty 500 members. `swing_jobs.backtest` runs every variant and saves stats keyed by variant, plus the checklist rows. `swing_view.py` adds hold/plan selectors, the filter-attribution table and the checklist table.

**Tech Stack:** Python, pandas, SQLite, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-29-swing-filters-design.md`

## Global Constraints
- Filters F1–F5 exactly as the spec's table; F6 live only, never in a backtest.
- Plans: support (20-day low stop clamped 1.5–3 ATR; 60-day high target, or +3 ATR above it) and pivot (stop S1, target R1); R:R ≥ 2 at the signal close; skip if the next open is at/beyond stop or target.
- Holds: 2 (default) and 10 trading days. Costs 0.25%. MIN_TRADES 30. Periods 2016–2022 / 2023–today. Edge vs Nifty median.
- Variant key: `f"{setup}|{'filtered' if filtered else 'bare'}|{plan}|{hold}"`.
- No network or model in tests; never place orders.

## Review Focus
1. Lookahead in the sector line and the market frame: values on day t must use closes ≤ t; the share itself is left out of its own industry line.
2. Pivot levels must come from the signal day's H/L/C, never the entry day's.
3. A next-day open beyond a level must skip the trade, not count an instant win or loss.
4. Industry with fewer than 3 peers with prices that day → F3 False (no signal), not an error.
5. F6 data missing (NSE calendar unreachable) → shown as "unknown", never as ✓.

---

### Task 1: Market frame and sector lines
**Files:** Create `stock_research/swing_market.py`; Test `tests/test_swing_market.py`
**Produces:** `market_frame(nifty: DataFrame, vix: Series) -> DataFrame` (cols `mkt_trend: bool`, `vix_ok: bool`); `industry_lines(prices: dict[str, DataFrame], industry: dict[str, str]) -> dict[str, DataFrame]` (per industry: equal-weight daily return sum and count, so a share's own return can be removed); `sector_strength(symbol, industry, lines, nifty_close, window=60) -> Series[bool]`.
- [ ] Failing tests: `test_market_trend_needs_both_averages`; `test_vix_filter_at_20`; `test_sector_line_leaves_the_share_out`; `test_sector_strength_false_with_fewer_than_three_peers`; `test_sector_strength_uses_only_past_closes` (change a future close → past values unchanged).
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 2: Filters, plans and the generalised simulation
**Files:** Modify `stock_research/swing.py`; Test `tests/test_swing.py`
**Produces:** `FILTERS = ("mkt_trend", "vix_ok", "sector_ok", "trend_ok", "volume_ok")`; `add_filters(ind, market, sector_ok) -> DataFrame`; `pivots(ind) -> DataFrame` (pp, r1, r2, s1, s2 from the same row); `levels(ind, plan) -> DataFrame` (stop, target, rr at each row's close); `simulate(df, signals, plan="atr", hold=10)` — existing behaviour kept for `plan="atr"`; new plans `support`, `pivot` use `levels`, skip R:R < 2 and next-open-beyond-level.
- [ ] Failing tests: `test_pivot_levels_match_formula` (H 510, L 490, C 505 → PP 501.67, R1 513.33, S1 493.33, R2 521.67, S2 481.67); `test_support_stop_clamped_between_1_5_and_3_atr`; `test_support_target_above_60_day_high_is_three_atr`; `test_trades_under_two_to_one_are_skipped`; `test_open_beyond_target_or_stop_skips_trade`; `test_two_day_hold_exits_at_second_close`; `test_filters_all_needed_for_filtered_signal`; existing Plan 7 simulate tests still pass.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 3: Backtest every variant, attribution, checklist rows
**Files:** Modify `stock_research/swing_jobs.py`; Test `tests/test_swing_jobs.py`
**Consumes:** Tasks 1–2; `index_members` (idx `nifty500`, `industry`); `^NSEI`, `^INDIAVIX` prices.
**Produces:** `swing_stats(key TEXT PRIMARY KEY, at, stats)` keyed by variant (migrate: old rows keyed by bare setup are dropped); `attribution` saved per setup/plan/hold (`{"all": {...}, "without_mkt_trend": {...}, ...}`); `checklist_rows(plan, hold) -> list[dict]` for every Nifty 500 share at the last close; `today_signals(plan, hold)`.
- [ ] Failing tests: `test_backtest_saves_every_variant_key`; `test_attribution_has_all_and_each_filter_left_out`; `test_checklist_has_every_member_with_levels_and_rr`; `test_checklist_marks_signal_only_for_edge_variant`; `test_old_stats_rows_are_dropped`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit. Live: time the full run (expect a few minutes).

### Task 4: Results-due check (F6, live only)
**Files:** Modify `stock_research/swing_jobs.py` (or `nse_data.py`); Test `tests/test_swing_jobs.py`
**Produces:** `results_due(days=2, today=None, get=None) -> dict[str, date] | None` from NSE's event calendar through the gateway (`/api/event-calendar`), keeping board meetings whose purpose mentions results; None when unreachable.
- [ ] Failing tests with a fake `get`: `test_results_due_keeps_results_meetings_in_window`; `test_results_due_none_when_unreachable` → checklist F6 "unknown".
- [ ] Run — FAIL. Implement. Live check the calendar shape once. Run — PASS. Commit.

### Task 5: The page
**Files:** Modify `stock_research/swing_view.py`; Test `tests/test_swing_view.py`
- Hold selector (2 days default / 10 days) and plan selector (Support / Pivot) as `st.segmented_control`.
- Records table: bare and filtered rows per setup for the chosen plan and hold; "Which filter does the work" table.
- Nifty 500 checklist: `st.dataframe` (sortable) with ✓/✗/? columns, filters passed, entry, stop, target, R:R, time limit, shares, PP/R1/S1, signal mark; toggle "Only shares passing every filter".
- A short "How to read these numbers" section (pivot formulas, R:R, AMO at the next open, intraday vs BTST, costs).
- [ ] Failing tests: `test_hold_and_plan_selectors_default_to_2_days_and_support`; `test_records_show_bare_and_filtered`; `test_attribution_table`; `test_checklist_table_has_levels_and_toggle_filters_rows`; `test_f6_unknown_shown_as_question_mark`; Plan 7 view tests updated for selectors.
- [ ] Run — FAIL. Implement. Run full suite — PASS. Commit; README line.

### Task 6: Live run and review
- [ ] Full backtest on the laptop; record each variant's 2023–today result; open the page; check one pivot trade and one checklist row by hand.
- [ ] Fresh whole-branch review; fix Critical/Important; list deferred minors.
