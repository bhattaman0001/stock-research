# Plan 4: The share report and the minimal theme Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. REQUIRED for every Streamlit step: the `developing-with-streamlit` skill (read the reference it routes to before editing).

**Goal:** A company share (kinds `stock`, `bank`) is shown as one continuous report: no drop-downs, bold section headings each with a mark, two or three short plain lines and one table or small chart per section, abbreviations spelled out once, about 150–220 words of prose, readable in 45–60 seconds. Every figure from Plans 1–3 appears. The whole app gets a subtle, minimal light/dark theme.

**Architecture:** A new `report.py` turns a card dict into a list of plain section dicts (no Streamlit): `{"key", "heading", "mark", "lines": [str], "table": list[dict] | None, "chart": dict | None, "note": str | None}`. A new `report_view.py` draws them with native Streamlit (`st.subheader`/markdown headings, `st.table`, `st.echarts_chart`), with no `st.expander`. `card_view.render_card` calls the report for company kinds; ETFs, funds and trusts keep today's screen until Plan 5. The theme is `.streamlit/config.toml` only (no CSS).

**Tech Stack:** Streamlit 1.68 (`st.echarts_chart`, `st.table`, `st.fragment`, `st.popover`), AppTest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-report-and-data-design.md` ("The report (share)", "Theme", Additions).

## Global Constraints

- Display only: the report reads the card; it never changes a call.
- No `st.expander`, no tabs, no custom CSS/HTML for the report. Native elements only; `alt=` on every table and chart.
- Prose budget: all `lines` + `note` of a full card ≤ 220 words (tables and chart labels not counted).
- Abbreviations spelled out on first use in the report: P/E (price to earnings), FII (Foreign Institutional Investors), DII (Domestic Institutional Investors), ROE (return on equity) where used.
- Marks: a section's mark comes only from the existing scorecard rows (✅ all good, ⚠️ any watch, ❌ any bad) and from cash against profit's own mark; sections built on untested numbers (P/E history, delivery, FII/DII, insiders, holding range, news reading) show no mark.
- Missing data shows one short line ("Not available now") rather than an empty section; a section with nothing at all is left out.
- Theme: dual light/dark; near-white / near-black surfaces; one muted slate-blue accent whose primary passes 4.5:1 against white button text; green/amber/red only on marks and up/down figures; Inter; containers without borders; thin dividers between sections.
- All existing tests keep passing (532 today). Branch `plan-4-report`; "Merge into main?" at the end; on yes: fast-forward, test, delete branch, push.

## Review Focus

1. A bank (lender): no cash-against-profit row, no worth grid, P/B-based worth line; the report still reads complete.
2. A share with almost nothing (new listing: no fundamentals, no NSE extras, no reading): only the sections that have data, and no exception.
3. The news reading still running: the section says "Reading the filings now (started HH:MM)" and refreshes itself; a finished reading appears without reopening the share.
4. Very long text in a reading point or headline: wraps; the page does not overflow on a phone width.
5. Dark mode: every colour in tables and charts readable (no hard-coded light colours).

---

### Task 1: The minimal theme

**Files:** Modify `stock-research/.streamlit/config.toml`; Test `stock-research/tests/test_theme.py` (new)

**Interfaces:** Theme keys only (see Global Constraints). Light: background `#FFFFFF`, secondary `#F7F7F8`, text `#111827`, border `#E5E7EB`, primary `#334E68` (slate blue). Dark: background `#0B0D10`, secondary `#15181D`, text `#E5E7EB`, border `#262A31`, primary `#4A6A8C`. Font Inter; `showWidgetBorder = true` (inputs stay visible), `baseRadius = "6px"`, `headingFontWeights` 600; chart palettes muted slate + one accent; sidebars set with a full contrast set.

- [ ] **Step 1:** Failing tests: the file parses with `tomllib`; both `[theme.light]` and `[theme.dark]` exist; each primary has ≥ 4.5:1 contrast with `#FFFFFF` (WCAG relative-luminance formula in the test); each text colour has ≥ 7:1 with its background; no key outside `streamlit config show`'s theme list (list kept in the test).
- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_theme.py -v`. Expected: FAIL (old teal theme fails the slate check / missing keys).
- [ ] **Step 3:** Write the theme.
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"A subtle, minimal light and dark theme"`.

### Task 2: Report sections from the card (no Streamlit)

**Files:** Create `stock-research/stock_research/report.py`; Test `stock-research/tests/test_report.py` (new, with a `full_card()` fixture holding every Plan 1–3 key and a `bank_card()` / `bare_card()`)

