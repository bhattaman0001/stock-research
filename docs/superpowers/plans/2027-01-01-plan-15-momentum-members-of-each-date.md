# Plan 15: Momentum tested with the Nifty 200 members of each date — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the "today's members" bias from the 10-year momentum test, and show the corrected result beside the biased one
and beside the official Nifty200 Momentum 30 yearly returns.

**Architecture:**
- NSE's change announcements become a committed CSV.
- A new module `stock_research/members.py` rebuilds the Nifty 200 of any date by applying those changes backwards from today's
  list.
- `tested.momentum_backtest` gains an optional `members_on` function, so it scores only that date's members, and it sells holdings
  whose prices stop.
- `tested.run_test` saves both results, the price coverage and the official-index comparison.
- The Swing page shows them.

**Tech Stack:** Python 3, pandas, SQLite, yfinance, Streamlit 1.68 AppTest, pytest, Workflow research agents (for building the
CSVs).

**Spec:** `docs/superpowers/specs/2026-12-31-momentum-member-bias-fix-design.md`

## Global Constraints

- **Data files are committed** under `stock-research/stock_research/reference/`. They are not in a `data/` folder, because `data/`
  is git-ignored.
  - `nifty200_changes.csv` has the columns `date,symbol,action,source,note`. `action` is `add` or `remove`. `date` is the
    effective date, ISO. `source` is the press-release URL.
  - `renames.csv` has the columns `old,new,date`.
  - `momentum30_official.csv` has the columns `year,total_return,source`, holding the official Nifty200 Momentum 30 TRI yearly
    returns.
- **The momentum rules are unchanged:**
  - score from 6 and 12 months, z-scores capped at ±3
  - top 30, equal weight
  - rebalance on the first trading day of June and December
  - delivery charges plus 0.05% slippage
  - periods 2016–2022 and 2023–today, beating the Nifty in both to pass
- **Reliability and flags:**
  - A period is "unreliable" if more than 5% of any of its rebalance dates' members have no price history.
  - A yearly gap above 10 percentage points against the official index is flagged.
  - A rebuilt list that is not within 195–205 members is reported.
- **Prices of companies that left:**
  - Downloaded with the existing `market_data.update_prices` and read with `load_prices`, so the glitch filter and the adjustments
    list apply to them too.
  - A renamed symbol's history is read under its current name.
- **Never places orders.** The paper momentum portfolio is untouched.
- Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`, never piped into a commit chain.

## Review Focus

1. A held share whose prices stop mid-period: it is sold at its last close on its last day, with slippage and charges, and never
   valued afterwards.
2. A rebalance date with a member that has no prices: it is skipped for scoring and counted in coverage, with no crash.
3. A rename inside the period: one continuous holding, not a sale and re-purchase.
4. Change dates that fall on holidays or weekends: the member list changes on the first trading day on or after that date.
5. `momentum_backtest(frames, nifty)` with no `members_on` gives exactly today's result (the paper portfolio and the old tests rely
   on it).

---

### Task 1: Build the change files (research, then checked data)

**Files:**
- Create: `stock-research/stock_research/reference/nifty200_changes.csv`, `renames.csv`, `momentum30_official.csv`,
  `README.md` (where each file came from)

**Process:**
- One Workflow research agent per half-year, from 2016-H2 to 2026-H2 (21 agents). Each reads the NSE press releases for that
  half-year on niftyindices.com / nsearchives and returns every Nifty 200 add or remove with its effective date and the release
  URL.
  - Nifty 200 = Nifty 100 + Nifty Midcap 100, so changes to either count.
- A second agent per half-year checks the list against the release text and returns disagreements.
- One agent reads the Nifty200 Momentum 30 factsheet and index dashboards and returns the official yearly total returns for
  2017–2026, with sources.
- Disagreements are settled by reading the release. Each settled item gets a `note`.

- [ ] **Step 1:** Run the research workflow. Save the three CSVs.
- [ ] **Step 2:** Commit `"Reference data: Nifty 200 changes since 2016, renames, official Momentum 30 yearly returns"`.

### Task 2: Members of any date

**Files:**
- Create: `stock-research/stock_research/members.py`
- Test: `stock-research/tests/test_members.py`

**Interfaces:**
- Produces:
  - `changes() -> pd.DataFrame`, which reads the CSV
  - `renames() -> dict[str, str]`, mapping old to current
  - `members_on(day: date, today: set[str], ch: pd.DataFrame | None = None) -> set[str]`
  - `check(today: set[str], dates: list[date]) -> list[dict]`, giving `{date, size, problem}` for sizes outside 195–205, or for a
    removal of a symbol that was not a member at that point

- [ ] **Step 1: Write the failing tests:**

```python
def test_members_are_rebuilt_backwards_from_today():
    ch = pd.DataFrame({"date": ["2024-03-28", "2025-09-29"], "symbol": ["BSE", "OLD"], "action": ["add", "remove"]})
    today = {"A", "BSE"}
    assert members.members_on(date(2026, 1, 1), today, ch) == {"A", "BSE"}
    assert members.members_on(date(2025, 1, 1), today, ch) == {"A", "BSE", "OLD"}           # before OLD left
    assert members.members_on(date(2024, 1, 1), today, ch) == {"A", "OLD"}                  # before BSE joined

