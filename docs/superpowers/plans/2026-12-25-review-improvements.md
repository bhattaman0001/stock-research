# Review Improvements Implementation Plan

**Goal:** Act on docs/reviews/2026-12-25-full-review.md and the UI ideas the owner approved ("proceed with all the improvements").
**Spec:** docs/reviews/2026-12-25-full-review.md (findings + suggested order) and the UI sketches in the conversation.

## Decided policy (owner approved the proposed judgements)
- Sizing as % of investable money: share Invest on both calls 8%, Invest (one call) 5%, Invest small 2.5%; bond AAA/government
  20%, AA 10%, A range 2.5% (5% across all A-range bonds); Wait / Don't invest / BBB or below 0.
- Caps: one investment at most 8%, one industry at most 25%; reduce by what is already held there (My holdings).
- Profile: investable money (after an emergency fund) and income-tax slab, set once in the sidebar, stored in research.db.
- Worth over 2x the price = worth unknown (not fair). Cheap only when even the bear case is at or above the price.
- Cyclical industries (metals, mining, oil, gas, cement, chemicals, power, commodities) cap a long-run Invest at Invest small.
- Long-run call labelled "rule of thumb, not tested on past data"; 6-month call labelled with its edge after costs and tax.
- Bonds: after-tax yield at the owner's slab; spread needed rises as rating falls (AA 1 point, A 3 points); refuse when the
  newest rating is over 12 months old; liquidity note.

## Stages (each: tests first, full suite green, commit)
1. Quick wins: stale track-record text; "+21%" sign; exit line ("Review on <date>"); history shows verdicts; health colours;
   bond box maturity and payout; clearer fair-price sentence; home line.
2. How much: profile store + sidebar form; allocation.size(); amount shown in share and bond results.
3. Decision strip (one combined action + amount), reasons as a scorecard, price-vs-worth ruler, Find shares Action column,
   industry cards, ledger records the calls shown (old chart engine no longer runs for company shares).
4. Honest confidence: cyclical cap, bear-case cheap, worth>2x unknown, labels, after-tax bond rules, rating age, 6-month net edge.
5. Structure: scanner and card share one decision-input builder (+ agreement test); failed steps shown on the card; "data as of".
Deferred (said so in the final report): splitting app.py into page modules; a sources/ package; point-in-time index membership.
