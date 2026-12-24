# One verdict per share: invest or not, and for how long

## Intent
When a share's name is typed, the card answers one question first: should I invest in it, and for how long? It gives a clear call
with the numbers and reasons behind it, then a short picture of the business (how it earns, profits, what it gives back, who owns
it). The chart reading and the old three time frames run in the background and only adjust timing. For the owner's own decisions.

## Goals
- One verdict at the top: Invest / Invest small / Wait / Don't invest, with a holding duration.
- 3-5 reasons, each with its number (profit growth, return on equity, debt, price against worth, trend).
- Four short lines under it: business, profits, payouts to investors, owners.

## Non-goals
- How much to invest (no amount, no share counts).
- The 1 month / 3 months / 1 year+ tabs, buy zones, stop-loss and target as separate sections.

## Anti-goals
- A verdict carried by the chart: the app's own replay shows its chart rules are weak beyond a month (IOC: 1-year buy calls right
  50% vs 69% on any day), so the chart may only change timing, never the yes/no.
- Confident words without the number behind them.

## Approaches
1. Business + price decide, chart sets timing (picked). Strong business at a fair price is a yes; a weak business is a no whatever
   the chart says. Duration follows the reason. Fits the evidence above.
2. Weighted score of everything (business, price, chart, track record) into one number. Rejected: hides why, and lets the weak
   chart rules swing the call.
3. Only say yes when backtested history supports it. Rejected: business quality and fair value cannot be replayed on past data
   (the app only knows today's figures), so it would almost never say yes.

## The rules (Python, fixed)
- Business: health score 65+ strong, 45-64 average, under 45 weak; 2+ red flags counts as weak.
- Price: worth at least 20% above the price = cheap; valuation.is_fair = fair; otherwise expensive. Worth over twice the price is
  treated as fair, not cheap (usually a data effect). No value (insurers, missing data) = judged on the business alone, said so.
- Verdict:
  - weak business -> Don't invest
  - strong + cheap or fair -> Invest; hold 5+ years if profit growth and return on equity are both 15%+, else 3-5 years
  - strong + expensive -> Wait, with the price at which it becomes fair
  - average + cheap -> Invest small; hold until it reaches its worth (about 1-2 years)
  - average + fair -> Wait (no business or price edge)
  - average + expensive -> Don't invest
- Timing (Invest verdicts only): in a downtrend (below the 50- and 200-day averages) -> "buy in 3 parts over 3 months"; else
  "buy now".
- ETFs, index funds and REITs keep their own simpler view (no business verdict).

## Left to the builder
- Exact wording, which existing sections fold away, how the model write-up uses the verdict facts.
