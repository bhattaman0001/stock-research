# Plan 24: Grow long-term — a planner for any amount from ₹10 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** For amounts from ₹10 to ₹20,000, Grow long-term shows the whole-share combination of today's top 30
momentum shares that is closest to the tested portfolio. It also shows the selling costs at that size, one "why this
and not that" line, and an honest label. Above ₹20,000 the existing rules stay.

**Architecture:**
- A pure function `door_grow.plan_small(capital, top, dp_fee)` searches whole-share plans.
- `door_grow.picks` uses it when `capital ≤ config.PLANNER_MAX`.
- `grow_view` shows the plan, the costs and the label, and the money box starts at ₹10.

**Tech Stack:** Python 3.13, Streamlit 1.68, pytest + AppTest.

**Spec:** `docs/superpowers/specs/2027-01-02-small-amount-planner-design.md`

## Global Constraints

- **Ruling on the design's order** (its ₹1,000 example contradicts a strict "evenness before rank"):
  - A plan is **even enough** when every position's money is between **0.5× and 1.5×** the plan's average position.
  - Plans are compared by:
    1. the number of different shares (more first)
    2. even enough (yes first)
    3. the sum of ranks (lower first)
    4. money left (less first)
    5. the largest ÷ smallest position (smaller first)
  - Written as a sort key: `(-k, not even_enough, rank_sum, left, max_pos/min_pos)`.
- **Scope:**
  - `config.PLANNER_MAX = 20_000`. Above it, `picks` behaves exactly as today (the tested portfolio, or the labelled
    "skip unaffordable" version).
  - `config.DP_FEE = 15.0` (₹ per share name per sell day; the planner's sell-cost estimate), plus
    `technicals.charges_rupees(0, value)` for the percentage charges.
- **Search:**
  - Over today's top 30 (`tested.today_scores` order, last closes).
  - k goes from the largest feasible count (the sum of the k cheapest prices ≤ capital) down to 1.
  - For each k: a depth-first search over the names in rank order, pruned when the money left can't cover the
    remaining cheapest names. Quantities are set to make each position as close to `capital / k` as possible, with at
    least 1 share each. The money left then goes to the smallest positions one share at a time.
  - Stop at the first k that yields any plan, and return the best plan of that k by the key above.
  - **It must finish within 1 second** for any amount up to `PLANNER_MAX` on today's real 30 prices (there's a test).
- **Output:**
  - `plan_small(...) -> {"rows": [{rank, symbol, price, qty, amount}], "used", "left", "sell_cost", "sell_cost_pct",
    "even_enough", "why"}`.
  - `why` compares the plan with the rank-order one-each plan when they differ. Example: *"3 shares (Eternal, Nykaa,
    PNB) rather than 2 (Lenskart, PNB): more shares."*
  - Below the cheapest price, it returns no rows, and the note is *"Nothing fits yet: the cheapest of today's momentum
    shares is {SYM} at ₹{price}."*
- **Labels:**
  - Whenever the plan isn't the tested top-30-in-order portfolio: *"Closest whole-share version of the tested portfolio
    your amount allows — not the tested portfolio."*
  - The sell-cost line: *"Selling these later costs about ₹{x} ({pct}% of the money) each swap."*
- **The money box:** `min_value=10`, `step=100`, default 100,000 (unchanged).
- Display only: never touches the paper book. Tests copy real shapes (`tests/test_door_grow._frames`).
- Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`.

## Review Focus

1. **₹10 and amounts just under the cheapest price** give the plain "nothing fits" note and no table.
2. **The amount exactly equal to one share's price** buys that share with ₹0 left.
3. **A plan never spends more than the capital,** for every amount from ₹10 to ₹20,000 in ₹500 steps (a property
   test).
4. **Speed:** the worst case up to ₹20,000 stays under 1 second.
5. **Just above ₹20,000** the page shows exactly today's behaviour (the existing tests stay unchanged).

---

### Task 1: The search (pure)

**Files:**
- Modify: `stock-research/stock_research/config.py` (`PLANNER_MAX`, `DP_FEE`), `stock-research/stock_research/door_grow.py`
  (`plan_small`; `picks` uses it at or below `PLANNER_MAX`)
- Test: `stock-research/tests/test_door_grow.py`

**Interfaces:**
- Produces: `plan_small(capital: float, top: list[tuple[str, float, int]], dp_fee: float = config.DP_FEE) -> dict`,
  where `top` holds `(symbol, price, rank)` in rank order. `picks()` returns the same keys as today plus `planner:
  bool`, `sell_cost`, `sell_cost_pct` and `why`.

- [ ] **Step 1: Write the failing tests** (prices copying today's real ones where it matters):
  - `test_nothing_fits_below_the_cheapest_price`: ₹10 and ₹141 against a cheapest price of 141.31 → no rows, and the
    note names it.
  - `test_exact_price_buys_one_with_nothing_left`.
  - `test_more_different_shares_beat_more_of_one`: prices {A: 417 (rank 6), B: 387 (rank 8), C: 141 (rank 20), D: 728
    (rank 4)}, ₹1,000 → 3 distinct shares, never 2×A.
  - `test_even_enough_then_higher_ranks`: two even-enough 3-share plans → the lower rank sum wins.
  - `test_no_plan_lets_one_share_hold_most_money_when_an_even_one_exists`: ₹5,000 with a ₹2,708 share → if an
    even-enough plan with the same count exists, the ₹2,708 share isn't in it.
  - `test_never_spends_more_than_capital` (₹10..20,000 in ₹500 steps).
  - `test_sell_cost_includes_the_dp_fee_per_name`: 3 names → `sell_cost ≥ 3 × DP_FEE`, and the percentage is
    computed from `used`.
  - `test_fast_enough`: the worst case over ₹500 steps up to ₹20,000 on 30 real-shaped prices is < 1 s.
  - `test_above_planner_max_is_unchanged`: ₹20,001 → `planner` is False, with the same rows as before this change.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Grow long-term: the closest whole-share plan for small amounts, with its selling costs"`.

### Task 2: The page

**Files:**
- Modify: `stock-research/stock_research/grow_view.py`, `stock-research/README.md`
- Test: `stock-research/tests/test_grow_view.py`

- [ ] **Step 1: Write the failing AppTest tests:**
  - ₹10 shows the "Nothing fits yet" note.
  - ₹1,000 shows the planner table (Rank, Share, Price, Shares, Amount), the "Closest whole-share version…" label, the
    sell-cost line, and the "why" line when present.
  - The box accepts ₹10 (min 10).
  - ₹50,000 shows no planner label (the existing behaviour).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement,** and add the README line.
- [ ] **Step 4: Run** the view tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Grow long-term: the small-amount plan on the page"`.

### Final checks (no code)

- Live-check ₹10, ₹150, ₹500, ₹1,000, ₹5,000, ₹20,000 and ₹25,000 on real prices. Show the plans before merging.
- Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately.
