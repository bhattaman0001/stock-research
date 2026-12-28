# Plan 2: New numbers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Six new figures on the share card, all computed in Python and none feeding a call: cash against profit, P/E today against past years, what moves the worth, the holding-period range, insider trades, and the effect of FII/DII on this share. The report (Plan 4) shows them.

**Architecture:** Each figure is one pure function that takes data in and returns a plain dict, plus a thin fetch where NSE is involved (through `nse_gateway`, as in Plan 1). New code goes where its inputs live: `fundamentals.py` (cash against profit, past P/E), `valuation.py` (sensitivity grid), a new `price_range.py` (holding-period range), `nse_data.py` (insider trades, FII/DII effect, today's P/E). `research.nse_view`/`analyse_listed` add them to the card after every call is made, each wrapped by `_quiet` so a failure leaves the figure out.

**Tech Stack:** Python 3.11+, pandas, sqlite3, pytest; nselib 2.5.1 (pinned in Plan 1).

**Spec:** `docs/superpowers/specs/2026-12-28-report-and-data-design.md` (Goals 2; "Calls made while writing this up"; "Additions (2026-12-28, after Plan 1)").

## Global Constraints

- Display only: no figure here changes `card["verdict"]`, `card["short"]`, `card["three"]` or the price history the calls use.
- Python computes every number; no model in this plan.
- Marks: only cash against profit gets one (average of the years shown: 80%+ ✅, 50–80% ⚠️, under 50% ❌, labelled a rule of thumb). Everything else: numbers and arrows, no mark.
- Not shown where meaningless: cash against profit and the worth grid for lenders (`kind == "bank"` or `valuation.financial_kind == "lender"`) and REITs/InvITs; shareholding-based figures for ETFs, funds and trusts.
- Every NSE request through `nse_gateway.fetch` with a `valid` shape check; tests never touch the network (fakes injected; conftest already blocks `news._nse`, `nse_data._library`, `nse_data._flows_library`; add a block for any new library route).
- All existing tests keep passing (458 today).
- Branch `plan-2-new-numbers`; after the last task ask "Merge into main?"; on yes: fast-forward, run tests, delete the branch, push.

## Review Focus

1. A company with negative profit in a year (cash ÷ profit is meaningless): that year is left out of the ratio and the average, not shown as a huge or negative percentage.
2. EPS of zero or negative at a year end: that year's P/E is "n/a", not infinity or a negative P/E.
3. Fewer than 2 years of price history: the holding-period range for 1 year and 3 years is left out rather than built from a handful of windows (need at least 60 windows).
4. Insider disclosures with values as text with commas, "-" or "Nil": parsed as numbers or skipped, never crashing the card.
5. FII/DII effect with fewer than 4 quarters, or quarters whose next-quarter price is not yet known: the latest quarter is left out of the effect table and the count says how many quarters were used.

---

### Task 1: Cash against profit

**Files:** Modify `stock-research/stock_research/fundamentals.py`; Test `stock-research/tests/test_new_numbers.py` (new)

**Interfaces:** Produces `cash_vs_profit(symbol: str, inc: pd.DataFrame | None = None, cfs: pd.DataFrame | None = None) -> dict | None` → `{"years": [{"year": "FY2026", "ratio": float}], "average": float, "mark": "✅"|"⚠️"|"❌", "note": "rule of thumb: 80%+ is healthy"}`; `None` with fewer than 2 usable years. Uses `series(cfs, "Operating Cash Flow")` and `series(inc, "Net Income Common Stockholders", "Net Income")`; statements default to `load_statement(symbol, "income"/"cashflow")`.

- [ ] **Step 1: Write the failing tests**
```python
def test_cash_against_profit_per_year_and_its_mark():
    inc, cfs = _statements(profit=[100, 100, 100], cash=[90, 110, 60])
    out = fundamentals.cash_vs_profit("X", inc, cfs)
    assert [round(y["ratio"], 2) for y in out["years"]] == [0.9, 1.1, 0.6] and round(out["average"], 3) == 0.867 and out["mark"] == "✅"

def test_a_loss_year_is_left_out_of_cash_against_profit():
    inc, cfs = _statements(profit=[100, -50, 100], cash=[40, 30, 50])
    out = fundamentals.cash_vs_profit("X", inc, cfs)
    assert len(out["years"]) == 2 and out["mark"] == "❌"
```
(`_statements` builds yfinance-shaped frames: rows are item names, columns year-end timestamps, newest first.)
- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_new_numbers.py -v`. Expected: FAIL (no `cash_vs_profit`).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the file, then the suite. Expected: all pass.
- [ ] **Step 5: Commit** `"Cash against profit, year by year, with a rule-of-thumb mark"`.

### Task 2: P/E today against past years

**Files:** Modify `fundamentals.py`, `nse_data.py`; Test `test_new_numbers.py`

**Interfaces:**
- `nse_data.pe_today(symbol: str, today: date | None = None, get=None) -> dict | None` → `{"pe": float, "date": str}` from NSE's `PE_DDMMYYYY.csv` (`https://nsearchives.nseindia.com/content/equities/peDetail/PE_{stamp}.csv`), stepping back over days with no file like `latest_days`; library backup `nselib.capital_market.pe_ratio` (blocked in conftest as `nse_data._pe_library`). Valid shape: a non-empty list of rows with a `SYMBOL` key.
- `fundamentals.pe_history(symbol: str, prices: pd.DataFrame, inc: pd.DataFrame | None = None) -> list[dict]` → newest first `[{"year": "FY2026", "pe": float | None}]`: year-end close (last close on or before the column date) ÷ that year's EPS (`series(inc, "Diluted EPS", "Basic EPS")`); EPS ≤ 0 → `None`.

- [ ] **Step 1:** Failing tests: PE CSV fixture with ITC 19.81 → `pe_today` 19.81; a holiday steps back; `pe_history` with EPS [10, 8, -1] and year-end closes [200, 160, 150] → [20.0, 20.0, None].
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement (gateway key `pe:{day}`, saved without age limit like a past bhavcopy; remember missing past days via `nse_missing` with a `pe:` prefix or a second table).
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"P/E today from NSE against each past year end"`.

### Task 3: What moves the worth

**Files:** Modify `valuation.py`; Test `test_new_numbers.py`

**Interfaces:** `sensitivity(x: dict) -> dict | None` where `x` is `valuation.inputs(...)`'s dict → `{"growths": [g×0.5, g, g×1.3], "discounts": [0.11, 0.12, 0.13], "values": [[per-share value]*3]*3}` (rows = growth, columns = discount), each value `max(0, (project(start, g, d) + cash − debt) / shares)`, growth capped at `MAX_GROWTH * 1.3` as in `fair_value`. `None` when `x` is missing or not ok. `fair_value` adds `"sensitivity": sensitivity(x)` to its cash-flow result only.

- [ ] **Step 1:** Failing tests: the middle cell equals `fair_value`'s base case for the same inputs (computed in the test from `valuation.project`); values rise with growth and fall with discount across the grid; lender result has no `"sensitivity"`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"What moves the worth: value at three growth rates and three discount rates"`.

### Task 4: Holding-period range

**Files:** Create `stock-research/stock_research/price_range.py`; Test `test_new_numbers.py`

**Interfaces:** `holding_range(close: pd.Series) -> list[dict]` → one row per horizon in `HORIZONS = {"3 months": 63, "6 months": 126, "1 year": 252, "3 years": 756}` with at least `MIN_WINDOWS = 60` windows: `{"horizon", "worst_10": float, "middle": float, "best_10": float, "loss_share": float, "windows": int}` (returns as fractions; percentiles 10/50/90 of `close.shift(-n)/close - 1`). Constant `RANGE_HELP = "Every past stretch of this length in the share's own history, so stretches overlap. What happened before, not a forecast."`

- [ ] **Step 1:** Failing tests: a steady 10%-a-year series → 1-year middle ≈ 0.10 and `loss_share` 0; a 300-day series → no "1 year" or "3 years" row; a series falling 20% over its length → `loss_share` > 0.5 for 6 months.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"Holding-period range from the share's own past"`.

### Task 5: Insider trades

**Files:** Modify `nse_data.py`; fixtures `tests/fixtures/nse/pit.json`, `sast.json` (from the live shapes seen: PIT rows with `personCategory`, `acqMode`, `tdpTransactionType`, `secVal`, `secAcq`, `date`; SAST rows with `acquirerName`, `acqSaleType`, `totSaleShare`/`totAcqShare`, `totAftShare`, `timestamp`); Test `test_new_numbers.py`

**Interfaces:**
- `insiders(symbol: str, months: int = 12, today: date | None = None, get=None) -> dict` → `{"buys": {"count": int, "value": float}, "sells": {"count": int, "value": float}, "pledges": int, "people": [{"name", "role", "side", "value", "date"}] (newest 5), "big_holders": [{"name", "side", "change": float, "after": float, "date"}] (newest 3)}`. Only `personCategory` in Promoters / Promoter Group / Director / Key Managerial Personnel; only `acqMode` "Market Purchase" / "Market Sale" (case-insensitive contains "market"); pledges = `acqMode` containing "pledge". Shape checks: PIT `dict` with list `data`; SAST `dict` with list `data`.
- Constants `INSIDER_NAME = "Insider trades"`, `INSIDER_HELP = "Promoters, directors and top managers buying or selling the company's shares with their own money, as they must report to NSE."`

- [ ] **Step 1:** Failing tests: a market buy by a Director and a market sale by Promoter Group counted with ₹ values; a Gift and an ESOP row left out; an "Immediate relative" row left out; `secVal` "8,778,000" and "-" parsed or skipped; SAST row → "sold 0.32%, now 3.17%".
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement (gateway keys `pit:{symbol}`, `sast:{symbol}`, max age 7 days).
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"Insider trades and large holders from NSE"`.

### Task 6: The effect of FII and DII on this share

**Files:** Modify `nse_data.py`; Test `test_new_numbers.py`

**Interfaces:**
- `nse_data.holding(symbol, quarters=12, ...)` already exists; the card asks for 12.
- `institution_effect(holding: list[dict], close: pd.Series) -> dict | None` → `{"rose": {"quarters": int, "next_return": float}, "fell": {...}, "used": int}`: for each quarter except the newest whose next quarter-end price exists, FII+DII change vs the previous quarter (rose if > +0.25 points, fell if < −0.25, else ignored), and the share's return from that quarter-end to the next quarter-end; averages per group. `None` with fewer than 4 usable quarters.
- Constants `EFFECT_HELP` (the fixed explanation from the spec, ≤ 3 short sentences) and `EFFECT_NOTE = "This share's past only, {n} quarters; not tested as a rule."`

- [ ] **Step 1:** Failing tests: 6 quarters with alternating rises/falls and a price series → correct group counts and average next-quarter returns; 3 quarters → `None`; the newest quarter never used.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"What FII and DII moves meant for this share before"`.

### Task 7: The new figures on the card

**Files:** Modify `research.py`; Test `test_new_numbers.py`

**Interfaces:** Card keys, each wrapped by `_quiet`: `card["cash_profit"]`, `card["pe"] = {"today": pe_today(...), "history": pe_history(...)}`, `card["value"]["sensitivity"]` (from Task 3), `card["range"] = holding_range(close)`, `card["nse"]["insiders"]`, `card["nse"]["effect"]` (`nse_view` asks `holding(sym, 12)` and computes the effect from it and `close`). Kind rules from Global Constraints.

- [ ] **Step 1:** Failing test: an ETF card has `range` but no `cash_profit`/insiders/effect; a stock card built with fakes has all keys; the verdict is identical with every new function raising (extends Plan 1's `_card` helper).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `"Put the new figures on the share card"`.

### Task 8: Live check, review, clean-up

- [ ] **Step 1:** Call `research.analyse_listed`'s new parts directly for ITC, RELIANCE and HDFCBANK (a lender) against live NSE/Yahoo; check each figure against NSE's website pages in the browser pane (P/E, one insider row, shareholding) and note it in the ledger.
- [ ] **Step 2:** If any `query_log`/`decisions` rows were written, back up and delete them by exact id.
- [ ] **Step 3:** Fresh whole-branch review; fix Critical/Important test-first; then ask "Merge into main?".
