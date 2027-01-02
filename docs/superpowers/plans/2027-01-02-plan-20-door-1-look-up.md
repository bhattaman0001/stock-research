# Plan 20: Door 1 — Home and "Look up a share" — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The home page opens with three door cards. Looking up a share shows one calm **mentor card**: the long-term
verdict and amount, today's momentum rank, a financials panel, a technicals panel and a way to ask the mentor. The
full report sits one switch away.

**Architecture:**
- A new pure module, `stock_research/door_lookup.py`, turns an existing share card (from `research.analyse_listed`)
  into the mentor card's lines. Every value is read from the card; a missing value drops its line.
- `tested.momentum_rank` scores today's Nifty 200 once per price date.
- `card_view.render_mentor_card` draws it, with a "Summary | Full report" segmented control. The full report is
  today's `render_card`, unchanged.
- `app.py`'s start block moves to `st.navigation` with the Look up page (`page_home`, unchanged as a function), and
  the home page gains the door cards.

**Tech Stack:** Python 3.13, Streamlit 1.68 (`st.navigation`, `st.Page`, `st.page_link`, `st.segmented_control`),
pandas, pytest + AppTest.

**Spec:** `docs/superpowers/specs/2027-01-02-three-doors-mentor-design.md` (Door 1, and decisions 8, 9, 10, 11, 12)

## Global Constraints

- **Python computes every number; the model only explains.** The mentor card shows only values present in the card
  dict or returned by `momentum_rank`. A value that is `None` or missing drops its line and is never filled in.
- **`page_home()` keeps its name and stays callable on its own**, because the tests run
  `AppTest.from_string("from stock_research import app\napp.page_home()")`.
  - `st.navigation` and `st.set_page_config` live only in `app.py`'s `if __name__ == "__main__":` block.
  - The widget keys `inv_type`, `chat_input`, `ask_model`, `choice_{id}_{n}`, `clear_history` and `open_*` keep
    their names.
- **No `st.expander` in the main area of the first screen.** The tests assert there are none. The switch between the
  summary and the full report is `st.segmented_control("View", ["Summary", "Full report"], key=f"door1_view_{key}")`,
  defaulting to "Summary".
- The mentor is asked **on click** ("Explain this card"), through the existing question path (`_question_answer` with
  the share as its subject), so the existing number check applies. There are no automatic model calls on lookup.
- **Momentum rank uses today's scores:** `momentum_scores(frames, asof=newest_price_date + 1 day)` over the Nifty 200
  frames from `tested._load_universe()`, with top = `tested.MOM_TOP` (30). It is labelled "if the swap were today". It
  never touches `momentum_book`.
- **Door cards for 2 and 3** open today's screens until their doors ship: "Find a trade" opens the Practice dialog and
  "Grow long-term" opens the Swing dialog. Both use the existing `reopen_practice` / `reopen_swing` session keys.
- Funds, schemes, bonds, ETFs and other products keep their existing views, unchanged.
- The "not a licensed advisor" line goes on the mentor card. Material icons and sentence case throughout.
- Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`.

## Review Focus

1. **A share outside the Nifty 200, or with under a year of prices,** shows "Momentum: not scored (not in the Nifty
   200 list)" or "(too little history)" and never crashes.
2. **A card missing the valuation, the metrics or the 210 rows `snapshot` needs** shows the remaining panels only.
3. **Switching to "Full report" and back** keeps the same share and never reruns `analyse_listed` (it reads
   `session_state["cards"]`).
4. **Existing home tests still pass:** the same keys, no main-area expander, the same choice buttons and the market
   tint.
5. **The momentum rank is computed once per newest price date,** not once per lookup: a second lookup the same day
   doesn't rescore 200 shares.

---

### Task 1: Today's momentum rank for one share

**Files:**
- Modify: `stock-research/stock_research/tested.py`
- Test: `stock-research/tests/test_tested.py`

**Interfaces:**
- Produces: `momentum_rank(symbol: str, frames: dict | None = None, asof=None) -> dict`, returning
  `{"status": "ranked"|"not_listed"|"short_history", "rank": int|None, "of": int, "in_top": bool, "asof": str}`.
  - When `frames` is None, it loads `_load_universe()`.
  - `asof` defaults to the newest date in the frames plus 1 day.
  - The result is memoised per `(symbol, asof)` in a module dict, and the full score Series per `asof`.

- [ ] **Step 1: Write the failing tests:**
  - `test_momentum_rank_places_the_strongest_share_first`: 3 synthetic frames of 300 days with different trends →
    the strongest has `rank == 1`, and `in_top` is True.
  - `test_momentum_rank_for_a_share_not_in_the_frames_is_not_listed`: `status == "not_listed"`, `rank is None`.
  - `test_momentum_rank_short_history`: a frame of 100 days → `"short_history"`.
  - `test_momentum_rank_scores_once_per_date`: patch `momentum_scores` to count calls; two symbols on the same `asof`
    → 1 call.
- [ ] **Step 2: Run** `tests/test_tested.py -k momentum_rank`. Expected: FAIL (no attribute).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Momentum rank of one share today, scored once per price date"`.

