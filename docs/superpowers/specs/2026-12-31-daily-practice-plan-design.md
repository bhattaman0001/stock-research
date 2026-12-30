# Daily practice plan: one intraday share and one swing share, every strategy, judged after the close — design

**Why:** You want hands-on practice before using real money. Each morning before 9:15 the app suggests one share suited to
intraday trading and one suited to swing trading, and gives a full plan (entry, stop, target, quantity, exit time) for every
strategy of its type. You paper-trade the plans yourself. After the close the app replays the day with real prices, scores every
plan fairly, and builds a scoreboard of which strategies work, with sensible risk, for intraday and for swing over the same
period. Research and practice only; the app never places orders.

## Goals / non-goals / anti-goals
- Goals: a pre-open plan each trading day; both trading types tested side by side over the same days; a fair after-close
  scoring of every strategy; a scoreboard per strategy and per type.
- Non-goals: live intraday signals during the day (Yahoo's minute data is delayed); real orders; options or futures.
- Anti-goals: changing a plan after the open; judging a strategy on luck (a big win that broke its own risk rule is not
  "good"); suggesting thin, illiquid shares.

## The morning plan (made before 9:15, from yesterday's close)
**Intraday share:** the Nifty 100 share best suited to a same-day trade: highly traded (most rupees traded on average), moving
enough in a day to reach a target (average daily range 1.5–4% of price), and with a setup forming (for example a quiet NR7 day,
a close near its high). One share; the next two are shown as alternatives.

**Swing share:** the top pick from Swing Setups (a Nifty 500 leader with a setup on the last close), ranked by strength.

**Intraday strategies** (one plan each; levels from yesterday's prices and today's first 15 minutes):
1. Opening range breakout: buy above the high of 9:15–9:30, stop below its low.
2. Previous-day high breakout: buy above yesterday's high, stop 1 ATR(5-min) below.
3. VWAP pullback: after 10:00, buy when a rising price dips to the day's VWAP and turns up; stop below the dip.
4. Gap-and-go: if it opens 0.5%+ above yesterday's close and holds the first 15 minutes, buy above that range.
5. NR7 breakout: after a narrow-range day, buy above yesterday's high (stop yesterday's low, or 1% if wider).
6. Pivot bounce: buy near pivot support S1 when it holds, stop below S1.
All: target = 2 × risk; quantity so that the stop loses at most 0.5% of the practice account (intraday); everything sold by
3:15 pm; no trade if the trigger never comes. A plan whose trigger depends on the day (2–6) is stated as "buy if price goes
above ₹X" etc., so it is fixed before the open.

**Swing strategies:** the six existing ones (52-week high, VCP, pocket pivot, 20-day pullback, NR7, delivery surge) for the swing
share, with their entry, stop, target (2:1), quantity (1% risk) and 10-day limit.

## After the close: replay and score
- Intraday: 5-minute bars for the day from Yahoo (free, about 60 days back) replay each plan: was the trigger reached, then the
  stop or target first, else the 3:15 close. Swing: the existing paper-trade settlement.
- Costs: intraday charges (STT 0.025% on the sale, lower stamp duty) and delivery charges for swing.
- **"Sensible" score per trade:** the result in R (profit ÷ planned risk); a rule check (loss no bigger than planned, entry only
  on the trigger, exit by plan); a trade that broke its plan is marked even if it made money.
- **Scoreboard** (per strategy, intraday vs swing, same dates): trades, triggered %, win %, average R (expectancy), worst
  loss in R, total after costs, and "too few to judge" under 20 trades. Plus a running practice-account line vs Nifty.

## Before trusting a strategy: a 60-day test
Each intraday strategy is also replayed on the last 60 days of 5-minute data for the chosen share and the Nifty 100's most
traded shares, so the scoreboard starts with a record, not from zero.

## Approaches considered
- (a) One intraday share + one swing share daily, every strategy of each type, scored after the close (chosen, as you asked).
- (b) Swing only: misses your intraday practice.
- (c) Many shares per day: more data but too much to paper-trade by hand.

## Known limits (on the page)
Yahoo's 5-minute data is delayed and can differ slightly from NSE's; inside one 5-minute bar the order of high and low is unknown
(the stop is counted first); 60 days is a short test; intraday trading is high-risk and most retail intraday traders lose money
(SEBI study, 2023); not advice.

## Left to the builder (my calls)
Exact share-suggestion thresholds; 0.5% intraday risk per trade; 3:15 pm exit; scoreboard minimum of 20 trades.
