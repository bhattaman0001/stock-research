# Buffett and Coffee Can in the Final Verdict Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Graham and Lynch with a weighted Buffett test and a 10-year Coffee Can test from NSE filings, and let both move the long-run verdict one step when they agree, behind a switch that a past test can turn off.

**Architecture:** A new `annual_results.py` fetches and stores NSE's yearly filings and builds per-year sales and return on equity. `checklists.py` keeps only `buffett` (weighted, deal-breakers) and adds `coffee_can`. `verdict.decide` reads `card["checklists"]` and applies a one-step adjustment when `INVESTOR_ADJUST` is on. A past-test script measures Coffee Can passes 2015–2021 on the point-in-time universe.

**Tech Stack:** Python, pandas, SQLite, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-29-investor-checks-design.md`

## Global Constraints
- Buffett deal-breakers: ROE ≥ 0.15; debt/equity ≤ 0.5 (skipped for lenders). Points: ROE 25, margin 20, cash 20, debt 15, growth 10, price 10. Pass = no deal-breaker failed and ≥ 70 of the points checked, scaled to 100; < 3 rules checkable → not known.
- Coffee Can: sales growth ≥ 0.10 and ROE ≥ 0.15 in every year over the last 10; 5–9 years → tested on those, labelled "N of 10 years"; < 5 → "too new" (neutral). Lenders: ROE only. ROE = net profit ÷ (share capital + reserves), year end.
- One basis per company: consolidated if present for every year used, else standalone.
- Verdict: both pass → one step up (Invest small → Invest; Invest → hold 5+ years); both fail → one step down (Invest → Invest small → Wait); otherwise no change. Never raise Don't invest, Wait, Not enough data, an expensive price or a weak business.
- `INVESTOR_ADJUST = True` in `verdict.py`. No network or model in tests. Not advice; never place orders.

## Review Focus
1. Missing checklists (scanner cards, funds, a failed fetch) must leave the call unchanged.
2. A company switching between consolidated and standalone across years must not be mixed in one series.
3. Negative or zero equity → ROE for that year is not computed (the year fails Coffee Can), never a divide error or a huge positive.
4. The past test must use only filings broadcast before each start date.
5. Lender detection must match the existing `checklists.run` rule so banks skip debt, margin and cash.

---

### Task 1: NSE annual results store
**Files:** Create `stock_research/annual_results.py`; Test `tests/test_annual_results.py`
**Produces:** `fetch(symbol, get=None) -> int` (rows saved in table `annual_results(symbol, year_end, basis, sales, net_profit, equity, filed, PRIMARY KEY(symbol, year_end, basis))`, amounts in ₹ crore; old format from `resultsData2` `re_net_sale`, `re_net_profit`, `re_pdup` + `re_res_reval` in lakhs; new format from the 2018+ detail/XBRL, field names found in the live check); `history(symbol) -> DataFrame` (index year_end; cols sales, net_profit, equity; one basis per the rule; newest missing years filled from stored yfinance statements).
- [ ] Failing tests with a fake `get`: `test_old_format_row_parsed_to_crore` (ITC FY2012: sales 24,798.43, profit 6,162.37, equity 18,738.84); `test_one_basis_consolidated_when_complete`; `test_falls_back_to_standalone_when_consolidated_has_gaps`; `test_unreachable_saves_nothing`.
- [ ] Run — FAIL. Implement. Live check ITC and one 2018+ filing; note the new-format fields in the module docstring. Run — PASS. Commit.

### Task 2: Weighted Buffett and Coffee Can
**Files:** Modify `stock_research/checklists.py`; Test `tests/test_mood_and_checklists.py`
**Produces:** `buffett(m, value, lender) -> dict` (`{"rules", "points", "out_of", "pass": bool|None, "breaker": str|None}`); `coffee_can(hist, lender) -> dict` (`{"years", "pass": bool|None, "label", "rows"}`); `run(...)` returns `{"buffett": ..., "coffee_can": ...}`; `NAMES` without Graham and Lynch.
- [ ] Failing tests: `test_buffett_fails_on_low_roe_whatever_the_points`; `test_buffett_passes_at_70_points` (all but cash → 80 → pass); `test_buffett_missing_rules_scaled`; `test_buffett_lender_skips_debt_margin_cash`; `test_buffett_not_known_under_three_rules`; `test_coffee_can_needs_every_year`; `test_coffee_can_seven_years_labelled`; `test_coffee_can_too_new_under_five`; `test_coffee_can_negative_equity_year_fails`; `test_no_graham_or_lynch`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 3: The verdict adjustment
**Files:** Modify `stock_research/verdict.py`; Test `tests/test_verdict.py`
**Consumes:** Task 2's `card["checklists"]`.
**Produces:** `INVESTOR_ADJUST = True`; `_investor_step(call, hold, price, business, ck) -> (call, hold, reason|None)` applied at the end of `decide`.
- [ ] Failing tests: `test_both_pass_raises_invest_small`; `test_both_pass_gives_invest_five_years`; `test_both_fail_lowers_invest_and_invest_small`; `test_one_pass_no_change`; `test_too_new_or_missing_no_change`; `test_never_raises_wait_expensive_or_weak`; `test_switch_off_no_change`; `test_reason_names_both_checks`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.

### Task 4: Card, report and chat facts
**Files:** Modify `stock_research/card_view.py`, `stock_research/report.py`, `stock_research/research.py` (call `annual_results.fetch` when stale > 90 days, before `checklists.run`); Test `tests/test_mood_and_checklists.py`, existing view tests
- Buffett shown as "85/100 (pass)" with each rule's points; Coffee Can as "Pass, 10 of 10 years" with a year table (sales growth, ROE); "too new" explained; the label says return on equity stands in for return on capital.
- [ ] Failing tests: `test_card_shows_buffett_points_and_coffee_can_years`; `test_checklist_lines_for_chat_have_both`; `test_research_fetches_annual_results_once`.
- [ ] Run — FAIL. Implement. Run full suite — PASS. Commit; README line.

### Task 5: The past test and the switch
**Files:** Create `stock_research/investor_backtest.py`; Test `tests/test_investor_backtest.py`
**Produces:** `run(start_years=range(2015, 2022), universe_fn, history_fn, prices_fn, nifty) -> dict` (per start year: passes, rest, median 3-year return of each after 0.5% costs, Nifty; `kept`: passes beat the rest in most years); result saved and shown under the checks.
- [ ] Failing tests: `test_uses_only_filings_before_start` (a filing broadcast after 1 Apr is unseen); `test_kept_when_passes_beat_rest_most_years`; `test_dropped_otherwise`.
- [ ] Run — FAIL. Implement. Run — PASS. Commit.
- [ ] Live: fetch annual results for the point-in-time universe (background, through the NSE gateway); run the test; record each year. If not kept: set `INVESTOR_ADJUST = False` with the result in a comment and on the card.

### Task 6: Live check and review
- [ ] Open ITC, a bank and a company listed after 2017; check the points, Coffee Can years and the verdict change by hand.
- [ ] Fresh whole-branch review; fix Critical/Important; list deferred minors.
