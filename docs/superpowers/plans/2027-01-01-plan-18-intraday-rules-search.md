# Plan 18: An honest search for intraday rules that make money — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Find out where today's intraday rules lose money, then test a fixed list of changes and four new strategies on days they were never chosen on. Say plainly if nothing passes.

**Architecture:**
- `intraday.replay` gains an optional `tweak` dict for the rule changes, and returns R before charges. With no `tweak` the result is byte-for-byte the same.
- A new module, `stock_research/reversals.py`, holds the Bollinger, RSI and candlestick reversals and the pair trade. They share one bar-by-bar trade simulator that uses `intraday.costs` and `SLIPPAGE`.
- A new module, `stock_research/rules_search.py`, does three things:
  - loads the saved 5-minute prices once
  - replays every version on every share-day
  - splits the days into three parts, then saves the breakdown, the change table, the new-strategy table and the verdicts

  It is shown on the Practice page with a background Run button.

**Tech Stack:** Python 3, pandas, numpy, SQLite, Streamlit 1.68 AppTest, pytest.

**Spec:** `docs/superpowers/specs/2027-01-01-intraday-rules-search-design.md`

## Global Constraints

- **Fixed before any run** (constants in `rules_search.py`):
  - `CHANGES = ("rr3", "morning", "orb30", "breakeven", "nifty_dir", "vix_skip", "best_only")`
  - `NEW = ("boll", "rsi", "candle", "pairs")`
  - `PAIRS = (("HDFCBANK","ICICIBANK"), ("TCS","INFY"), ("RELIANCE","ONGC"), ("TATASTEEL","JSWSTEEL"), ("MARUTI","M&M"), ("SUNPHARMA","CIPLA"))`
  - `MIN_TRADES = 100`
  - `HELP = 0.0`: a change helps if its first-half average R is above today's rules' average R
- **The three parts, in day order:**
  - `choose` = the first half, `days[: n // 2]`
  - `check` = the next quarter, `days[n // 2 : 3 * n // 4]`
  - `final` = the rest
- **Changes:**
  - `rr3`: target 3R.
  - `morning`: no entry at or after 11:00.
  - `orb30`: `not_before` becomes 09:45 for `orb` and `gap`.
  - `breakeven`: once a bar's high reaches entry + 1R, the stop moves to the entry, with the move effective from the next bar.
  - `nifty_dir`: an entry is allowed only on bars where the Nifty's 5-minute close is above the Nifty's open that day. For shorts it is the opposite. This uses `load_5m("^NSEI")`.
  - `vix_skip`: no trades on a day when India VIX's previous close is below its 20-day average.
  - `best_only`: keep only the rules whose R before charges on `choose` is above 0.
- **Combined version:** every change that helped on `choose`, all at once (`best_only` included if it helped). It is not tuned further.
- **New strategies:** exact rules as in the spec's Step 2b. Long and short for `boll`, `rsi` and `candle`. One trade per share per day per strategy. Each is judged alone.
- **Pass (the combined version and each new strategy):**
  - at least `MIN_TRADES` trades on `choose`
  - average R > 0 on **both** `check` and `final`
  - for the combined version only, it also beats today's rules on both parts
  - anything else is "did not pass"
- Fewer than 40 days overall gives "not enough days yet".
- **R, charges and slippage:**
  - R = profit after charges ÷ (qty × risk).
  - R before charges = (profit + charges) ÷ (qty × risk).
  - Charges come from `intraday.costs`, slippage from `intraday.SLIPPAGE`, and no entry is allowed at or after 15:15.
  - Pairs: each leg is sized to the same rupees (half of the capital). R = rupee result ÷ the rupee loss at |z| = 3, which is worked out at entry.
- **Tests and live behaviour:**
  - No look-ahead: indicators use only bars up to and including the signal bar. Entry is on the *next* bar's open, except the hammer break, which fills at max(open, level).
  - Today's live plans, checker and picker are unchanged.
