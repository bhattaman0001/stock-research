# Tested swing strategies: momentum and RSI(2) pullback — design

**Why:** the six current swing strategies share one exit rule that I chose myself. They lost money on average in our 10-year test,
and only their entry signals come from well-known traders. You asked for strategies that other people have tested. A research
sweep (four searches, nine skeptical checks, 31 Dec 2026) found that no swing strategy of a few days has strong, independent,
after-cost proof on Indian shares. Two stand out:

- **Momentum.** This has the strongest proof of any strategy found (Jegadeesh & Titman 1993, replicated across countries and in the
  Hou-Xue-Zhang and Jensen-Kelly-Pedersen replication studies). Its Indian form, the Nifty200 Momentum 30 index, has been followed
  by real ETFs since 2020. It holds for months.
- **RSI(2) pullback (Larry Connors).** This is the best-known short swing method. The effect behind it, that sharp short falls tend
  to bounce back, is well replicated (Jegadeesh 1990, Lehmann 1990, Blitz et al. 2013). The exact rules come from a course
  seller, and costs eat into it, so its proof is mixed.

We copy their published rules exactly, with no tuning. Our own test answers one question only: do they survive Indian shares and
Indian charges? Research and practice only; the app never places orders.

## 1. Momentum (Nifty200 Momentum 30 rules)
- **Universe:** Nifty 200 members.
- **Score:** for each share, the 6-month and 12-month price returns, each divided by the share's yearly volatility (the standard
  deviation of daily returns over 1 year, annualised). Each ratio becomes a z-score across the 200 shares, and the score is the
  average of the two. NSE's method also caps extreme z-scores at ±3, and so do we.
- **Portfolio:** the top 30 by score.
- **Rebalance:** every 6 months, on the last trading day of June and December, scored on prices up to the end of May and
  November. *(Corrected 1 Jan 2027 to match NSE's published schedule; it first said the first trading day.)* Sell the shares that left the top 30, buy the new
  ones, and keep the rest.
- **Our one difference:** NSE weights by score × free-float market cap. We weight equally (₹1 lakh ÷ 30 per share) because we do
  not have free-float data. The page says so.
- **No stop-loss and no target.** That is how the index works.

## 2. RSI(2) pullback (Connors' original rules)
- **Universe:** Nifty 200 members (liquid shares, close to Connors' S&P 500).
- **Entry:** the close is above its 200-day simple average, and the 2-day RSI (Wilder) closes below 5. Buy at that day's close.
- **Exit:** sell at the close of the first day the price closes above its 5-day simple average.
- **No stop-loss and no target.** That is how Connors published it. Instead, the app records each trade's worst drop while it was
  held, so you can see the risk this rule carries.
- **Size:** 10% of the practice account per trade (₹10,000 of ₹1 lakh). Connors' tests held about 10 positions at once. Each trade
  is its own, as now.

## The 10-year test (both, before anything uses them)
- **Data:** the app's prices, Dec 2016 to today. Periods: 2016–2022 and 2023–today, the same as the current swing records.
- **Costs:** Indian delivery charges and 0.05% slippage each way, from the existing cost model.
- **Benchmark:** Nifty 50 over the same days.
- **Pass:** for momentum, returns above the Nifty after costs in both periods. For RSI(2), a positive average trade after costs in
  both periods, and better than buying the Nifty on the same days. Anything else is marked "did not survive Indian costs" and
  shown, not hidden.
- **Known bias:** the app has only today's index members, so shares that dropped out of the index (often the losers) are
  missing. The results look somewhat better than reality, and the page says so.
- **The rules are fixed before the test.** No setting changes after seeing the results.

## Where they show
- **Swing page:** a new "Tested strategies" section above the current six, with each strategy's 10-year record beside its source.
  The six current strategies stay, labelled "signals from traders, our own exit rule, lost money in our 10-year test", until you
  decide to remove them.
- **Daily practice:** the swing part uses **RSI(2) pullback** signals in place of the six. Each evening's Plan a trade lists the
  Nifty 200 shares that fired that day (there may be none), each bought at that close in paper and sold at the close above its
  5-day average. Every share then has a single strategy, so there are no copied trades.
- **Momentum practice portfolio:** a separate paper portfolio of 30 shares (₹1 lakh), started at the next rebalance (or now, if
  you prefer), checked after each close, and rebalanced in June and December. It is scored against the Nifty, not per trade.

## Approaches considered
- (a) Exact published rules, tested once on our data (**chosen**: rules others tested; our test only checks Indian costs).
- (b) Trust the published results without our test: they come from US shares with lower charges, and published edges shrink
  after publication (McLean & Pontiff 2016).
- (c) Tune the settings on our data until they look good: this is how backtests fool people.

## Known limits (shown on the page)
Momentum can crash when markets rebound sharply. RSI(2) has no stop, so a rare loss can be large. Results are before tax.
Missing ex-members flatter the results. This is research, not advice; I am not a licensed advisor.

## Left to the builder (my calls)
The exact Wilder RSI formula, data-length minimums (at least 252 days for momentum, 200 for RSI(2)), and how the existing swing
page lays out the new section.
