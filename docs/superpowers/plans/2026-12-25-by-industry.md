# By-Industry View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A "By industry" view in Find shares ranking industries for the long run, each with its top 3 safe shares.
**Architecture:** `scanner.check` adds `debt_equity` and `lender`; `scanner.by_industry(rows)` groups and ranks; `app._scanner_dialog` adds a view switch.
**Spec:** `docs/superpowers/specs/2026-12-25-by-industry-design.md`

## Global Constraints
Safe: score >= 65, flags <= 1, debt_equity < 1 (lenders exempt). Thin industry: fewer than 3 shares. Top 3 safe shares per industry.

## Review Focus
- Old rows without debt_equity: not safe, no crash. - An industry with no safe shares: listed, with "none safe". - Error rows ignored.

### Task 1: Grouping and ranking
- [ ] Test `by_industry` on fake rows: ranking order, safe rule (incl. lender exempt, missing debt not safe), thin flag, top 3 order, error rows ignored. FAIL, implement in scanner.py, PASS, commit.
### Task 2: Data and screen
- [ ] Test `check` row has `debt_equity` and `lender`; AppTest of the dialog's "By industry" view draws the industry table and a share list. FAIL, implement, full suite PASS, live Nifty 500 check, commit.
