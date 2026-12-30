# Daily practice plan: one intraday share and one swing share, every strategy, judged after the close — design

**Why:** You want hands-on practice before using real money, without trading by hand. Each morning (about 9:00) you click
**Plan a trade**: the app picks 3 shares for intraday and 3 for swing (same or different, from different sectors where possible) and gives a full plan (entry, stop,
target, quantity, exit) for every strategy of each type. The app then paper-trades every plan by itself: while it is open during
market hours it checks about every 10 seconds; if it was closed, it catches up from the day's price history whenever it is next
opened. It scores every plan fairly and builds a scoreboard of which strategies work, with sensible risk, for intraday and for
swing over the same period. Research and practice only; the app never places real orders.

## How the day runs (your steps: open the app, click Plan a trade, look at the results)
1. **9:00, Plan a trade:** the 3 + 3 shares and every strategy's plan for each are saved and locked (never changed after the open).
2. **During market hours, app open:** a background check every ~10 seconds reads the day's **1-minute bars** (Yahoo, a few
   minutes delayed) and moves each plan: waiting -> bought when its entry is reached -> sold at stop or target; intraday plans
   are sold at 3:15 pm if still open. The live NSE price (every ~10 s) is shown on the page for watching only.
3. **App closed during the day:** nothing runs; when you open it again (even after the close) the same check replays the whole
   day's 1-minute bars, so every plan ends exactly as if the app had been open. Running the check again never changes a result.
4. **After the close:** results per plan, the day's summary, and the scoreboard.

## Goals / non-goals / anti-goals
- Goals: a pre-open plan each trading day; both trading types tested side by side over the same days; a fair after-close
  scoring of every strategy; a scoreboard per strategy and per type.
- Non-goals: live intraday signals during the day (Yahoo's minute data is delayed); real orders; options or futures.
- Anti-goals: changing a plan after the open; judging a strategy on luck (a big win that broke its own risk rule is not
  "good"); suggesting thin, illiquid shares.

## The morning plan (made before 9:15, from yesterday's close)
**Intraday shares (3):** the Nifty 100 shares best suited to a same-day trade: highly traded (most rupees traded on average),
moving enough in a day to reach a target (average daily range 1.5–4% of price), and with a setup forming (for example a quiet NR7
day, a close near its high); at most one per sector where possible, so one sector's news does not decide the month.

**Swing shares (3):** the top 3 picks from Swing Setups (Nifty 500 leaders with a setup on the last close), ranked by strength,
from different sectors where possible.

**Intraday strategies** (one plan each, for each of the 3 shares; levels from yesterday's prices and today's first 15 minutes):
1. Opening range breakout: buy above the high of 9:15–9:30, stop below its low.
2. Previous-day high breakout: buy above yesterday's high, stop 1 ATR(5-min) below.
3. VWAP pullback: after 10:00, buy when a rising price dips to the day's VWAP and turns up; stop below the dip.
4. Gap-and-go: if it opens 0.5%+ above yesterday's close and holds the first 15 minutes, buy above that range.
5. NR7 breakout: after a narrow-range day, buy above yesterday's high (stop yesterday's low, or 1% if wider).
6. Pivot bounce: buy near pivot support S1 when it holds, stop below S1.
All: target = 2 × risk; quantity so that the stop loses at most 0.5% of the practice account (intraday); everything sold by
3:15 pm; no trade if the trigger never comes. A plan whose trigger depends on the day (2–6) is stated as "buy if price goes
above ₹X" etc., so it is fixed before the open.

**Swing strategies:** the six existing ones (52-week high, VCP, pocket pivot, 20-day pullback, NR7, delivery surge) for each swing
share, with their entry, stop, target (2:1), quantity (1% risk) and 10-day limit.

## After the close: replay and score
- Intraday: the day's 1-minute bars from Yahoo (free, last 7 days) replay each plan: was the trigger reached, then the stop or
  target first, else the 3:15 close. Swing: the existing paper-trade settlement (swing plans continue up to 10 days).
- Why bars and not only the live price: a quick spike between two 10-second checks could touch a level and be missed; the
  1-minute high and low never miss it, and they work the same whether the app was open all day or not.
- Costs: intraday charges (STT 0.025% on the sale, lower stamp duty) and delivery charges for swing.
- **"Sensible" score per trade:** the result in R (profit ÷ planned risk); a rule check (loss no bigger than planned, entry only
  on the trigger, exit by plan); a trade that broke its plan is marked even if it made money.
- **Scoreboard** (per strategy, intraday vs swing, same dates): trades, triggered %, win %, average R (expectancy), worst
  loss in R, total after costs, and "too few to judge" under 20 trades. Plus a running practice-account line vs Nifty.

## The month: 20–30 trading days, then a month review
- **Every plan is a row on the scoreboard**, intraday and swing alike, one per strategy per day, including "not triggered" and
  "broke its plan". Nothing is skipped or edited, so the month is an honest sample.
- The practice runs for **20–30 trading days** from the first Plan a trade; the page shows "day 7 of 30".
- **Month review** (a tab, and shown automatically after day 30, or any time on demand): each strategy ranked by its average
  result in R after costs, with its win rate, worst loss, how often it triggered, how often it kept to its plan, and its 60-day
  replay beside it. Verdicts:
  - **Worked sensibly:** positive average R over at least 15 real trades, no loss beyond its plan, and its 60-day replay agrees.
  - **Promising, keep testing:** positive, but under 15 trades or the replay disagrees.
  - **Did not work:** negative average R, or losses bigger than planned.
- The review ends with plain notes on what to try with a little real money: which strategy, how much to risk per trade (no more
  than the practice risk), and a reminder that one month is a small sample and real fills can be worse.
- Three intraday shares a day give each intraday strategy about 60–90 chances a month (fewer when its entry is not reached), so a
  verdict usually rests on 30–60 real trades; the review says how many each verdict rests on.

## Before trusting a strategy: a 60-day test
Each intraday strategy is also replayed on the last 60 days of 5-minute data (Yahoo's limit for 5-minute bars) for the chosen share and the Nifty 100's most
traded shares, so the scoreboard starts with a record, not from zero.

## Approaches considered
- (a) Three intraday + three swing shares daily, every strategy of each type, scored after the close (chosen: about 3 times the
  trades of one share, and results that hold across shares, not one share's luck).
- (b) Swing only: misses your intraday practice.
- (c) One share of each, or many (10+): one is too few trades and one share's news can decide everything; many adds weaker picks.

## Known limits (on the page)
Yahoo's 5-minute data is delayed and can differ slightly from NSE's; inside one 5-minute bar the order of high and low is unknown
(the stop is counted first); 60 days is a short test; intraday trading is high-risk and most retail intraday traders lose money
(SEBI study, 2023); not advice.

## Left to the builder (my calls)
Exact share-suggestion thresholds; 0.5% intraday risk per trade; 3:15 pm exit; scoreboard minimum of 20 trades.
