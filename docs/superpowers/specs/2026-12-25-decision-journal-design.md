# Decision journal: your decisions, recorded and scored

Intent: learn which of your own instincts work. When you act on (or against) a verdict, note it in one click; after 6 and 12 months
the app shows how it turned out, next to how the app's call would have done.

## What is recorded
- From any result (share, ETF/REIT, fund, bond, scheme): "Note my decision": Bought / Skipped / Sold, the amount (optional), and a
  short reason in your own words.
- Saved with it: the date, today's price or NAV, and the app's call and hold at that moment (so a later change cannot rewrite it).

## How it is scored
- Shares, ETFs, REITs: the stored daily close; funds: the NAV. Checked 6 and 12 months after the decision.
- Bought or Sold: right if the price then was higher (bought) or lower (sold) than on the day.
- Skipped: right if the price then was not higher.
- Bonds and schemes have no reliable price: recorded, not scored (their return is fixed unless the borrower defaults).
- Scorecard in the sidebar ("My journal"): your decisions right n of m; the app's call on the same entries right n of m; the latest few.

## Approaches
1. One journal table in research.db, checked when the sidebar opens (picked): no new service, same pattern as the track record.
2. Link to broker trades (Zerodha / Groww export). Rejected for now: needs your broker login or files; can be added later.
