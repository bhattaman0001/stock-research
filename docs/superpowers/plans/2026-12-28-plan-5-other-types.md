# Plan 5: The report for funds, ETFs, REITs/InvITs, bonds and schemes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. REQUIRED for every Streamlit step: the `developing-with-streamlit` skill.

**Goal:** The other five types read like a share's report: one page, bold headings with marks, short plain lines, a table or small chart per section, no drop-downs, about 150–220 words of prose. Same theme (Plan 4), same calls as today (nothing about how calls are made changes).

**Architecture:** `report.py` gains one `*_sections(...) -> list[dict]` per type, producing the same section dicts Plan 4 defined (`key, heading, mark, lines, tables, chart, note`; `colour` on the call). `report_view.py` gains `render_sections(secs, key)` (the drawing loop Plan 4 already has, without the share-only parts). The views call it: `product_views._fund_view`, `_scheme_view` (its calculator form stays, as a section, not hidden), `card_view.render_card` for `etf`, `bond_fund`, `reit`, and `app._bond_research_view` (its documents list becomes a table; the written explanation stays below, not in an expander).

**Tech Stack:** Streamlit 1.68, AppTest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-report-and-data-design.md` (the report layout; "The other five types follow in a later round").

## Global Constraints

- Display only: every call is produced by the same functions as today (`verdict.fund_decide`, `scheme_decide`, the ETF/REIT verdicts on the card, `bond_research.verdict`); tests assert the call text is unchanged for the same input.
- No `st.expander` in the main area for these types; interactive parts (scheme calculator form, note my decision popover, bond question box) stay, outside expanders.
- Each type's prose ≤ 220 words on a realistic full input (a test per type).
- Marks only from existing rules: the call's colour; fund rank (top fifth ✅, bottom half ⚠️), plan type (Direct/Growth ✅, Regular or Payout ⚠️), ETF premium over NAV (>2% ⚠️, >5% ❌, the existing rule), REIT yield vs government bond (the existing rule), bond rating band and yield vs G-Sec (the existing rules), scheme after-tax return vs G-Sec (the existing rule). No new thresholds.
- Abbreviations spelled out once per report: NAV (net asset value), SIP (systematic investment plan), REIT/InvIT (real estate / infrastructure investment trust), G-Sec (government bond), YTM (yield to maturity), NCD (non-convertible debenture) where used.
- All existing tests keep passing (560 today); old layout assertions for these types are updated, each listed in the ledger. Branch `plan-5-other-types`; "Merge into main?" at the end; on yes: fast-forward, test, delete branch, push.

## Review Focus

1. A fund too new to rank or with no 3-year return: the rank and return rows say so instead of breaking.
2. An ETF that NSE does not list (no NAV, no premium): its section says "not available now".
3. A REIT with no payout history from Yahoo or NSE: the yield line says so; the call still shows.
4. A bond whose research found no documents (blocked): the report says the saved documents were used or that nothing could be read.
5. A scheme before the calculator is used: the report shows the scheme's rate, term and tax and the facts, and the calculator section is visible and works.

---

### Task 1: Shared drawing

**Files:** Modify `report_view.py`; Test `tests/test_report.py`

**Interfaces:** `render_sections(secs: list[dict], key: str) -> None` (headings with marks and the call's colour, lines, `ruler` if present, tables, chart, note, dividers); `render_report` uses it.

- [ ] **Step 1–4:** failing AppTest that `render_sections` draws two given sections with no expander; refactor `render_report` onto it; suite passes.
- [ ] **Step 5: Commit** `"One drawing loop for every report"`.

### Task 2: Mutual fund report

**Files:** Modify `report.py`, `product_views._fund_view`; Test `test_report.py`

**Interfaces:** `fund_sections(f: dict, v: dict, size: dict, rank_rows: list[dict] | None) -> list[dict]`: `call` (verdict + hold + size line + the reasons as short lines); `returns` (table: period, yearly return, ₹ example then → now; latest NAV with "NAV (net asset value)" once); `falls` (worst fall and what ₹ example would have dropped to); `rank` (rank, score, the category's top 5 as a table with this fund marked; mark per Global Constraints); `plan` (Direct/Regular, Growth/Payout, with mark); `sources` (AMFI official NAV date).

- [ ] **Step 1:** Failing tests: section keys in order for a full fund; a fund too new to rank has no `rank` section and says so in `returns`; the call text equals `verdict.fund_decide(f)["call"]`; prose ≤ 220; the view shows no main-area expander (AppTest with session fund fixture).
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass; update old fund-layout assertions).
- [ ] **Step 5: Commit** `"Mutual funds open as one report"`.

### Task 3: ETF, bond fund and REIT/InvIT report

**Files:** Modify `report.py`, `card_view.render_card`; Test `test_report.py`

**Interfaces:** `listed_fund_sections(card: dict) -> list[dict]`: `call` (from `card["verdict"]`, size line); for ETFs `tracking` (what it holds, price vs NAV with premium and its mark, traded value); for REITs/InvITs `payout` (yield vs G-Sec with its mark, payout out of cash, debt to assets, thinly traded warning); `range` (holding-period range table from Plan 2, if present); `today`; `news` (filings/headlines table); `sources`. `render_card` uses it for `etf`, `bond_fund`, `reit` with a verdict.

- [ ] **Step 1:** Failing tests: ETF with and without NSE NAV; REIT with and without payout; the call unchanged; prose ≤ 220; no main-area expander.
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass; update old ETF/REIT assertions).
- [ ] **Step 5: Commit** `"ETFs, bond funds and REITs/InvITs open as one report"`.

### Task 4: Bond report

**Files:** Modify `report.py`, `app._bond_research_view`; Test `test_report.py`

**Interfaces:** `bond_sections(r: dict, slab: float) -> list[dict]`: `call` (verdict colour and call, size line); `terms` (the existing `bond_research.fact_rows` as a table: rating, YTM (yield to maturity) before and after tax, maturity, vs G-Sec, selling early); `watch` (warnings found in the documents, each with its source); `documents` (table: official/unofficial, title, source; link column); `sources` (how many documents, fresh or saved). The written explanation (`_question_answer`) stays below the report, under a plain heading.

- [ ] **Step 1:** Failing tests: a full result gives the sections in order; a blocked result says saved documents were used; the call equals `r["verdict"]["call"]`; prose ≤ 220; no main-area expander.
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass).
- [ ] **Step 5: Commit** `"Bonds open as one report"`.

### Task 5: Government scheme report

**Files:** Modify `report.py`, `product_views._scheme_view`; Test `test_report.py`

**Interfaces:** `scheme_sections(s, v: dict, size: dict, result: dict | None) -> list[dict]`: `call`; `terms` (rate, term, tax, rates-as-of, with the after-tax mark vs G-Sec); `result` (when the calculator has run: you put in, paid out / interest, tax, back at the end, as a table); `facts` (the scheme's facts as short lines). The calculator form is drawn between `terms` and `result`, visible.

- [ ] **Step 1:** Failing tests: before and after the calculator; the call unchanged; prose ≤ 220; the form exists and no main-area expander.
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass; update old scheme assertions).
- [ ] **Step 5: Commit** `"Government schemes open as one report"`.

### Task 6: Live check, review

- [ ] **Step 1:** In the browser pane open one of each: a mutual fund (Parag Parikh Flexi Cap), an ETF (NIFTYBEES), a REIT (EMBASSY), a bond (from Find investments), a scheme (PPF); read each report in light and dark; console clean.
- [ ] **Step 2:** Clean `query_log`/`decisions` rows written by the check (back up, exact ids).
- [ ] **Step 3:** Fresh whole-branch review; fix Critical/Important test-first; ask "Merge into main?".
