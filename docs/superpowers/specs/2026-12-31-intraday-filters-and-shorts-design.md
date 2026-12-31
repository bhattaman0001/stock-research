# Intraday: four ideas from the beginner course, tested before use — design

**Why:** five of the six intraday practice strategies lost money in the 60-day test after charges (orb −0.21 R, pdh −0.15, vwap
−0.36, nr7 −0.22, pivot −0.29; gap +0.01). A beginner course you shared (Neeraj Joshi, Intraday Trading full course, Hindi) teaches
four ideas the app does not use. This design tests them, with exact rules fixed before the test, and keeps only what helps.
Research and practice only; the app never places orders.

## The four ideas, as exact rules

1. **Volume confirms the entry.** An entry counts only if the 5-minute bar it happens on has volume above the average of the 20
   bars before it. These are the previous day's bars early in the morning. The course: "volume above the volume moving-average
   line", and volume should rise for falls too. Applies to all six strategies and to shorts. Otherwise the plan waits for the next
   qualifying bar until 15:15.
2. **Trade with the trend.** The trend is checked at plan time from daily closes up to the previous day. Uptrend: the share's close
   is above its 50-day EMA and the Nifty 50's close is above its own 50-day EMA. Downtrend: both are below. Mixed: no trade that day.
   Longs only in an uptrend, shorts only in a downtrend. (The course's 50 EMA "dynamic support", and RSI above or below 50, are
   the same idea; one rule is used, not three.)
3. **Skip when the reward cannot reach 1:1.** The known levels are yesterday's high and low, the pivot P, R1, S1, R2 and S2. If the
   nearest level in the trade's direction is less than 1 × risk away from the entry, skip the trade. The target stays at 2R. The
   course: "if you risk ₹10 and can only make ₹5, why take it?"
4. **Short selling, mirror rules.** Each strategy gets an exact mirror:
   - opening-range low break
   - yesterday's low break
   - VWAP rejection while VWAP is falling (after 10:00)
   - gap-down-and-go (opens 0.5% or more below yesterday's close)
   - NR7 low break
   - pivot rejection at R1

   The stop goes above, the target 2R below, and the trade closes at 15:15. Stop first if a bar touches both. Slippage counts
   against the trade on both sides. Charges: the same intraday cost model. STT is on the sell side, which for a short is the entry.

## The test

- **Data:** the same 60 days of 5-minute Yahoo bars and the same Nifty 100 shares as the current 60-day test. Account and risk are
  unchanged (₹1 lakh, 0.5% risk per trade).
- **Seven runs, all from the same bars:**
  1. baseline (today's rules)
  2. baseline + volume
  3. baseline + trend
  4. baseline + skip
  5. shorts alone (with the trend rule, since shorting against an uptrend is what the course warns about)
  6. longs with all three filters
  7. longs and shorts with all filters
- **Two halves:** Yahoo keeps only 60 days of 5-minute bars, so there is no older period to check on. The 60 days are split into
  the first 30 and the last 30 days, and a change must help in **both** halves.
- **Kept only if:** it raises the after-charge average R in both halves, and leaves at least 30 trades per strategy over the 60
  days. Under 30 trades it is "too few to judge", not a pass.
- **Fixed before the test:**
  - volume over 20 bars
  - EMA 50
  - the 1R level gap
  - the 0.5% gap
  - 2R targets
  - the 15:15 exit

  No setting changes after seeing the results. A rule that fails is shown as failed.

## Where it shows

- **Practice → Scoreboard:** a new "60-day test of the course's ideas" table, one row per run and strategy, showing trades,
  win %, average R for each half and overall, and worst R.
- **Daily practice:** nothing changes automatically. After the results, you decide which passing rules the daily plan uses.
  Shorts would appear as their own rows ("short") in the intraday table.

## Approaches considered

- (a) All four as fixed rules, tested once in a small batch (**chosen**: few rules, so a lucky result is less likely).
- (b) Add everything from the course, including candles, RSI 30/70 and chart patterns: too many rules for 60 days of data, and
  chart patterns have no exact definition to copy.
- (c) Tune each setting (volume length, EMA period) to the best result: this is how a test fools you.

## Known limits (shown on the page)

- 60 days is a short sample, and the two halves are only a partial check.
- Yahoo's 5-minute volume can be missing or late for some shares. A bar with no volume fails rule 1.
- Short selling in the cash market must be closed the same day. Brokers may refuse to lend some shares, and the test assumes every
  short can be placed.
- The test uses today's Nifty 100 members only.
- This is a test, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- How shorts reuse the long replay code (a direction flag).
- Where the volume average starts on the first day of the data.
- The table layout on the Scoreboard tab.
