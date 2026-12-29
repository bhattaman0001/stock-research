# Every listed name in Find investments — design

**Why:** Find investments hides most of what is listed. Measured on 29 Dec 2026: ETFs show 30 of 373 on NSE (₹1 crore+ traded
today, then the top 5 per group), A to AAA bonds 20 of about 1,436 traded today (₹1 lakh+ traded, one per issuer, top 10 per
series), mutual funds 11 hand-picked categories of AMFI's ~35 open-ended ones, government schemes 11 of 14 open ones. REITs and
InvITs already show all 27. You want every listed name, with bonds kept to A, AA and AAA. Research only; not advice.

## Goals / non-goals / anti-goals
- Goals: every listed ETF, every A–AAA bond traded today, every Direct-Growth fund in every open-ended AMFI category, every open
  government scheme, every REIT/InvIT; each tab says how many the official list has and how many it shows.
- Non-goals: bonds below A; IDCW (dividend) and Regular fund plans (same portfolio, higher cost); closed-ended and interval funds
  (cannot be bought now); schemes that closed (Mahila Samman, March 2025; new Sovereign Gold Bond issues).
- Anti-goal: a thin, stale-priced name looking like a good buy. It is shown, but marked thin and its call is Wait.

## Approach (chosen: show everything, mark the thin ones)
- **ETFs:** one sortable list of all NSE ETFs with columns Group (broad, sector, gold, silver, international, debt), Tracks,
  Price, vs real value, 1-year return, Traded today, Call. Under ₹1 crore traded: call "Wait (thinly traded)".
- **Bonds:** every A/AA/AAA bond traded today, all issuers and all their bonds, one sortable list with a Rating group column.
  Under ₹1 lakh traded: call "Wait (thinly traded)". Yield over 20% still left out (stale price or expected default), counted
  and said. Fix: "AA++" in NSE's data read as AA+.
- **Mutual funds:** categories read from AMFI's own headings (open-ended, not ETFs), so new categories appear on their own.
  Each ranked as today (3 years of NAVs); funds younger than that are listed with "too new to rank". Ranking all ~35 takes
  about 35 minutes the first time: done in the background with progress; saved rankings show at once.
- **Government schemes:** add Post Office Savings Account (4.0%), RBI Floating Rate Savings Bonds (NSC rate + 0.35%, reset
  each half-year), and Sovereign Gold Bonds listed on NSE (series GB: price, traded, gold-linked plus 2.5% interest).
- **REITs & InvITs:** unchanged; already complete.
- **Completeness line on each tab:** "NSE lists 373 ETFs: all 373 shown (267 thinly traded)". A test compares the shown count
  with the source list so a later change cannot quietly drop names.

## Approaches considered
- (a) Show everything, mark thin (chosen): complete and still honest about what you may not be able to sell.
- (b) Lower the filters (e.g. ₹10 lakh): still hides names; you would keep finding gaps.
- (c) Show everything with no marking: complete, but stale prices look like real opportunities.

## Left to the builder
Table layout details; where the AMFI category labels are tidied (e.g. "Equity Scheme - Large Cap Fund" → "Large Cap");
background job shape for ranking all fund categories (reuse the swing-jobs pattern).
