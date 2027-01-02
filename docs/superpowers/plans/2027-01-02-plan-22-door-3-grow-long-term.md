# Plan 22: Door 3 — "Grow long-term" — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Grow long-term" page. For the money you type, it shows today's momentum picks: the top N your money can
hold (at most 30), why each share is there, how many shares to buy and the next swap date. Alongside are the test
result, stated honestly, and your paper momentum portfolio. Everything is display only.

**Architecture:**
- A pure module, `stock_research/door_grow.py`, builds the picks, the top-N sizing, the reasons and the verdict line
  from the existing momentum code and the saved 10-year record.
- `stock_research/grow_view.py` draws the page. It becomes the third page in `app.main()`, and the home "Grow
  long-term" door switches to it.

**Tech Stack:** Python 3.13, Streamlit 1.68, pandas, pytest + AppTest.

**Spec:** `docs/superpowers/specs/2027-01-02-three-doors-mentor-design.md` (Door 3, decisions 8, 9)

## Global Constraints

- **Today's scores:**
  - `tested.momentum_scores(frames, asof)` over the Nifty 200's **saved** prices: `market_data.load_prices_many` of
    `scanner.members("nifty200")`, with no download.
  - `asof` = the newest price date + 1 day, memoised in `tested._RANKS` exactly as Door 1's `momentum_rank`. One
    shared helper `tested.today_scores(frames=None) -> (pd.Series, pd.Timestamp)` serves both.
  - The scores are labelled *"if the swap were today"*.
- **Top N from your money:** N is the largest whole number from 30 down to 1 for which `capital / N ≥` the highest
  last close among the top N. Each share gets `capital / N` rupees and `floor((capital / N) / price)` shares.
  - If N < 10, the page says: *"With this amount the portfolio holds only N shares, so it is less spread out than the
    tested 30."*
  - If N = 0 (one share of the top pick costs more than the money), it says so and shows no table.
- **Reasons per share:** the 6-month and 12-month returns (closes before `asof`, 126 and 252 trading days back) and
  the rank. No other reasons are invented.
- **Next swap:** the first `tested._last_weekday(y, m)` for June/December after the newest price date. The scores for
  that swap use prices up to `tested.score_cutoff(day)` (the 1st of the swap month). The page states both dates.
- **Verdict line:** read from `tested.record()`, preferring `"momentum_pit"` (members of each date) and falling back
  to `"momentum"`.
  - Each period in `rec["periods"]` (`"2016–2022"`, `"2023–today"`, with an en dash) shows `cagr` against
    `nifty_cagr` as whole percentages, plus *"(uncertain: prices missing for some old members)"* when `unreliable`
    is True.
  - Pass or fail comes from `rec["passed"]`. With no record, the line is *"Not tested yet."*
- **Paper portfolio:** `tested.momentum_status(frames, nifty)` when it's started, showing the value, the return
  against the Nifty since the start, and the next rebalance. The page **never** calls `momentum_start`,
  `momentum_check` or `rebalance`.
- **Mentor:** "Ask the mentor" uses the existing question path (`app._question_answer`, with the turn in
  `session_state["door3_turn"]`). The subject's notes are the verdict line, the dates, N and each pick's line. There
  are no automatic model calls.
- The money input is `st.number_input("Money to invest (₹)", min_value=10_000, step=10_000, value=100_000,
  key="door3_capital")`. It is stored nowhere: display only.
- Caption: *"A display of today's momentum list, not an instruction. The app never places orders. This is research,
  not advice: I am not a licensed advisor."*
- **Test data copies real shapes:**
  - frames from `tests/test_tested._trend`
  - the record from the real `momentum_backtest` result keys: `periods.{name}.{ret, nifty, cagr, nifty_cagr, worst,
    unreliable}`, `passed`, `holdings`, `value`, `coverage`
  - the status from `momentum_status`'s keys
- Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`.

## Review Focus

1. **A money amount too small for even one share of the top pick** shows the plain message and no table, with no
   division by zero.
2. **A share with under a year of prices** is never picked, because `momentum_scores` skips it, and the table never
   shows a missing 12-month return.
3. **A record without `momentum_pit`** (an older run) falls back to `momentum`, and one with neither says "Not tested
   yet".
4. **Doors 1 and 3 on the same day share one scoring** (the `_RANKS` memo): opening Door 3 after a Door 1 lookup
   doesn't rescore.
5. **An unreliable period is shown as uncertain,** never as a plain win.

---

### Task 1: Today's picks, sizing, reasons and verdict (pure)

**Files:**
- Modify: `stock-research/stock_research/tested.py` (extract `today_scores`; `momentum_rank` uses it)
- Create: `stock-research/stock_research/door_grow.py`
- Test: `stock-research/tests/test_door_grow.py`, `stock-research/tests/test_tested.py`

**Interfaces:**
- Produces:
  - `tested.today_scores(frames: dict | None = None) -> tuple[pd.Series, pd.Timestamp]`.
  - `door_grow.picks(capital: float, frames: dict | None = None) -> dict`, returning
    `{asof, next_swap, cutoff, n, per_share, rows: [{rank, symbol, ret6, ret12, price, qty, amount}], note}`.
  - `door_grow.verdict_line(rec: dict | None = None) -> str`.

- [ ] **Step 1: Write the failing tests:**
  - `test_today_scores_is_shared_with_momentum_rank`: patch `momentum_scores` to count calls; `today_scores(frames)`
    then `momentum_rank("UP", frames=frames)` → 1 call.
  - `test_top_n_is_the_largest_count_the_money_can_buy`: 40 synthetic shares priced 100–4,000, capital ₹1,00,000 →
    every picked price ≤ capital/N, and N+1 would break that, or N == 30.
  - `test_each_pick_has_rank_returns_price_qty_amount`: qty == floor(per_share / price), and ret6 and ret12 match the
    closes 126 and 252 days back.
  - `test_too_little_money_gives_no_picks_and_says_so`: capital below the top pick's price → `n == 0`, `rows == []`,
    and the note says one share costs more than the money.
  - `test_fewer_than_10_shares_warns_about_spread`.
  - `test_next_swap_and_cutoff`: newest price 2027-01-01 → swap 2027-06-30, cutoff 2027-06-01. Newest 2027-06-30 →
    the swap is 2027-12-31.
  - `test_verdict_line_prefers_members_of_each_date_and_flags_uncertain`: a record with `momentum_pit` (2016–2022
    unreliable, 2023–today cagr 0.093 vs nifty 0.087, passed True) → the text contains "9%" "9%"… with the exact
    rounding, and "uncertain".
  - `test_verdict_line_falls_back_and_handles_no_record`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Door 3: today's momentum picks for your money, the reasons, the swap dates and the verdict"`.

### Task 2: The "Grow long-term" page and navigation

**Files:**
- Create: `stock-research/stock_research/grow_view.py` (`page_grow()`)
- Modify: `stock-research/stock_research/app.py` (`main()` adds the page as `"grow"`; the door link uses it),
  `stock-research/README.md`, `AGENTS.md`
- Test: `stock-research/tests/test_grow_view.py`, `stock-research/tests/test_home.py`

**Interfaces:**
- Consumes: Task 1, `tested.momentum_status`, `tested.record`, and `app._question_answer`.
- Produces: `page_grow() -> None`. From top to bottom:
  1. the title
  2. the verdict line (`st.info`)
  3. the money input
  4. *"If the swap were today · next swap <date> (scores use prices to <cutoff>)"*
  5. the picks table (Rank, Share, 6-month, 12-month, Price, Shares, Amount), or the note
  6. the spread note
  7. "Ask the mentor" (key `door3_ask`)
  8. "Your paper momentum portfolio", a small summary when started
  9. the caption

  The frames come from a `@st.cache_data(ttl=3600)` loader keyed by the newest price date.
- [ ] **Step 1: Write the failing AppTest tests** (script `from stock_research import grow_view\ngrow_view.page_grow()`,
  with `door_grow`'s frames loader patched to real-shaped frames):
  - `test_page_shows_verdict_swap_dates_and_picks_table`.
  - `test_changing_money_changes_n_and_quantities`.
  - `test_too_little_money_shows_the_note_and_no_table`.
  - `test_paper_portfolio_summary_when_started` (`momentum_status` patched with its real keys).
  - `test_page_never_changes_the_paper_book` (patch `momentum_start`, `momentum_check` and `rebalance` to raise; the
    page runs cleanly).
  - `test_main_has_three_pages` (test_home): Look up a share, Find a trade, Grow long-term.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement,** and add the README and AGENTS.md lines.
- [ ] **Step 4: Run** the new file, `test_home.py` and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Door 3: the Grow long-term page"`.

### Final checks (no code)

- Live-check with ₹1,00,000, ₹5,00,000 and ₹10,000. Confirm the N changes, the quantities, the dates and the
  verdict line against the Tested tab's numbers. Show screenshots before merging.
- Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately.
