# Momentum: test with the index members of each date (fix the "today's members" bias) — design

**Why:** the 10-year momentum test uses **today's** Nifty 200 list for every past date. Companies that rose got added over the years
and companies that collapsed got removed, so the test leaves out the losers it would really have held. Momentum suffers most from
this, because it buys the strongest risers. Some of those later crashed out of the index, and the test never sees them. Our result
(33% a year in 2016–2022, 25% in 2023–today) is an upper limit, not an honest estimate. Momentum is the only strategy that passed,
so this matters. Research only; the app never places orders.

## What changes

1. **A dated member list.** NSE announces every Nifty 200 change in a press release on niftyindices.com: the twice-yearly reviews
   plus one-off replacements (mergers, delistings). We build a file of changes with these columns:
   - effective date
   - symbol
   - added or removed
   - source release

   Starting from today's 200 members, we apply the changes **backwards** to get the members on any past date.
   - Kept in the repository as `stock_research/data/nifty200_changes.csv`. It is public information, so it is fine to commit.
   - **Check:** every rebuilt list must have exactly 200 members (± a few around a change date). Any date that fails is shown, not
     hidden.
2. **The test uses the members of each rebalance date.** At every June and December rebalance, momentum scores only the shares
   that were in the Nifty 200 **on that date**. Nothing else about the rules changes: same score, top 30, equal weight, charges,
   periods and Nifty benchmark.
3. **Prices for companies that left.**
   - We download Yahoo prices for every symbol that was ever a member, not only today's.
   - **A share with no price history at all** (Yahoo drops some delisted or merged tickers) cannot be scored. It is counted and
     shown as "members without prices". If more than 5% of members on any date have no prices, the result for that period is
     marked "unreliable".
   - **A held share whose prices stop** (merged, delisted) is sold at its last known price on its last day, and the cash waits for
     the next rebalance. This is a cautious assumption; a merger usually pays at least the last price.
   - **Renamed symbols** (for example Zomato → ETERNAL, Tata Motors → TMPV) are mapped to one price history, so a rename is not
     treated as a removal.
4. **A check against the real index.** NSE publishes the Nifty200 Momentum 30 index's yearly total returns (factsheet and monthly
   index dashboards). The page shows our corrected yearly returns next to the official index's for the same years.
   - Ours will differ, because we use equal weights and charges and the index does not.
   - A gap above 10 percentage points in any year is flagged "check the test", not ignored.

## How it shows

- The momentum row on the Swing page's Tested strategies tab shows the **corrected** result, with "members of each date" in its
  label.
- The old result stays next to it, labelled "today's members (biased)", so you can see how big the bias was.
- A small table shows our yearly return against the official index's yearly return.
- Pass or fail uses the same rule as before (beat the Nifty in both periods), now on the corrected numbers. If it now fails, it
  says so.
- The momentum paper portfolio is not affected: it only uses today's members, which is correct for today.

## Approaches considered

- (a) Rebuild the member lists from NSE's press releases and re-test (**chosen**: removes the bias at its source and keeps our cost
  model).
- (b) Only show the official index's returns instead of our own test: honest, but the index has no charges and uses free-float
  weights, so it is not the strategy we practise.
- (c) Leave it and keep the warning: the only passing strategy would keep a known, large overstatement.

(a) also includes the check from (b), as item 4.

## How the change list is built

- A research step reads every NSE press release from 2016 to today and records each Nifty 200 change. One agent covers each
  half-year, and a second agent checks each half-year's entries against the release text.
- The rebuilt lists are then checked automatically (200 members per date, every removed symbol was a member before its date).
  Gaps are fixed by hand from the releases, and every fix is noted in the file.

## Known limits (shown on the page)

- Some removed companies have no prices on Yahoo; the page says how many.
- Prices of companies that left the index may still carry Yahoo's splitting errors; the existing glitch and adjustment fixes apply
  to them too.
- Weights are equal, not free-float.
- This is research, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- The file's exact column names.
- How renames are listed.
- The table layout on the Swing page.
