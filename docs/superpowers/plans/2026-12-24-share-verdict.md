# One Verdict Per Share Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A share card that opens with one verdict (Invest / Invest small / Wait / Don't invest) and a holding duration, backed by numbered reasons, then four short lines on the business.

**Architecture:** A new pure module `stock_research/verdict.py` decides from the card's existing fields (health score, red flags, metrics, fair value, trend). `research.analyse_listed` stores it as `card["verdict"]`; `app.py` draws it at the top and drops the time-frame panel. The chart only sets timing.

**Tech Stack:** Python 3.13, Streamlit 1.68 (AppTest for screen tests), pytest.

**Spec:** `docs/superpowers/specs/2026-12-24-share-verdict-design.md`

## Global Constraints
- No amount and no share counts anywhere in the verdict.
- The chart never changes the yes/no; only "buy now" vs "buy in 3 parts over 3 months".
- Every reason carries its number.
- ETFs, index funds and REITs keep their own view (no business verdict).
- Thresholds: health 65+ strong, 45-64 average, under 45 weak; 2+ red flags = weak; cheap = worth at least 20% above price; worth over 2x the price = treated as fair; 5+ years when profit growth and ROE are both 15%+.

## Review Focus
- No health score (new listing, missing statements): verdict "Not enough data", never a crash. (Task 1 test)
- No fair value (insurer / failed value): judged on business alone and said so. (Task 1 test)
- Worth over twice the price: treated as fair with a data note, not "cheap". (Task 1 test)
- A strong business in a downtrend: still Invest, timing "buy in 3 parts over 3 months". (Task 1 test)
- An ETF or REIT: no verdict box, old view stays. (Task 3 test)

---

### Task 1: The verdict rules

**Files:**
- Create: `stock-research/stock_research/verdict.py`
- Test: `stock-research/tests/test_verdict.py`

**Interfaces:**
- Produces: `decide(card: dict) -> dict | None` returning `{"call": str, "colour": str, "hold": str, "timing": str | None, "reasons": list[str], "business": str, "price": str | None}`; None for kinds outside `("stock", "bank")`.
- Reads: `card["kind"]`, `card["quality"]["score"]`, `card["flags"]`, `card["value"]` (`ok`, `margin`, `cases.base`, `price`, `implied_growth`, `inputs.growth_seen`), `card["snap"]["trend"]`, and `card.get("metrics", {})` keys `profit_cagr_all` and `roe` (Task 2 adds `card["metrics"]`).

- [ ] **Step 1: Write the failing tests** — a `card()` helper building the fields above; parametrized cases:
  - score 80, no flags, margin +0.30, profit_cagr_all 0.18, roe 0.20 → call "Invest", hold "5+ years"
  - score 70, margin 0.0 (is_fair True), growth 0.10 → "Invest", "3-5 years"
  - score 70, margin -0.40, not fair → "Wait", a reason containing "becomes fair below ₹"
  - score 55, margin +0.30 → "Invest small", hold contains "until it reaches about ₹"
  - score 55, fair → "Wait"; score 55, expensive → "Don't invest"
  - score 40 → "Don't invest"; score 80 with 2 flags → "Don't invest"
  - score None → "Not enough data"
  - value None, score 80 → "Invest" with a reason containing "fair price could not be worked out"
  - margin +1.5 → business strong → "Invest" and a reason containing "too good to be true"
  - trend "downtrend" on an Invest → timing "Buy in 3 parts over 3 months"; uptrend → "Buy now"
  - kind "etf" → None; every non-None result has no "share" count and every reason contains a digit
- [ ] **Step 2: Run** `cd stock-research && .venv/bin/python -m pytest tests/test_verdict.py -q` — Expected: FAIL (module missing)
- [ ] **Step 3: Implement `decide(card)`** in `verdict.py` with the spec's table; cheap = `margin >= 0.20 and margin <= 1.0`; fair = `valuation.is_fair(value)` or `margin > 1.0`; colours: Invest green, Invest small green, Wait gray, Don't invest red, Not enough data gray.
- [ ] **Step 4: Run** the same command — Expected: all pass
- [ ] **Step 5: Commit** `git add stock-research/stock_research/verdict.py stock-research/tests/test_verdict.py && git commit -m "Add the one-verdict rules for shares"`

### Task 2: Put the verdict on the card and in the model's facts

**Files:**
- Modify: `stock-research/stock_research/research.py` (card dict in `analyse_listed`, `card_lines`)
- Test: `stock-research/tests/test_verdict.py`

**Interfaces:**
- Consumes: `verdict.decide(card)`.
- Produces: `card["metrics"]: dict[str, float]` (the metrics already computed there) and `card["verdict"]`; `card_lines` starts with `"Verdict (Python rules): <call>, hold <hold>."` plus one line per reason.

- [ ] **Step 1: Test** `test_card_lines_start_with_the_verdict`: a card with `verdict` set → `card_lines(card)[0].startswith("Verdict (Python rules): Invest, hold 5+ years")`.
- [ ] **Step 2: Run** — Expected: FAIL
- [ ] **Step 3: Implement** — add `"metrics": metrics` to the card dict; set `card["verdict"] = verdict.decide(card)` after `card["value"]` is set (inside try/except, None on error); prepend the lines in `card_lines`.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q` — Expected: all pass
- [ ] **Step 5: Commit** `git commit -am "Store the verdict on the share card"`

### Task 3: The screen: verdict first, time frames gone

**Files:**
- Modify: `stock-research/stock_research/app.py` (`render_card` bars list, the "Should you buy, and how many?" bar and `_horizons`/`next_step`/`_sizing_form` that only it uses)
- Test: `stock-research/tests/test_home.py`

**Interfaces:**
- Consumes: `card["verdict"]`.

- [ ] **Step 1: Tests**
  - `test_a_share_opens_with_one_verdict_and_no_time_frames`: a stock card with a verdict → markdown contains `"### :green[Invest]"` and `"hold 5+ years"`; no segmented control with key starting `hz_`; no text "shares ·"; the expander labels contain "Is it a good business?" and none contain "Should you buy, and how many?"
  - `test_an_etf_has_no_verdict_box`: kind "etf" → no "### :" verdict heading, page draws without exception.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_home.py -q` — Expected: the new tests FAIL
- [ ] **Step 3: Implement** — a bordered box above the bars: heading `### :{colour}[{call}]`, then `**Hold:** {hold}` and `**When:** {timing}` (when set), then the reasons as bullets, then four lines: business (score and sector), profits (`profit_cagr_all` growth a year, `roe`), giving back (dividends paid in the last 365 days from `fundamentals.load_dividends(symbol)` as a % of the price, or "no dividend in the last year"), owners (promoter and institution holding). Remove the "Should you buy" bar and delete the functions only it used (re-run the dead-function finder used earlier).
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q` — Expected: all pass (update or delete tests that asserted the removed panel)
- [ ] **Step 5: Live check** with AppTest on `TCS`, `ITC`, `IOC`: verdict box present, no exception; then delete test rows from `query_log` and `decisions` made during the check.
- [ ] **Step 6: Commit** `git commit -am "Open each share with one verdict and drop the time-frame panel"`