- **Never places orders.** Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`.

## Review Focus

1. **`replay(..., tweak=None)` equals today's results exactly** on the 10,800-replay golden fixture (`tests/fixtures/replay_golden.json`).
2. **`breakeven` never moves the stop on the same bar that reached +1R.** On a bar that touches both +1R and the old stop, the old stop counts (stop first, as today).
3. **A pair where one share has no bars that day, or the ratio's history is under 20 days,** gives no trade and no crash.
4. **The `final` part cannot influence anything chosen:** the combined version is built only from `choose` numbers, and a test proves that changing `final`'s bars leaves the combined version's recipe unchanged.
5. **Indicators are warmed up across days** (Bollinger and RSI need the previous day's bars). The first day in the data simply has no signals before the warm-up.

---

### Task 1: `replay` tweaks and R before charges

**Files:**
- Modify: `stock-research/stock_research/intraday.py`
- Test: `stock-research/tests/test_intraday.py`, `stock-research/tests/test_speed.py` (the golden check)

**Interfaces:**
- Produces: `replay(plan, bars, prev_close, vol_ok=None, skip_levels=None, tweak: dict | None = None) -> dict`.
  - `tweak` keys:
    - `rr: float`
    - `last_entry: "HH:MM"`
    - `breakeven: bool`
    - `ok: array of bool per bar`, an entry mask combined with the volume mask
  - The result gains `"r_gross"`, set whenever `"r"` is set. `orb30` is done by the caller, by copying the plan with `not_before="09:45"`.
  - Shorts get the same tweaks, mirrored.

- [ ] **Step 1: Write the failing tests:**
  - `test_rr3_moves_the_target_to_3r`
  - `test_no_entry_after_last_entry`
  - `test_breakeven_moves_the_stop_from_the_next_bar`
  - `test_breakeven_same_bar_touching_both_counts_the_old_stop`
  - `test_ok_mask_blocks_entries`
  - `test_r_gross_adds_back_charges`: `r_gross - r == costs / (qty * risk)`
  - `test_short_tweaks_are_mirrored`
  - The golden test still passes with `tweak=None`.
- [ ] **Step 2: Run** `tests/test_intraday.py`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Thread `tweak` through `replay`, `_replay_short` and `_entry` (the time limit and the mask go into the existing `t = np.where(...)` filter).
- [ ] **Step 4: Run** the file, `tests/test_speed.py` and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Intraday replay: optional rule tweaks and R before charges"`.

### Task 2: Reversal strategies

**Files:**
- Create: `stock-research/stock_research/reversals.py`
- Test: `stock-research/tests/test_reversals.py`

