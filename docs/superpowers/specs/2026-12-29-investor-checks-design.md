# Buffett and Coffee Can in the final verdict — design

**Why:** The share verdict judges business health and price. You want two famous investors' tests to count in it: Buffett
(a great business at a sensible price) and Saurabh Mukherjea's Coffee Can (built on Indian companies: steady growth and high
returns every year for 10 years). Graham and Lynch are dropped (built for other markets and eras). Companies listed less than
10 years ago must be judged too. Research only; not advice.

## Goals / non-goals
- Goals: weighted Buffett test with deal-breakers; Coffee Can on up to 10 years of NSE filings; both feed the final verdict by
  one step at most; younger companies handled; a past test (2015 → today) and a switch that turns the adjustment off if it fails.
- Non-goals: no other investors; no judgment-only rules (management, moat) pretending to be numbers; no change to the 6-month call.
- Anti-goals: an expensive share or a weak business raised to Invest; missing data moving a call up or down.

## Buffett (replaces "passes X of Y")
Deal-breakers — fail either and Buffett fails: return on equity ≥ 15%; debt ≤ 0.5 × equity (skipped for banks and lenders).

| Rule | Points |
|---|---|
| Return on equity ≥ 15% | 25 |
| Operating margin ≥ 15% and not down more than 2 points in 2 years | 20 |
| 80%+ of profit turned into free cash | 20 |
| Debt ≤ 0.5 × equity | 15 |
| Profit growing (over the stored years) | 10 |
| Sensibly priced (worth ≥ 75% of the price, the existing `is_fair(margin_floor=-0.25)`) | 10 |

A rule whose number is missing, or that does not apply to lenders, is left out; points are scaled to 100 over the rules
checked. **Pass = no deal-breaker failed and ≥ 70 points.** Fewer than 3 rules checkable → "not known".

## Coffee Can
- **Data:** NSE's annual results (`/api/corporates-financial-results?period=Annual` and each filing's detail), back to about
  2005, saved in a new table. One basis per company: consolidated where it exists for every year used, else standalone. The
  newest years missing from NSE's list come from the stored yfinance statements.
- **Per year:** sales growth = net sales ÷ last year's − 1; return on equity = net profit ÷ (share capital + reserves) at year end.
  (The original uses return on capital employed; borrowings are not in NSE filings before 2018, so return on equity is used and
  the label says so. Buffett's debt deal-breaker guards against debt inflating it.)
- **Pass:** sales growth ≥ 10% **and** return on equity ≥ 15% in **every** year checked, over the last 10 years.
- **Younger companies:** 5–9 years of data → the same test on every year it has, shown as "Coffee Can (7 of 10 years)" and
  counted; under 5 years → "too new", not counted (neutral). Banks: return on equity only (sales growth does not fit lenders).

## Final verdict
After the existing rules (`verdict.decide`):

| Buffett and Coffee Can | Effect |
|---|---|
| Both pass | One step up: Invest small → Invest; Invest gets 5+ years |
| Both fail | One step down: Invest → Invest small; Invest small → Wait |
| One passes, or either not known / too new | No change |

Never raised: Don't invest, Wait, Not enough data, an expensive share, a weak business. The change is written in the reasons
("Raised to Invest: passes Buffett (85/100) and Coffee Can (10 of 10 years)"). A setting `INVESTOR_ADJUST` (on by default)
turns the adjustment off; the checks stay on the card either way. The 6-month call and the one action table follow the new long call.

## The past test
For each year 2015–2021 (so 3+ years follow), using only filings public by then (their filing dates): which shares passed
Coffee Can, and how did they do over the next 3 years against the other checked shares and Nifty, after 0.5% costs.
Universe: the index members of the day already used for the 6-month test (Nifty 100 + Midcap 150). Buffett is tested on the
same years where its numbers can be rebuilt from filings (return on equity, margins, growth); the cash and price rules cannot,
so the test says so. **Kept on** if passes beat the rest in most start years; otherwise `INVESTOR_ADJUST` is turned off and the
page says why.

## Approaches considered
- (a) **Both must agree to move the call one step (chosen):** two tests with different blind spots rarely fail together by accident.
- (b) Majority vote of app, Buffett, Coffee Can: simpler, but the two checks share numbers and could outvote the price check.
- (c) Show only, never change the call: safest, but not what you asked for.

## Known limits (on the card)
Return on equity in place of return on capital; weights are judgment until the past test; older filings use the pre-2018
format and some fields may be missing; companies that left the index or were delisted are in the past test only as far as the
index lists of the day include them.

## Left to the builder
Table and module names; parsing the new (Ind AS, 2018+) filing format; how the card lays out the points.