### Task 2: The mentor card's lines (pure)

**Files:**
- Create: `stock-research/stock_research/door_lookup.py`
- Test: `stock-research/tests/test_door_lookup.py`

**Interfaces:**
- Consumes: the `research.analyse_listed` card dict (keys `symbol`, `name`, `verdict`, `snap`, `metrics`, `value`,
  `flags`, `setup`, `holding`, `quote`, `stats`), `verdict.decide(card)`, `valuation.stretch(v)`,
  `allocation.size_share` / `in_shares` (as `_invest_block` uses them), and `momentum_rank` from Task 1.
- Produces: `mentor_card(card: dict, rank: dict | None) -> dict`, with keys:
  - `headline`: `{symbol, name, price, as_of}`
  - `verdict`: `{call, hold, amount_line}`
  - `momentum_line`: str
  - `financials`: list[str]
  - `technicals`: list[str]
  - `facts`: list[str], the same values as plain fact lines for the mentor

- [ ] **Step 1: Write the failing tests** (hand-built card dicts):
  - `test_verdict_line_uses_decide_and_the_amount`: with `decide` giving "Invest" / "5+ years" and an allocation of
    ₹40,000 → `verdict.call == "Invest"`, `hold == "5+ years"`, and `"₹40,000"` in `amount_line`.
  - `test_financials_include_growth_roe_debt_valuation_and_flags`: with `metrics` having `eps_cagr_all=0.11`,
    `roe=0.24`, `debt_equity=0.1`, a valuation `stretch` label `"fair"` and 2 flags → lines containing
    `"11%"`, `"24%"`, `"0.1"`, `"fair"`, `"2 red flags"`.
  - `test_technicals_include_trend_levels_volatility_and_setup`: `snap` has trend "up", close above both averages, a
    nearest support at 3,320 and resistance at 3,560, and `volatility_pct` 1.4; `setup` names a setup → the lines
    mention each.
  - `test_missing_values_drop_their_lines`: a card with no `value`, empty `metrics` and no `snap` → `financials` and
    `technicals` hold only lines whose values exist (possibly empty lists), and no line contains "None" or "nan".
  - `test_momentum_line_for_each_status`: `"ranked"` → `"rank 12 of 196 — in the top 30 (if the swap were today)"`;
    `"not_listed"` → `"not scored (not in the Nifty 200 list)"`; `"short_history"` → `"not scored (too little
    history)"`.
  - `test_facts_hold_the_same_numbers_as_the_lines`: every number in `financials`, `technicals` and the verdict
    appears in `facts`.
- [ ] **Step 2: Run.** Expected: FAIL (no module).
- [ ] **Step 3: Implement.** Percentages use one decimal at most; rupees use Indian grouping, as `card_view._amt`
  does.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Door 1: the mentor card's lines from the existing share card"`.

### Task 3: Drawing the mentor card

**Files:**
- Modify: `stock-research/stock_research/card_view.py` (add `render_mentor_card`),
  `stock-research/stock_research/product_views.py` (`_listed_view` calls it)
- Test: `stock-research/tests/test_door_lookup.py`, plus existing home/report tests adjusted only where they read
  full-card text (they switch the view to "Full report" first)

