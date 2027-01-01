# Intraday: test whether the 3-share picker beats random picks — design

**Why:** each morning `intraday.pick` chooses 3 Nifty 100 shares. The rules are:
- an average daily range of 1.5–4%
- a setup forming first (NR7, inside day, or a close near the high)
- then the most rupees traded
- one share per sector

The trading rules have been tested, but **the picker never has**. If its 3 shares do no better than 3 random ones, it adds nothing and its reasoning is false comfort. This is a research test only: no rule changes, and the app never places orders.

## What is compared

Each past day with saved 5-minute prices runs the **same 6 live long intraday rules**, with the same entries, stops, 2R targets, 15:15 exit, charges and slippage, on four groups of shares:

1. **Picker:** the 3 shares `intraday.pick` would have chosen that morning, using daily prices up to the day before only.
2. **Random 3:** 3 Nifty 100 shares drawn at random, one per sector, the same way. This is repeated **200 times per day**, so one lucky draw can't decide the result. The draws use a fixed seed, so a rerun gives the same answer.
3. **All shares:** every Nifty 100 share with prices that day, showing what "no picking at all" would earn.
4. **Picker without each rule:** the picker again with one rule switched off at a time:
   - no range band
   - no setup preference
   - no turnover ranking
   - no sector limit

   This shows which rules help and which rules hurt.

## Data

- **The saved 5-minute prices** (table `bars_5m`). Today it holds 61 days for 101 shares, from 5 Oct 2026 to 1 Jan 2027, and grows every day.
- Daily prices for the picker come from `market_data.load_prices`, cut off at the day before, so the picker never sees the day it trades.
- The Nifty 100 list is today's list. This is a small bias: over about 3 months few members change. It is stated on the page.

## How it is judged

- **Average result per trade in R, after charges,** for each group, plus the number of trades and the win rate.
- **The picker passes only if** its average R beats the **median** random draw in **both halves** of the days, **and** beats at least **80%** of the random draws over the whole period.
  - This is the same two-halves idea as the other tests.
  - The 80% mark means "rarely matched by luck".
- **Too little data:** with fewer than 40 days or 100 picker trades, the result is shown as "not enough days yet" and no verdict is given.
- A rule whose removal makes the picker *better* is flagged "this rule hurts".
- **Saved** in `research.db` (table `picker_test`) with the date it was run, like the other tests.

## Where it shows

- **Practice page → intraday section → "Is the picker any good?"** It holds:
  - a small table of the four groups: average R, trades, win rate
  - where the picker ranks among the 200 random draws (for example "better than 72% of random picks")
  - the verdict, or "not enough days yet"
  - the one-rule-off table
- There is a **Run it** button, run as a background job like the other tests.
- The button adds a **monthly reminder** to rerun it, because the 5-minute history grows every day.

## What it does *not* do

- It does not change the live picker, whatever the result. Any new picker (for example a morning scan) is a separate design and gets tested the same way.
- The short and experiment rules are not included. The first test stays simple, and they can be added later if the idea proves useful.

## Approaches considered

- (a) Compare against random picks and against all shares, from saved 5-minute prices (**chosen**: fair and cheap, and it uses data we already collect).
- (b) Compare only against all shares: simpler, but can't tell skill from luck.
- (c) Wait for 30 live trades and judge those: far too slow, and it can't answer "compared with what?".

## Known limits (shown on the page)

- Only about 3 months of 5-minute prices exist so far, so early results are weak evidence.
- Today's Nifty 100 list is used for every day.
- The random draws share the same days and market mood, so a bad month hurts all the groups together.
- This is research, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- The random seed.
- The table layout.
- How the 200 draws are spread across the parallel workers.
