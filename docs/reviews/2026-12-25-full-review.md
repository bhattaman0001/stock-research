# Full review: design, architecture and investment logic (25 Dec 2026)

Three fresh reviewers, each given the code and (for design) screenshots, judged the app against its core purpose:
**understand one investment and decide whether to invest, how much, and for how long.** No code was changed.

## Overall
The core idea is sound and worth keeping: Python decides, the model only writes; verdict-first screens; short bond results;
every rule tested on past data where possible. The weak points are (1) "how much" is never answered, (2) the long-run call
looks as certain as the tested 6-month one but is untested, and (3) some screens show numbers from a decision the app no longer
makes.

## The main areas to improve, ranked

### 1. "How much to invest" is missing everywhere (all three reviewers)
Share cards say Invest with no amount; bonds say "a small part" with no number; nothing checks what you already own.
- Add an investor profile (investable money, emergency reserve) and use My holdings as current exposure.
- A pure sizing rule after the verdict: % of money per call (e.g. Invest 5%, Invest small 2-3%, A-range bond 5% per issuer,
  10% across them), capped per share and at 25% per industry, reduced by what you already hold there.
- Show it as one line in each verdict box: "Put in up to ₹40,000 (5% of ₹8 lakh)".

### 2. The long-run verdict is untested but looks as certain as the tested one (logic)
- The 65/45 health cut-offs, the 20% "cheap" margin and the 5+ year rule are judgement, not evidence. Label it
  "rule of thumb, untested" until it can be checked on point-in-time fundamentals.
- "Worth over twice the price" is treated as fair, so bad data can still give a green Invest. It should mean "worth
  unknown": judged on the business alone, sized small.
- Cyclicals (metals, oil, cement, chemicals) look cheapest at their peak (IOC "profit grew 63% a year"). Flag them and use
  mid-cycle averages, or cap their call at Invest small.
- The DCF range (bear to bull, about -40% to +60%) is wider than the cheap/fair line. Call it cheap only when even the bear case
  is above the price; lead with "growth the price assumes".
- Lenders: use a 5-year average return on equity; refuse a verdict without bad-loan (NPA) and capital figures; don't value
  insurers this way at all.
- Profit growth and return on equity are counted two or three times (score, DCF growth, 5+ year test).

### 3. The two calls can contradict, and the app can disagree with itself (design + architecture)
- 6-month "Don't invest" next to long-run "Invest 5+ years" (HDFCAMC, TRENT) leaves you to reconcile them. Add one combined
  action above both ("Long-term buy; short-term weak: buy in 2-3 parts over 3 months"); merge the two Find-shares columns into
  one "Action" column. When both agree, show one box, not two.
- Find shares and the share card build the long-run decision from different inputs, so they can differ for the same share on
  the same day. One shared input builder, and a test that both give the same call.

### 4. The retired chart engine still runs and is still graded (architecture)
- Every share still runs the old 1-month/3-month/1-year engine; its calls go into the track record, which therefore grades a
  decision the screen no longer shows. The "Good to know" box still shows that engine's hit rate.
- Record the calls actually shown (long-run and 6-month) in the ledger; stop running the old engine for company shares.
- Stale text: the Track record still says "Plans are checked against their own range" (plans were removed).

### 5. Failures turn silently into plausible answers (architecture)
- An error becomes "Not enough data", "no dividend in the last year" or a missing box with no warning.
- Separate "no data" from "failed", show a warning on the card when a step that feeds the decision fails, and show
  "data as of" on every verdict. Key caches to the newest price date, not the calendar day.

### 6. The 6-month edge is smaller than it reads (logic)
- Tested on today's index members (survivorship), before costs and 20% short-term tax; nine years is about 18 overlapping
  windows. Re-test on point-in-time index membership, net of 0.5% costs and tax; report the worst year; call it "a small,
  noisy edge".

### 7. Bond rules miss tax, liquidity and rating age (logic)
- Compare **after-tax** yield (NCD interest is taxed at your slab: 9% at 30% slab is about 6.3%) with a tax-free bond or debt fund.
- Spread needed should rise as the rating falls (AA about 1-1.5 points, A 3+ points), not 0.5/2 points.
- Refuse a call when the newest rating is more than 12 months old; add "may be hard to sell before maturity".
- Find shares "safe" exempts all lenders from the debt test: give them a leverage test instead (capital adequacy 15%+).

### 8. Wording that confuses (design)
- "Up +21%" (double sign); "close to the 5%" when 9% isn't close; three statistics in one bullet; the 6-month exit line repeats
  itself ("Exit: review on 25 Jun 2027; don't sell on dips").
- Sidebar history still shows old jargon ("discounted cash flow, Python: bear ₹1,469..."): show the verdict instead.
- Find shares legend is a wall of text: one visible line, the rest behind "How to read this"; drop the duplicate "Passed" column;
  health bars are red even at 100 (green 70+, amber 40-69, red below 40).
- Bond box: add maturity date and how often interest is paid (that answers "how long").
- Home line should say what you get: "Type a share, fund, bond or scheme: Invest / Wait / Avoid, how long, how much."

### 9. Structure (architecture)
- app.py (~2,000 lines) mixes screens, threads, dialogs, logging and some decision wording (next_step). Split into one screen
  module per type; keep every decision out of the UI.
- Three different things are called "verdict"; use one Decision type (call, hold, timing, reasons, as-of, inputs).
- One sources/ layer for Yahoo, NSE, rating agencies and web search, each with recorded-response tests and an on-screen status.
- Free-question machinery left in assistant.py: keep the fact sheet, reply and number check; remove the rest.

## Keep
- Python decides, the model writes; the unsupported-numbers check.
- Verdict-first box with a big coloured word; short bond result; collapsed ① to ⑤ bars with the answer in each title.
- The weak-business veto; the bond "Do not buy" triggers (default, downgrade, BBB or below, lowest rating across agencies).
- The 6-month top-fifth rule (the only rule tested out of sample), with its caveats stated.
- Injectable data fetchers and the fixture-based tests.

## Suggested order
1. Quick wins (an afternoon): stale Track record text, double sign, exit wording, sidebar history showing verdicts, health
   colours, drop "Passed", "worth over 2x" = unknown not fair, rating older than 12 months = refuse, bond box adds maturity.
2. **How much to invest** (profile + sizing + concentration): the missing core.
3. One combined action, and record the shown calls in the track record (retire the old engine for shares).
4. Honest confidence: label the long-run rule untested; cyclical flag; after-tax bond yields; bear-case "cheap".
5. Structure: Decision type, shared input builder, sources layer, app.py split.

## Past-data tests (done 25 Dec 2026)
- **Funds (#6):** the app's own ranking replayed at each year end 2019-2025 (74 category-years). Top quarter vs bottom half the
  next year: +0.08% on average, ahead 55% of the time. Debt categories held up (6 of 7 years); equity did not. Fund calls now
  follow this: index fund Invest, active equity/hybrid Invest small whatever the rank, debt funds by rank.
- **6-month rule on point-in-time index members (#2):** done with marketcalls/india-index-pit-universe (Nifty 100 + Midcap 150 as
  they stood on each date; Nifty 200 itself is not in the repo). 20 half-years 2016-2025: top fifth +2.2% vs the average member
  (+1.8% after 0.5% costs and 20% tax), ahead 13 of 20, worst -8.2%. About half the earlier +4.3% was survivorship. The edge is
  real but small; the card now says so.
- **Long-run rule (#1):** not testable: free sources give only the last 4-5 years of statements, never what was known on a past
  date. It stays labelled a rule of thumb.
