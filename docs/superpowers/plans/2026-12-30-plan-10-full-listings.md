# Every Listed Name in Find Investments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every tab of Find investments lists every name in its official source (bonds: A to AAA only), with thin names marked and a completeness line per tab.

**Architecture:** `discover.py` stops cutting lists (`n=None` everywhere) and marks thin names; `fund_rank.py` reads its categories from AMFI's headings and ranks them in a background job; `fixed_income.py` gains three schemes and an SGB reader; `sidebar_tools.py` shows each tab as one sortable list with a completeness caption.

**Tech Stack:** Python, pandas, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-30-full-listings-design.md`

## Global Constraints
- ETF thin: traded today < ₹1 crore (`verdict.MIN_TURNOVER`); bond thin: < ₹1 lakh (`BOND_MIN_TRADED`). Thin → call "Wait (thinly traded)".
- Bonds: series A, AA, AAA only; yield > 20% left out and counted. "AA++" read as AA+.
- Funds: open-ended AMFI categories except ETFs; Direct-Growth only; younger than 3 years → listed as "too new to rank".
- New schemes: Post Office Savings Account 4.0%; RBI Floating Rate Savings Bonds = NSC rate + 0.35%; SGBs from NSE (series GB).
- No network or model in tests; never place orders. Use ponytail (reuse, fewest lines) and native Streamlit tables.

## Review Focus
1. A tab must never show fewer names than its source without saying why (count line + test).
2. Thin names must never carry a Buy/Invest call.
3. Duplicate AMFI headings ("Equity Scheme" and "Equity Schemes") must merge into one category, not two.
4. 1,400-row bond table must stay responsive (one dataframe, no per-row widgets).
5. A failed fund-category ranking must not stop the others; it is named under the list.

---

### Task 1: ETFs — all, thin marked
**Files:** `stock_research/discover.py`, `stock_research/sidebar_tools.py`; Test `tests/test_discover.py`, `tests/test_fund_categories.py`
**Produces:** `discover.etfs(rows_fn=None) -> list[dict]` (every ETF; keys symbol, group, tracks, price, nav, premium, return_1y, traded, thin, call, hold).
- [ ] Failing tests: `test_every_etf_is_listed_with_its_group` (373 fake rows → 373 out); `test_a_thin_etf_is_a_wait`; `test_etf_tab_says_how_many_nse_lists`.
- [ ] Implement; ETF tab one sortable list (numbers numeric). Run — PASS. Commit.

### Task 2: Bonds — every A to AAA bond traded today
**Files:** `stock_research/discover.py`, `stock_research/sidebar_tools.py`; Test `tests/test_discover.py`
**Produces:** `discover.bonds(slab, gsec, rows_fn=None, names_fn=None, today=None) -> dict` (`{"rows": [...], "left_out": {"high_yield": n, "below_a": n, "unrated": n}}`), every bond kept (no one-per-issuer cut), `thin` flag.
- [ ] Failing tests: `test_every_a_to_aaa_bond_is_kept_including_same_issuer`; `test_a_thin_bond_is_a_wait`; `test_double_plus_rating_reads_as_aa_plus`; `test_left_out_counts_are_reported`.
- [ ] Implement; bond tab one sortable list with Rating column and the counts line. Run — PASS. Commit.

### Task 3: Mutual funds — every AMFI category
**Files:** `stock_research/fund_rank.py`, `stock_research/sidebar_tools.py`; Test `tests/test_fund_rank.py`, `tests/test_fund_categories.py`
**Produces:** `fund_rank.categories(text=None) -> dict[str, (head_re, None, kind)]` from AMFI headings (open-ended, not ETFs; "Scheme"/"Schemes" merged; label tidied); existing hand-made entries kept where they add a name filter (Nifty 50 Index); `rank_all_start() -> bool`, `rank_all_status() -> dict` (background, one category at a time, failures named).
- [ ] Failing tests: `test_categories_come_from_amfi_headings` (ETFs and close-ended excluded, duplicates merged); `test_young_funds_are_listed_as_too_new`; `test_one_failed_category_does_not_stop_the_rest`.
- [ ] Implement; Scan again starts the background job with a progress line. Run — PASS. Commit.

### Task 4: Government schemes — the missing three
**Files:** `stock_research/fixed_income.py`, `stock_research/discover.py`, `stock_research/sidebar_tools.py`; Test `tests/test_fund_scheme_verdict.py`, `tests/test_discover.py`
**Produces:** `SCHEMES` + `posa` (4.0%), `frsb` (NSC rate + 0.35%); `discover.sgbs(rows_fn=None) -> list[dict]` from NSE securities of series GB (symbol, price, traded, matures, thin).
- [ ] Failing tests: `test_savings_account_and_floating_rate_bonds_are_schemes`; `test_frsb_rate_follows_nsc`; `test_sgbs_listed_from_nse_series_gb`.
- [ ] Implement; schemes tab adds an SGB list. Run — PASS. Commit.

### Task 5: Completeness checks and live run
- [ ] REIT/InvIT tab: count line "NSE lists N trusts: all N shown".
- [ ] Live: open each tab; record source count vs shown; time the all-categories fund ranking.
- [ ] Fresh whole-branch review; fix Critical/Important; list deferred minors.
