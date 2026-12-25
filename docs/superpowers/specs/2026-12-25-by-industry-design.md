# Find shares by industry: the best industries for the long run, and their best safe shares

## Intent
In Find shares, see which industries are best for the long run, and inside each the best-performing shares that are safe, so the
owner can favour good industries and pick strong, low-debt companies in them.

## Decided
- Safe = a strong, low-debt business: health 65+, at most one warning sign, debt below its own equity (debt/equity < 1).
  Banks and lenders (valued on book value) skip the debt test: borrowing is their business.
- Industries ranked by the share of their companies whose long-run call is Invest (or Invest small), then by median 1-year return;
  thin industries (under 3 shares) come after the rest, so one good company cannot top the list.
- Per industry: number of shares, number safe, median health, median 1-year return; its top 3 safe shares by 1-year return, each
  with its 6-month and long-run calls.
- Industries with fewer than 3 shares are marked "a rough guide".
- Rows from old scans without the debt figure count as "not known" (not safe) and the screen says to scan again.

## Approaches
1. Group the saved scan in Python, show as a second view in Find shares (picked): no new data, instant.
2. Fetch NSE sector indices and rank by index returns. Rejected: says nothing about safety, and a new data source.
3. Rank industries by median 6-month return only. Rejected: the owner asked for long-run quality first.

## Non-goals
Amounts; industry forecasts; new downloads.
