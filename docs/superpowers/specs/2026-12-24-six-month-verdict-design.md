# A 6-month verdict next to the long-run one, on the card and in Find shares

## Intent
Answer "should I put money in this for at most 6 months?" for every company share, next to the existing long-run verdict, on the
share card and as columns in the Find shares list, so the owner can scan an index for 6-month candidates.

## Evidence (Nifty 200 members, monthly since 2017, next 126 trading days)
Top fifth by last-6-month return: +4.3% a 6-month period above the average share, ahead in 8 of 9 years; rose 64% of the time vs
62% for any share (adds return, not safety). Uptrend alone +0.7%; near 52-week high +0.3%; beaten-down reversal -1.4%; low volatility
-4.2%. Survivorship caveat: today's members only, so levels are flattering; the comparison between signals stands.

## Goals
- Card: "Up to 6 months" verdict on top (Invest / Wait / Don't invest, hold, exit rule, reasons with numbers), long-run verdict below.
- Find shares: columns "6-month call" and "Long-run call" (with its hold), sortable.

## Non-goals
- Amounts. Intraday. Changing the long-run rules.

## Anti-goals
- Implying safety: the reason must say the top fifth still fell about 1 time in 3.

## Approaches
1. Momentum rank within the index, with a business veto (picked): the one signal that held up; the veto avoids weak businesses.
2. Reuse the chart rules' 3-month call. Rejected: the app's own replay shows them weak.
3. Absolute 6-month return cut-off (e.g. +20%). Rejected: depends on the market phase; the rank compares like with like.

## The rules (Python, fixed)
- Rank: the share's last-126-trading-day return against the Nifty 200 members' (card) or the scanned index's members (Find shares).
- Weak business (long-run rule's "weak") -> Don't invest.
- Top fifth (rank >= 0.80) -> Invest, hold the full 6 months, then check again. (A 50-day-average exit was tested and dropped: top-fifth
  shares already below it did +19% over 6 months vs +17% for the rest.)
- 0.60 to 0.80 -> Wait (strong, not top fifth).
- Below 0.60 -> Don't invest for 6 months.
- Fewer than 127 days of prices, or under 50 shares to rank against -> "Not enough data".

## Left to the builder
Where the ranking universe is cached, wording, column order.
