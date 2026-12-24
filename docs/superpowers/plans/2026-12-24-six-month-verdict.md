# Six-Month Verdict Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A 6-month verdict (momentum rank with a business veto) on the share card above the long-run one, and both verdicts as columns in Find shares.

**Architecture:** `verdict.short_decide(card, universe)` ranks the share's 126-day return against a list of returns; `verdict.universe_returns(key)` builds that list from `prices.db` once a day. `research` stores `card["short"]`; `scanner` stores per-row `return_6m`, `long_call`, `long_hold`, then `short_call` ranked within the scan; `app` shows both.

**Tech Stack:** Python 3.13, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-24-six-month-verdict-design.md`

## Global Constraints
- Thresholds: top fifth rank >= 0.80 Invest; 0.60-0.80 Wait; below Don't invest; weak business always Don't invest.
- Exit rule shown in rupees: 50-day average close.
- At least 127 price days and 50 ranked shares, else "Not enough data".
- Every reason carries its number; the Invest reason states the top fifth fell about 1 time in 3 (rose 64%).

## Review Focus
- A share not in Nifty 200 (card): ranked against Nifty 200 anyway (still meaningful); test pins it.
- Stale or missing prices for the universe: fewer than 50 returns -> "Not enough data", no crash.
- Old saved scans without the new fields: columns show "—", no crash.
- ETF/REIT: no 6-month verdict box (same as long-run).
- A weak business in the top fifth: Don't invest.

---

### Task 1: The 6-month rules
**Files:** Modify `stock-research/stock_research/verdict.py`; Test `stock-research/tests/test_verdict.py`
**Interfaces — Produces:** `short_decide(card: dict, universe: list[float]) -> dict | None` returning `{"call","colour","hold","exit","reasons","rank"}`; reads `card["kind"]`, `card["return_6m"]`, `card["sma50"]`, `card["facts"]["close"]`, and the long-run business via `decide(card)["business"]`. `universe_returns(key: str = "nifty200", today: str | None = None) -> list[float]` (cached per day).
- [ ] Step 1: tests — top 10% + strong business -> "Invest", hold "6 months", exit contains "50-day average"; rank 0.7 -> "Wait"; rank 0.3 -> "Don't invest"; weak business at rank 0.95 -> "Don't invest"; 40 universe returns -> "Not enough data"; return_6m None -> "Not enough data"; kind "etf" -> None; Invest reasons mention "64%".
- [ ] Step 2: run `.venv/bin/python -m pytest tests/test_verdict.py -q` — Expected FAIL
- [ ] Step 3: implement; `universe_returns` reads `prices.db` for `scanner.members(key)` symbols, last 127 closes each.
- [ ] Step 4: run — Expected PASS; commit "Add the 6-month verdict rules".

### Task 2: On the card
**Files:** Modify `research.py` (card: `return_6m`, `sma50`, `short`; `card_lines` adds the 6-month lines first), `app.py` (`_verdict_box` shows "Up to 6 months" then "Long run"); Test `tests/test_home.py`, `tests/test_verdict.py`
- [ ] Step 1: tests — card with `short` and `verdict` -> markdown has "Up to 6 months" before "Long run", both calls shown; `card_lines` first line starts "6-month verdict (Python rules):".
- [ ] Step 2: run — FAIL; Step 3: implement; Step 4: full suite PASS; commit "Show the 6-month verdict on the share card".

### Task 3: In Find shares
**Files:** Modify `scanner.py` (`check` adds `return_6m`, `long_call`, `long_hold`; `run_scan` adds `short_call` ranked within rows), `app.py` (`_scanner_dialog` columns "6-month call", "Long-run call", "Hold"); Test `tests/test_scanner.py`
- [ ] Step 1: tests — `run_scan` with fake rows of 60 returns gives the top fifth "Invest" and a weak one "Don't invest"; dialog with an old saved scan (no new fields) draws without exception and shows "—".
- [ ] Step 2: FAIL; Step 3: implement; Step 4: full suite PASS; live Nifty 100 scan check; clean test history; commit "Add both verdicts to Find shares".
