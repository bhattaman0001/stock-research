# Swing Setups and paper trading — design

**Why:** The Swing page tests four rules and, since none beat Nifty, shows no trades: honest but not useful. You want to see every
share that matches a famous swing strategy today with the full trade plan (entry, stop, target, quantity, time limit), and to
test the app's picks in the real market without money: record them each evening and check them after each close. Research
only; the app never places orders.

## Goals / non-goals / anti-goals
- Goals: a Swing Setups page listing today's picks per strategy with the full plan and each strategy's tested record; paper
  trading that records every pick automatically and settles it with real prices after each close; a daily report vs Nifty and
  per strategy.
- Non-goals: real orders, broker logins, intraday (minute) data, options, short selling, leverage.
- Anti-goals: cherry-picking (picks edited or dropped after the fact), filling at the signal day's close, ignoring costs,
  calling a strategy good before about 30 closed paper trades.

## Ideas taken (no code copied; MIT/Apache projects credited in the module notes)
| From | Idea |
|---|---|
| Screeni-py (MIT) | Leaders first (trend template + relative strength), then setups; quantity from risk per trade |
| india-swing-trader (MIT) | Each strategy's record after costs, rules fixed before the test years (2016–22 vs 2023–today) |
| PKScreener (MIT) | Per-strategy hit rate and "growth of ₹1 lakh" |
| OpenAlgo (AGPL: ideas only) | Paper trades in their own tables; the paper page looks clearly different |
| StoxSim (MIT) | Slippage against you on every fill |
| vectorbt / backtrader (ideas only) | Next-open fills; stop first when a day touches both; a gap through the stop fills at the open |
| freqtrade (ideas only) | An exit reason on every trade |
| LEAN / Zerodha calculator (Apache/MIT) | Indian costs in their own module, dated rates |

## 1. Swing Setups page (replaces the current Swing page)
- **Universe:** Nifty 500 members with prices (as today).
- **Leaders:** Minervini trend template (close above the 50-, 150- and 200-day averages; 50 > 150 > 200; 200-day rising for a
  month; within 25% of the 52-week high; at least 30% above the 52-week low) and relative strength (12-month return) in the top
  30% of the Nifty 500. Shown as a column; setups are looked for in leaders only.
- **Strategies** (exact rules fixed before testing):
  - 52-week-high breakout: close at a new 52-week high on volume 1.5× its 50-day average.
  - VCP / tight base: the last three 10-day ranges each narrower than the one before, close above the base high.
  - Pocket pivot: volume above the highest down-day volume of the last 10 days, close above the 10-day average.
  - Pullback to the 20-day average: a leader's low touches the 20-day average and closes above it.
  - NR7 / inside day: the narrowest range of 7 days (or inside the day before); entry above its high.
  - Delivery surge (kept from today): delivery % far above its 20-day average.
- **Trade plan per pick:** entry = next open (an after-market order); stop = the setup's low or 1.5 ATR, whichever is closer
  but at least 1 ATR; target = 2 × risk (reward-to-risk 2); time limit 10 trading days (2 days as an option); quantity = 1% of
  your capital ÷ (entry − stop), whole shares, capped at 20% of capital per trade.
- **Columns:** Copy (symbol) · Strategy · Leader · Entry · Stop · Target · R:R · Time limit · Quantity · ₹ at risk ·
  strategy record (trades, win rate, typical return vs Nifty, 2023–today).
- **Record:** each strategy tested on 10 years with the paper-trading rules below and the same costs; "edge" only if its
  2023–today typical return beats Nifty's over the same days (as today). Every pick is shown either way, with the record beside it.

## 2. Paper trading
- **Account:** a virtual ₹1 lakh (changeable), never mixed with real holdings; the page has a clear "PAPER" look.
- **Recording:** every pick on the Swing Setups list is saved as a paper trade the evening it appears (one per share and strategy
  per day; a share already open in the same strategy is not added again). You can also paper-buy a pick by hand. Saved trades
  are never edited or deleted; only settlement changes them.
- **Settlement** (after 3:30 pm, when the app is opened or on "Settle now"; safe to run twice):
  - fill at the next trading day's open plus 0.05% slippage against you;
  - if that open is already past the stop or the target: skipped (exit reason GAP_SKIP), no cost;
  - each later day: low ≤ stop → sold at the stop (or at the open, if it opened below the stop); high ≥ target → sold at the
    target; both on one day → the stop; time limit reached → sold at that day's close;
  - holidays and suspended days wait; a split or bonus adjusts the open trade's levels and quantity.
  - Exit reasons: STOP, TARGET, TIME, GAP_SKIP.
- **Costs (delivery, rates dated so old trades keep theirs):** STT 0.1% buy and sell; stamp duty 0.015% on buys; exchange
  charges and SEBI fee; GST 18% on charges; DP charge on each sale; brokerage 0 (Zerodha-style delivery). Rates are checked against
  NSE/Zerodha pages when built, and listed on the page.
- **Cash:** a trade is skipped if the virtual cash cannot pay for it ("NO_CASH"), so the account never borrows.

## 3. Daily report ("How did the app do?")
- Today: trades opened, closed (with reason), P&L in ₹ and %.
- Running: account value against Nifty 50 total return (dividends in) from the first paper trade; win rate, average gain and
  loss, expectancy, worst drawdown, total costs.
- Per strategy: closed trades, win rate, expectancy, P&L; marked "too few trades to judge" under 30 closed.
- Every trade listed with entry, exit, reason and costs; copyable symbols.

## Approaches considered
- (a) Build inside this app with these ideas (chosen): one place, your data, your Copy buttons and journal.
- (b) Run Screeni-py beside the app: a separate terminal program with its own data and a broker login.
- (c) Signals only, no paper trading: no way to see how the picks work on days that have not happened yet.

## Known limits (on the page)
Daily prices cannot show whether the stop or the target came first on a day that touched both (the stop is counted); the real
open you get can differ from NSE's official open; survivorship in the 10-year record (today's members); paper results need
1-3 months (about 30 closed trades) before they mean much; not advice.

## Left to the builder (my calls, open to change)
Strategy thresholds above; 10-day default with 2 days as an option; ₹1 lakh starting account; 20% cap per trade; settlement
trigger (on opening the app after the close plus a button, no background scheduler).