def test_a_change_takes_effect_on_its_date():
    ch = pd.DataFrame({"date": ["2024-03-28"], "symbol": ["BSE"], "action": ["add"]})
    assert "BSE" in members.members_on(date(2024, 3, 28), {"BSE"}, ch)

def test_renames_map_to_the_current_symbol():
    assert members.renames()["ZOMATO"] == "ETERNAL"

def test_check_flags_a_wrong_size_and_an_impossible_removal():
    ch = pd.DataFrame({"date": ["2024-03-28"], "symbol": ["X"], "action": ["remove"]})
    out = members.check({"X"}, [date(2025, 1, 1)], ch)
    assert any("not a member" in p["problem"] for p in out) and any("size" in p["problem"] for p in out)

def test_the_real_file_rebuilds_about_200_members_every_half_year():
    today = set(pd.read_csv(...))   # the saved Nifty 200 list fixture of 31 Dec 2026
    assert members.check(today, [date(y, m, 1) for y in range(2017, 2027) for m in (6, 12)]) == []
```

  The last test keeps the checked-in data honest. Save today's 200 symbols as a test fixture, `tests/fixtures/nifty200_2026-12-31.txt`.
- [ ] **Step 2: Run** `tests/test_members.py`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `members_on`: start from `today`, then for each change with `date > day`, newest first, undo it (an
  add is removed, a remove is added back). Apply renames to every symbol.
- [ ] **Step 4: Run** the tests. The last test must pass on the real CSV: fix the CSV, never the check. Then run the suite.
- [ ] **Step 5: Commit** `"Members: rebuild the Nifty 200 of any date from NSE's changes"`.

### Task 3: Momentum backtest with each date's members, and shares that stop trading

**Files:**
- Modify: `stock-research/stock_research/tested.py`
- Test: `stock-research/tests/test_tested.py`

**Interfaces:**
- Produces: `momentum_backtest(frames, nifty, capital=100_000.0, members_on=None) -> dict`.
  - `members_on: Callable[[date], set[str]] | None`. When given, each rebalance scores only `frames` keys in
    `members_on(day)`.
  - The result gains `"coverage": [{"date", "members", "priced"}]` and, per period, `"unreliable": bool` (priced/members < 0.95
    on any rebalance date inside it).
  - Whether or not `members_on` is given, a held share whose price series has ended is sold at its last close, with slippage and
    charges, on the first day after its last price.

- [ ] **Step 1: Write the failing tests:**
  - `test_only_that_dates_members_can_be_bought`: a share that ranks first but isn't a member on the rebalance date is never held.
  - `test_a_share_that_stops_trading_is_sold_at_its_last_price`: its last close is 80; the portfolio's cash rises by about
    qty × 80 × (1 − slippage) minus charges; it is never valued after.
  - `test_coverage_marks_a_period_unreliable_above_5_percent_missing`: 30 members, 2 without prices, so unreliable.
  - `test_without_members_on_the_result_is_unchanged`: the existing momentum tests still pass unchanged.
- [ ] **Step 2: Run** `tests/test_tested.py`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** The stopped-share sale reuses `rebalance()`'s sell leg, with the target excluding that share.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Momentum backtest: members of each date, and shares that stop trading are sold"`.

### Task 4: Run both results and compare with the official index

**Files:**
- Modify: `stock-research/stock_research/tested.py`
- Test: `stock-research/tests/test_tested.py`

**Interfaces:**
- Produces: `run_test()` saves three keys: `"momentum"` (unchanged, today's members), `"momentum_pit"` (members of each date,
  with coverage) and `"momentum_official"` (`[{year, ours, official, gap, flag}]`, with `flag` set when |gap| > 10 points).
  - Frames for the point-in-time run = every symbol that was ever a member, current names via `renames()`, prices via
    `update_prices`/`load_prices`. A symbol that fails to download is skipped.
  - `record()` returns all three.

- [ ] **Step 1: Write the failing tests** (injected frames):
  - Both momentum keys are saved.
  - The official comparison flags an 11-point gap and not a 9-point one.
  - A failed download for one old member doesn't stop the run, and it is counted in coverage.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Tested strategies: momentum with members of each date, beside the official index"`.

### Task 5: Swing page

**Files:**
- Modify: `stock-research/stock_research/swing_view.py`, `stock-research/README.md`
- Test: `stock-research/tests/test_swing_view.py`

- [ ] **Step 1: Write the failing AppTest tests:**
  - With a saved record, the momentum rows are labelled "members of each date" and "today's members (biased)".
  - A yearly table has the columns Year, Ours, Official index, Gap, with "check the test" on flagged years.
  - An unreliable period shows "unreliable: prices missing for some members".
  - The pass/fail message uses the corrected result.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement**, and add a README line.
- [ ] **Step 4: Run** the view tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Swing page: momentum with members of each date, the biased result, and the official index"`.

### Final checks (no code)

- Run the real test. Show the user the corrected and biased results, the coverage and the yearly comparison before merging. No
  rule changes after seeing them.
- Live-check the Swing page. Run a fresh multi-reviewer Workflow review and fix Critical/Important findings test-first.
- Restart the app deliberately after the merge.
