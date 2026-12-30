# Swing Setups and Paper Trading Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Swing Setups page listing every Nifty 500 leader with a famous setup today and its full trade plan and tested record, plus paper trading that records every pick and settles it with real prices after each close, with a daily report vs Nifty.

**Architecture:** `swing_setups.py` (leaders, six setups, trade plan, quantity) reuses `swing.indicators`; `costs.py` holds dated Indian delivery charges; `paper.py` keeps the paper account and trades in their own tables and settles them; `swing_jobs.backtest` tests the six strategies with the paper fill rules; `swing_view.py` is rewritten as three tabs: Setups, Paper trades, How did the app do.

**Tech Stack:** Python, pandas, SQLite, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-30-swing-setups-paper-trading-design.md`

## Global Constraints
- Leaders: close > SMA50 > SMA150 > SMA200; SMA200 rising over 21 days; close ≥ 0.75 × 52-week high and ≥ 1.30 × 52-week low; 12-month return in the top 30% of the Nifty 500 that day.
- Plan: entry = next open; stop = max(setup low, entry − 1.5 ATR) but at least 1 ATR below entry; target = entry + 2 × risk; hold 10 days (2 optional); quantity = floor(1% of capital ÷ risk), capped so cost ≤ 20% of capital.
- Fills: next open × (1 + 0.0005); open at/beyond stop or target → GAP_SKIP; low ≤ stop → STOP at min(stop, open); high ≥ target → TARGET at target; both → STOP; last day → TIME at close. Exit reasons: STOP, TARGET, TIME, GAP_SKIP, NO_CASH.
- Costs: STT 0.1% buy and sell; stamp 0.015% buy; exchange + SEBI per costs.py; GST 18% on exchange + SEBI + brokerage; DP charge per sale; brokerage 0. Verify each rate against NSE/Zerodha pages in Task 2 and date the table.
- Paper trades are never edited or deleted; settlement is idempotent (key: trade id + date).
- Records: 2016–2022 vs 2023–today, at least 30 trades, edge only if the 2023 median beats Nifty's. No network or model in tests; never place orders. Ponytail (reuse, fewest lines); native Streamlit.

## Review Focus
1. Look-ahead: signals and levels use data up to the signal day's close only; the fill is the next session's open.
2. A pick shown on the page must be exactly the one saved as a paper trade (same levels, quantity, day); re-opening the page must not add it twice.
3. Settling twice (or after a holiday) must give the same result; a suspended share waits.
4. Splits/bonuses between signal and settlement must not turn into fake stop-outs.
5. The paper page must never be confused with real holdings (separate tables, clear PAPER look).

---

### Task 1: Leaders, setups and the trade plan
**Files:** Create `stock_research/swing_setups.py`; Test `tests/test_swing_setups.py`
**Produces:** `leaders(ind: DataFrame, rs_rank: Series) -> Series[bool]`; `STRATEGIES` (keys `high52`, `vcp`, `pocket_pivot`, `pullback20`, `nr7`, `delivery_surge`) each `fn(ind) -> Series[bool]`; `NAMES`, `RULES`; `plan(row, strategy, capital, hold=10) -> dict` (entry_ref, stop, target, rr, quantity, at_risk, hold); `today(frames, rs_rank, capital, hold) -> list[dict]` (one row per share × strategy matching on the last day, leaders only).
- [ ] Failing tests: `test_trend_template_needs_every_rule`; `test_rs_top_30_percent_only`; one test per strategy on a hand-built frame (fires on the pattern day, not the day before); `test_stop_is_setup_low_or_1_5_atr_at_least_1_atr`; `test_target_is_two_times_risk`; `test_quantity_from_one_percent_risk_capped_at_20_percent`; `test_only_last_day_signals_listed`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 2: Indian delivery costs
**Files:** Create `stock_research/costs.py`; Test `tests/test_costs.py`
**Produces:** `RATES` (dated list); `delivery(buy_value, sell_value, day) -> dict` (stt, stamp, exchange, sebi, gst, dp, total).
- [ ] Live check the current rates on NSE's and Zerodha's charges pages; record source and date in the module.
- [ ] Failing tests: `test_a_round_trip_matches_a_worked_example` (₹1,00,000 buy and sell); `test_old_trades_keep_their_rates`; `test_dp_charge_once_per_sale`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 3: Paper account, recording and settlement
**Files:** Create `stock_research/paper.py`; Test `tests/test_paper.py`
**Produces:** tables `paper_account(id=1, start_cash, started)`, `paper_trades(id, day, symbol, strategy, entry_ref, stop, target, qty, hold, source, status, fill_day, fill_price, exit_day, exit_price, reason, costs, pnl)`; `record(picks, day) -> int` (no duplicate share × strategy × day; skip if the same share and strategy is still open); `settle(prices_fn, today=None) -> dict` (idempotent); `account() -> dict` (cash, open value, total, vs start); `adjust_for_splits(trade, prices)`.
- [ ] Failing tests: `test_every_pick_is_recorded_once`; `test_fill_at_next_open_with_slippage`; `test_gap_past_stop_or_target_is_skipped_without_cost`; `test_stop_then_target_and_both_same_day_is_stop`; `test_gap_down_through_stop_fills_at_open`; `test_time_exit_at_close_of_last_day`; `test_settling_twice_changes_nothing`; `test_holiday_or_suspended_day_waits`; `test_no_cash_is_skipped`; `test_costs_come_off_pnl`; `test_a_split_does_not_trigger_the_stop`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 4: Strategy records with the paper rules
**Files:** Modify `stock_research/swing.py` (simulate gains `slippage`, `costs_fn`, gap-skip as in paper), `stock_research/swing_jobs.py` (backtest the six strategies on leaders; stats saved per strategy and hold; old setup/variant rows dropped); Test `tests/test_swing.py`, `tests/test_swing_jobs.py`
- [ ] Failing tests: `test_backtest_uses_the_same_fill_rules_as_paper` (one hand-built trade gives the same exit and P&L in both); `test_records_saved_for_each_strategy_and_hold`; `test_leader_filter_applied_in_the_test`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit. Live: run the backtest, record each strategy's 2023–today line.

### Task 5: The page
**Files:** Rewrite `stock_research/swing_view.py`; modify `stock_research/sidebar_tools.py` (button label "Swing setups and paper trading"), `app.py` (settle on open after 15:30); Test `tests/test_swing_view.py`
- **Setups tab:** hold selector (10/2 days); table Copy · Strategy · Leader · Entry · Stop · Target · R:R · Hold · Quantity · ₹ at risk · record (trades, win, typical vs Nifty); "Paper-buy" for a single pick; how-to-read and limits.
- **Paper trades tab** (clear PAPER badge): open and closed trades, account value, Settle now, start cash setting.
- **How did the app do tab:** today's results; running account vs Nifty 50 TRI; per strategy (closed, win rate, expectancy, P&L; "too few to judge" under 30).
- [ ] Failing tests: `test_setups_table_has_the_full_plan_and_copy`; `test_opening_the_page_records_todays_picks_once`; `test_paper_tab_is_marked_and_separate_from_holdings`; `test_report_compares_with_nifty_and_marks_too_few`; `test_settle_runs_once_after_the_close`.
- [ ] Run — FAIL. Implement. Run full suite — PASS. Commit; README line.

### Task 6: Live check and review
- [ ] Open the page after the close: picks listed with levels; recorded once; settle on yesterday's picks by hand-checking one trade against NSE's OHLC and the cost breakdown.
- [ ] Fresh whole-branch review (multi-lens, verified); fix Critical/Important; list deferred minors.
