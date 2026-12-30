# Daily Practice Plan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Plan a trade button that picks 3 intraday and 3 swing shares before the open with every strategy's plan, paper-trades all plans automatically from 1-minute bars (every ~10 s while open, catching up when reopened), scores every plan, and gives a 20–30 day scoreboard and month review.

**Architecture:** `intraday.py` (share picks, six intraday strategies as plans fixed before the open, a replay of a day's 1-minute bars, intraday costs); `practice.py` (the practice book: plans per day, settlement for intraday via `intraday.replay` and for swing via `paper`'s rules, the scoreboard, the month review, the 60-day test); `practice_view.py` (Plan a trade, today's plans, scoreboard, month review); a background checker in `practice.py` started by the app.

**Tech Stack:** Python, pandas, yfinance (already installed), SQLite, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-31-daily-practice-plan-design.md`

## Global Constraints
- Shares: 3 intraday (Nifty 100, highest average turnover, average daily range 1.5–4%, one per sector where possible) and 3 swing (top Swing Setups picks by strength, one per sector where possible); picked from the last finished session.
- Intraday plans, fixed before 9:15 (levels may name the first 15 minutes, e.g. "above the 9:15–9:30 high"): ORB, previous-day high, VWAP pullback (after 10:00), gap-and-go (open ≥ +0.5%), NR7 breakout, pivot S1 bounce. Target 2 × risk; risk 0.5% of the practice account; whole shares; cap 20% of the account; exit at 15:15 if open; one entry per plan per day.
- Swing plans: the six swing strategies for each swing share via `swing_setups.plan` (1% risk, 2:1, 10 days); settled with `paper` rules. A swing strategy that has no setup on that share still gets a plan, marked "no setup" and not traded, so every strategy has a row.
- Fills from 1-minute bars (Yahoo, `.NS`, 5 trading days kept): entry when the bar's high (buy-stop) or low (buy-limit) reaches the level; inside one bar touching both stop and target: stop; slippage 0.05% against.
- Intraday costs: brokerage (existing model), STT 0.025% on the sell, stamp 0.003% on the buy, exchange, SEBI, GST. Swing: delivery costs (existing).
- Score per trade: R = P&L ÷ planned risk; "kept to plan" = loss ≤ 1.05 R and exit by its rule. Month: 20–30 trading days; verdicts as the spec (≥ 15 trades, positive average R, no over-plan loss, replay agrees).
- Plans are locked once saved; settlement idempotent; never places orders; no network or model in tests. Ponytail; native Streamlit.

## Review Focus
1. Look-ahead: plans use only data up to the previous close (and, for ORB/gap, only the first 15 minutes of the day for the trigger, never later bars); share picks use the last finished session.
2. The same day replayed twice, or replayed after the app was closed all day, gives identical results.
3. A plan whose trigger needs 9:15–9:30 data must not enter before 9:30.
4. Missing or partial 1-minute data (Yahoo gap, holiday) leaves the plan waiting, not "not triggered".
5. Yahoo keeps only about 7 days of 1-minute bars: a day older than that falls back to 5-minute bars, and the result says which.

---

### Task 1: Intraday strategies and the day replay
**Files:** Create `stock_research/intraday.py`; Test `tests/test_intraday.py`
**Produces:** `STRATEGIES`, `NAMES`, `RULES`; `plans(symbol, daily: DataFrame, capital) -> list[dict]` (each: strategy, trigger kind and level or rule, stop, target, qty, at_risk; levels from the previous day; ORB/gap/VWAP as rules on the day's bars); `replay(plan, bars: DataFrame, prev_close) -> dict` (status not_triggered/open/target/stop/time, entry/exit time and price, R, kept_plan, costs, pnl); `bars(symbol, day, get=None) -> DataFrame` (1-minute, else 5-minute, with `interval`); `costs_intraday(buy, sell) -> float`.
- [ ] Failing tests: one per strategy on hand-built 1-minute days (enters at the right minute, not before 9:30 for ORB/gap/VWAP); `test_stop_and_target_in_one_bar_is_stop`; `test_exit_at_1515`; `test_not_triggered_has_no_cost`; `test_r_and_kept_plan`; `test_replay_twice_is_identical`; `test_missing_bars_wait`; `test_falls_back_to_5_minute`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 2: Share picks
**Files:** `stock_research/intraday.py` (pick), `stock_research/practice.py`; Test `tests/test_practice.py`
**Produces:** `intraday.pick(frames, members, n=3) -> list[str]`; `practice.swing_pick(picks, members, n=3) -> list[str]`.
- [ ] Failing tests: `test_intraday_picks_liquid_mid_range_shares_one_per_sector`; `test_swing_picks_top_three_by_strength_one_per_sector`; `test_picks_use_the_last_finished_session`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 3: The practice book
**Files:** `stock_research/practice.py`; Test `tests/test_practice.py`
**Produces:** tables `practice_days(day PK, made_at, shares json)`, `practice_plans(id, day, kind, symbol, strategy, plan json, status, result json, UNIQUE(day, kind, symbol, strategy))`; `plan_day(day, ...) -> dict` (refuses a second plan for the same day; refuses after 9:15 unless confirmed); `settle(now, bars_fn, daily_fn) -> dict` (intraday via `intraday.replay` on that day; swing via `paper`'s fill/exit rules across days); `scoreboard() -> list[dict]` (per kind and strategy: plans, triggered, trades, win %, average R, worst R, kept-plan %, total P&L); `month() -> dict` (day n of 30, verdicts).
- [ ] Failing tests: `test_plan_a_trade_saves_3_plus_3_shares_with_every_strategy`; `test_plans_are_locked`; `test_settle_twice_is_identical`; `test_a_day_settled_late_matches_one_settled_live`; `test_scoreboard_counts_every_plan_including_not_triggered`; `test_month_verdicts`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 4: Background checker and the 60-day test
**Files:** `stock_research/practice.py`; Test `tests/test_practice.py`
**Produces:** `ensure_checker()` (one thread; every 10 s in market hours, every 10 min otherwise, settles open days); `replay_test(symbols, days=60) -> dict` (each intraday strategy on 5-minute bars, saved as its starting record).
- [ ] Failing tests: `test_checker_starts_once`; `test_checker_settles_open_days`; `test_replay_test_saves_a_record_per_strategy`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit. Live: run the 60-day test on the Nifty 100's most traded shares; record each strategy.

### Task 5: The page
**Files:** Create `stock_research/practice_view.py`; modify `stock_research/sidebar_tools.py` / `app.py` (a "Practice: plan a trade" button); Test `tests/test_practice_view.py`
- **Today:** Plan a trade button (once a day); the 3 + 3 shares with every plan (Copy symbol, strategy, entry rule, stop, target, quantity, exit) and each plan's status as it moves; the latest price and its time.
- **Scoreboard:** every plan of the month, filters by kind/strategy; per-strategy table.
- **Month review:** day n of 30; verdicts with the trades each rests on; plain notes; limits.
- [ ] Failing tests: `test_plan_button_once_a_day`; `test_today_shows_every_plan_and_status`; `test_scoreboard_and_review_tabs`; `test_marked_practice_not_holdings`.
- [ ] Run — FAIL. Implement. Run full suite — PASS. Commit; README line.

### Task 6: Live check and review
- [ ] Plan a trade on a real morning (or replay the last session), let it settle; hand-check one intraday plan against Yahoo's 1-minute bars and the costs.
- [ ] Fresh whole-branch review (multi-lens, verified); fix Critical/Important; list deferred minors.