**Interfaces:**
- Consumes: `mentor_card` (Task 2), `momentum_rank` (Task 1), and the existing `render_card`.
- Produces: `render_mentor_card(card: dict, key=0) -> None`, which draws:
  1. the headline and price time
  2. the verdict line
  3. the momentum line
  4. two `st.container(border=True)` columns, "Financials" and "Technicals", with their lines
  5. the "Explain this card" button (key `door1_explain_{key}`), which asks the existing question path about the
     share
  6. the segmented control, where "Full report" calls `render_card(card, key)`
  7. the caption: *"Numbers are worked out by the app's rules; the mentor only explains them. This is research, not
     advice: I am not a licensed advisor."*
  - The rank comes from a `@st.cache_data(ttl=3600, show_spinner=False)` wrapper keyed by symbol and newest price date.

- [ ] **Step 1: Write the failing AppTest tests** (the card is injected into `session_state["cards"]`, and the
  `analyse_listed` fixture is as in `test_home.py`):
  - `test_lookup_shows_the_mentor_card_by_default`: the verdict line, "Financials", "Technicals" and the momentum line
    are present, and the full card's numbered expander bars are absent.
  - `test_full_report_switch_shows_todays_card_without_a_new_analysis`: set the segmented control to "Full report" →
    the full card text appears, and `analyse_listed` is called once in total.
  - `test_explain_this_card_asks_the_existing_question_path`: clicking `door1_explain_0` puts one question turn about
    the symbol into `pending_question`.
  - `test_no_expander_on_the_first_screen_still_holds`: `not at.main.expander`.
  - `test_a_fund_still_shows_its_existing_view`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement,** and update any existing test that reads full-card text to switch to "Full report" first.
  Never weaken an assertion.
- [ ] **Step 4: Run** the new file, `test_home.py`, `test_report*.py`, `test_decision.py`, `test_live_quote.py`,
  `test_journal.py`, then the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Door 1: the mentor card, with today's full report one switch away"`.

### Task 4: Home page doors and page navigation

**Files:**
- Modify: `stock-research/stock_research/app.py`, `stock-research/README.md`, `AGENTS.md`
- Test: `stock-research/tests/test_home.py`

**Interfaces:**
- Produces:
  - `door_cards() -> None`, drawn at the top of `page_home()` above the search box. It shows three bordered cards in
    one `st.columns(3)`:
    - "Look up a share" (`:material/search:`), which focuses the search
    - "Find a trade" (`:material/swap_vert:`), which opens the Practice dialog via `reopen_practice`
    - "Grow long-term" (`:material/trending_up:`), which opens the Swing dialog via `reopen_swing`

    Each has one line of description and a button (keys `door_lookup`, `door_trade`, `door_grow`).
  - `main()`, the new start: `st.set_page_config(...)` as today, then
    `st.navigation([st.Page(page_home, title="Look up a share", icon=":material/search:", default=True)],
    position="top").run()`. The `__main__` block calls `main()`.
- [ ] **Step 1: Write the failing tests:**
  - `test_home_shows_three_door_cards`: the three titles, and the buttons `door_lookup`, `door_trade`, `door_grow`.
  - `test_find_a_trade_door_opens_practice`: clicking `door_trade` sets `reopen_practice`.
  - `test_grow_door_opens_swing`: clicking `door_grow` sets `reopen_swing`.
  - `test_main_uses_navigation_with_the_look_up_page`: patch `st.navigation` to capture the pages; `app.main()`
    passes exactly one page titled "Look up a share" whose callable is `page_home`.
  - The existing home tests are unchanged and pass.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement,** and add the README and AGENTS.md lines (the pages list, and that `st.navigation` lives
  only in `main()`).
- [ ] **Step 4: Run** `test_home.py` and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Home: three doors, and page navigation with Look up as the first page"`.

### Final checks (no code)

- Live-check in the browser with 3 shares:
  - a Nifty 200 share (ranked)
  - a share outside the Nifty 200
  - a recently listed share (short history)

  Also check one fund, and switch to "Full report" and back. Show the user screenshots before merging.
- Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately (the entry is now `main()`, and
  `run_dashboard.sh` is unchanged because it still runs `app.py`).
