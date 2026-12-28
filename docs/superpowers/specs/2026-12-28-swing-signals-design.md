# Swing signals — design

**Why:** the app covers long-term investing and IPOs. Swing trading (holding days to a few weeks) is the one shorter style the
app's own data can test honestly: 10 years of daily prices are saved, and NSE's daily file gives delivery %. A signal is shown
only with its backtested record, the way IPO calls rest on ~580 past listings. Research only; the app never places orders.

## Data (checked)
- `prices.db/prices`: 944 shares, daily open/high/low/close/volume, 2016-12-26 to today (Yahoo, dividend-adjusted).
- `research.db/nse_bhav`: delivery % per share per day — only 20 days saved (from 2026-11-27). Needs a backfill.
- Already fetched per share: results dates (filings), FII/DII, insider trades.

## What it does
1. **Delivery backfill:** a one-time background job reads NSE's daily `sec_bhavdata_full` file for each trading day of the last
   5 years (~1,250 files, 1–2 hours), through the existing `nse_data.bhavcopy` (gateway pacing, holiday check, missing-day memory).
2. **Four setups, exact rules in Python** (no model):
   - **Breakout:** close at a 52-week high; delivery % above its 20-day average.
   - **Pullback in an uptrend:** close above the 200-day average; low touches the 20- or 50-day average; RSI(14) below 40.
   - **Delivery surge:** delivery % above 1.5 × its 20-day average on an up day (close above previous close).
   - **Results drift:** results day close at least 3% above the previous close and in the top third of the day's range.
3. **Backtest** every setup on every share, 2016 onward:
   - Entry at the **next day's open**. Exit at the first of: target entry + 3 × ATR(14), stop entry − 2 × ATR(14) (checked on
     each day's high and low; if both are hit the same day, count the stop), or the close of the 10th trading day.
   - Costs: 0.25% per round trip, taken off every trade.
   - Report per setup: number of trades, win rate, median return, worst-10% and best-10% returns, average days held, and the
     median Nifty 50 return over the same days.
   - **No lookahead:** each figure is used only from the day it was public (results after the close count from the next day).
   - **Out of sample:** rules are fixed; results shown separately for 2016–2022 and 2023–today. A setup is marked
     "no edge" when its 2023–today median return after costs is not above Nifty's.
   - **Minimum sample:** a setup with fewer than 30 trades in either period is not shown.
4. **Today's scan:** after the close, the shares showing each setup today, each with entry (next open, shown as today's close),
   stop, target, hold limit, the setup's record, and a size that risks 1% of the investor profile's capital on the stop.
5. **Swing report:** a "Swing" page in the report style (bold headings, short lines, tables, no drop-downs). A "Track this"
   button adds the signal to the journal; the page compares the journal's live results with the backtest.

## Approaches considered
- (a) **Rule-based setups with a backtest (chosen):** every number is checked against the past; plain rules.
- (b) A model or machine-learning predictor: harder to explain, easy to overfit on one market history; rejected.
- (c) Signals without a backtest: what many apps show; no way to know if they work; rejected.

## Non-goals
No intraday, options, futures or order placement. No model-written targets. No fundamentals in the setups (they stay in the
share report).

## Known limits (shown on the page)
- Survivorship bias: today's 944 shares only; delisted companies are missing, so past results look a little better.
- Delivery-based setups are tested only on the backfilled years (about 5).
- Yahoo prices are dividend-adjusted; returns are right, but shown entry/stop/target use today's unadjusted close.

## Left to the builder
Storage of backtest results, the job's progress line, table layout.