**Interfaces:**
- Produces:
  - `simulate(b, side, i, entry_raw, stop, capital, target=None, exit_at=None) -> dict`: a trade from bar `i`, with exits at the stop, the target, a bar where `exit_at[j]` is True (filled at that bar's close), or 15:15. It returns the same keys as `replay` (status, entry, exit, qty, costs, pnl, r, r_gross, entry_time).
  - `boll(bars, prev, capital) -> list[dict]`, `rsi(bars, prev, capital) -> list[dict]` and `candle(bars, prev, capital) -> list[dict]`, where `prev` is the earlier days' bars used for warm-up. Each returns at most one long and one short trade per day.

- [ ] **Step 1: Write the failing tests** (hand-built 5-minute bars):
  - Bollinger: a close back inside the lower band buys on the next bar's open and exits at the middle band. No entry before 09:45.
  - RSI: a cross back above 30 buys. The stop is the lowest low of the last 5 bars, and the exit is at 2R.
  - Candle:
    - a hammer at a 6-bar low with volume above its average, followed by a break of its high, gives a buy
    - without the volume, there is no trade
    - a shooting star gives a short
  - `simulate`: charges and slippage match `intraday.replay` for an identical trade. 15:15 exits at the bar's open.
  - The first day with no warm-up history gives no signals.
- [ ] **Step 2: Run**. Expected: FAIL (no module).
- [ ] **Step 3: Implement** with pandas rolling windows over the joined `prev` and today's bars. Signals come from today's bars only.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Reversals: Bollinger, RSI and candlestick intraday strategies, one shared trade simulator"`.

### Task 3: Pair trades

**Files:**
- Modify: `stock-research/stock_research/reversals.py`
- Test: `stock-research/tests/test_reversals.py`

**Interfaces:**
- Produces: `pair(a_bars, b_bars, a_prev, b_prev, capital) -> dict | None`.
  - z = (log(a/b) − mean) ÷ std, where the mean and std come from the prior 20 days' 5-minute closes only.
  - Entry is on the next bar after |z| > 2, buying the cheap share and shorting the dear one. Exit at z crossing 0, at |z| ≥ 3, or at 15:15.
  - It returns `{status, r, r_gross, pnl, costs, entry_time}`.

- [ ] **Step 1: Write the failing tests:**
  - A drift to z = 2.5 that comes back to 0 is a win after both legs' charges.
  - A drift that reaches z = 3 is about −1 R.
  - A missing share, or under 20 days of history, gives `None`.
  - The bars are aligned on common timestamps only.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Reversals: same-sector pair trades on the price ratio"`.

### Task 4: The search

**Files:**
- Create: `stock-research/stock_research/rules_search.py`
- Test: `stock-research/tests/test_rules_search.py`

**Interfaces:**
- Consumes: Tasks 1–3, `intraday.plans/load_5m`, `market_data.load_prices` (daily prices and `^INDIAVIX`), and `picker_test._load`.
- Produces:
  - `parts(days) -> dict[str, list[date]]`
  - `breakdown(trades) -> dict`, giving per rule: avg R, avg R before charges, the share of the loss due to charges, counts by exit (target, stop or time), and avg R by entry window (09:15–10:30, 10:30–13:00, after 13:00)
  - `run(symbols, bars_fn=None, daily_fn=None, capital=None) -> dict`, saved to table `rules_search (key, at, stats)` under `"last"`, with the keys `breakdown`, `changes`, `combined`, `new`, `verdict`, `days`, `parts`, `at`
  - `record() -> dict | None`

- [ ] **Step 1: Write the failing tests:**
  - `parts` of 60 days gives 30 / 15 / 15, in order.
  - `breakdown` sums are right on hand-made trades.
  - A change that helps on `choose` goes into the combined version, and one that doesn't is left out.
  - **Changing `final`'s trades doesn't change the combined recipe.**
  - The combined version passes only when it is above 0 and above today's rules on both `check` and `final`.
  - A new strategy passes only when it has 100+ `choose` trades and is above 0 on both parts.
  - Fewer than 40 days gives "not enough days yet".
  - `vix_skip` drops a day when VIX is below its 20-day average.
  - `run` works end to end on tiny injected bars, and `record()` returns the saved run.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Load once, with 6 parallel workers, in the original order.
  - Replay today's rules plus each change once per share-day.
  - Run the new strategies per share-day, and the pairs per pair-day.
  - Then do the selection and the judging in plain Python.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Rules search: where intraday loses, seven fixed changes and four new strategies, judged on unseen days"`.

### Task 5: Practice page and background job

**Files:**
- Modify: `stock-research/stock_research/swing_jobs.py` (add `search_start()`, with the members lookup *inside* the job's lambda), `stock-research/stock_research/practice_view.py`, `stock-research/README.md`
- Test: `stock-research/tests/test_practice_view.py`

- [ ] **Step 1: Write the failing AppTest tests:**
  - The section "Can the intraday rules be fixed?" has a Run button.
  - With a record, the page shows three tables:
    - the breakdown
    - the changes, with the columns Change, Avg R (first half), Trades and Helped
    - the new strategies, with the columns Strategy, Avg R (check), Avg R (final) and Verdict
  - The combined verdict appears, and when nothing passed the page says "No intraday change made money after charges."
  - The monthly reminder, the running note and the error note work.
  - The "not a licensed advisor" line and the short-availability limit appear.
  - Every dataframe has `placeholder=""`.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement,** following `_picker()`'s pattern. Add a README line.
- [ ] **Step 4: Run** the view tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Practice page: can the intraday rules be fixed?"`.

### Final checks (no code)

- Run the real search on the saved days. Show the user the breakdown, the changes, the combined version and the four new strategies **before merging**. No rule changes after seeing them.
- Live-check the page. Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately.