**Interfaces:** `sections(card: dict) -> list[dict]` in this order, each key present only when it has data:
1. `call`: heading = the action (e.g. "Wait: put in nothing for now"); lines = what the three calls mean together; how many shares; the 3/6-month/long-run calls in one line.
2. `business`: mark from scorecard rows Business health / Return on equity / Debt / Profit growth; lines = health score, ROE, debt, profit growth; table = cash against profit per year (+ its mark and "rule of thumb" note).
3. `price`: mark from the "Price vs worth" row; lines = price vs likely worth, growth the price needs; `ruler` text; table = P/E today (NSE) vs past years; table = what moves the worth (3×3, ₹ per share, rows growth, columns discount); table = holding-period range (3 m / 6 m / 1 y / 3 y: worst 1 in 10, middle, best 1 in 10, ended in a loss).
4. `who`: no mark; lines = delivery % latest vs 20-day average with `DELIVERY_HELP` once; FII and DII with full names once, latest quarter and change, and the effect line ("after rises: next quarter +x% on average (n); after falls …" + `EFFECT_NOTE`); market-wide FII/DII net today; insider buys/sells (count, ₹ crore) and the latest big holders; chart = FII and DII % by quarter (line, oldest→newest).
5. `reading`: no mark; lines = tone; table = good / bad / notice / watch points with "doc, p. N"; note = "Read from N filings and headlines on <date>; news is not verified" or "Reading the filings now (started HH:MM)" or "Not read yet".
6. `today`: lines = price today and change, NSE close and the Yahoo gap warning if any, 6-month move vs Nifty 200.
7. `checks`: one line per investor (Graham 3/6 …).
8. `risks`: the red flags and watch-out lines.
9. `news`: the 3 newest headlines and filings, one line each with date.
10. `sources`: one line from `sources.lines()`-style status with routes named.

`prose_words(secs) -> int` counts words in `lines` + `note`.

- [ ] **Step 1:** Failing tests: section keys in order for `full_card`; a bank has no cash table and no worth grid; `bare_card` gives only `call`, `today`, `sources`; marks follow the rule (a ❌ scorecard row → ❌); FII/DII full names appear exactly once across the report; `prose_words(sections(full_card())) <= 220`; the reading section's note for running / not read / read.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement (texts short; ₹ with Indian grouping via the existing `allocation.indian` / `card_view._money`).
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"Report sections from the card, in plain words"`.

### Task 3: Drawing the report

**Files:** Create `report_view.py`; Test `test_report.py`

**Interfaces:** `render_report(card: dict, key: str) -> None`: for each section a markdown heading `**{mark} {heading}**` (`####` level), its lines, then its table (`st.table`, `hide_index=True`, `border="horizontal"`, `alt=` set) or chart (`st.echarts_chart` with `dataset.source` from a DataFrame, height 220, `alt=` set), then `st.divider()`. The reading section is a `@st.fragment(run_every=5)` while the reading runs. At the end: "Note my decision" (existing `_note_decision`, in an `st.popover`) and "Why: the three calls" as plain lines, not an expander.

- [ ] **Step 1:** Failing AppTest: rendering `full_card()` raises nothing, has no expander, shows headings in the order of `sections`, at least one table per section that has one, and one chart; the bank card and bare card render without exception.
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass).
- [ ] **Step 5: Commit** `"Draw the share report: headings, short lines, tables and one chart"`.

### Task 4: The report replaces the drop-downs for company shares

**Files:** Modify `card_view.render_card`; Test `test_report.py`, existing `tests/test_home.py`

**Interfaces:** `render_card` draws `render_report(card, key)` when `card["kind"] in ("stock", "bank")` and a verdict exists; other kinds keep today's path. Existing tests that assert on the old expander labels for shares are updated to the report's headings (each change listed in the ledger).

- [ ] **Step 1:** Failing test: the home screen with a stock card shows no expanders and shows the "The business" heading; an ETF card still shows its old screen.
- [ ] **Step 2–4:** Run (FAIL), implement, run suite (pass; update old share-layout assertions).
- [ ] **Step 5: Commit** `"Company shares open as one report"`.

### Task 5: Live check, accessibility, review

- [ ] **Step 1:** Start the app headless with the agent API (`--server.enableAgentApi=true`, port 8765), open ITC and HDFCBANK, read the returned tree: every section present, no exception, console clean.
- [ ] **Step 2:** Screenshot both in light and dark in the browser pane (sidebar hidden for privacy); time a read-through of ITC's prose (≤ 60 s at 200 words/min).
- [ ] **Step 3:** Accessibility gate from the skill's `references/accessibility.md` (alt names, labels, contrast).
- [ ] **Step 4:** Clean any `query_log`/`decisions` rows the check wrote (back up, exact ids).
- [ ] **Step 5:** Fresh whole-branch review; fix Critical/Important test-first; replace the README screenshot with the new report; ask "Merge into main?".
