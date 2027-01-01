# Intraday: search, honestly, for rule changes that make money — design

**Why:** the picker test showed that every group of shares loses about −0.22 to −0.27 R per trade with today's 6 intraday rules. The rules are the problem, not the shares.

**No one can promise rules that make money.** SEBI found most intraday traders lose. So this design is a fair *search*: try a short list of changes that are fixed in advance, judge them on days they were never tuned on, and say "none work" if none do. It is paper and research only; the app never places orders. Not advice.

## Step 1: find where the loss comes from (no changes yet)

For each of the 6 rules, on the saved 5-minute prices of all Nifty 100 shares, split each trade's result into:
- **before charges:** is there any edge at all?
- **charges and slippage:** how much of the loss they cause
- **by exit type:** target, stop, or 15:15 time exit
- **by entry time:** 9:15–10:30, 10:30–13:00, after 13:00

This tells us what to change. For example, if trades make money before charges, the fix is fewer and bigger trades. If stops are hit in the first 15 minutes, the fix is a wider stop or a later entry.

## Step 2: a fixed list of changes to try (decided now, before any result)

Each change is tested **one at a time** on all 6 rules:

1. **Bigger target:** 3R instead of 2R, so each win is larger than the charges.
2. **Morning only:** no new entries after 11:00. Late breakouts often fail.
3. **Later opening range:** a 30-minute opening range instead of 15 minutes, which gives fewer false breaks.
4. **Move stop to entry at +1R:** a trade that reached +1R cannot become a full loss.
5. **Nifty direction:** buy only when the Nifty is above its own opening price at the moment of entry.
6. **Quiet-day skip:** no trades when India VIX is under its 20-day average.
7. **Only the best rule:** drop every rule that lost money before charges in Step 1.

Then **one combined version** (Step 3) is built from the changes that helped, and it is not tuned further.

That is at most **8 versions × 6 rules.** The list is kept short on purpose: with many tries, one will look good by pure luck.

## Step 2b: four new strategies (reversal ideas and a pair trade)

All of today's rules follow moves ("it's moving, join it"), and they lose. These four ideas test the opposite family ("it went too far, it will come back") plus a trade that doesn't depend on the market's direction.

Each one has exact rules, fixed now. Each uses the same 5-minute prices, charges, slippage, 15:15 exit and one-trade-per-share-per-day limit.

1. **Bollinger Band reversal** (long and short)
   - **Bands:** 20 bars, 2 standard deviations, on 5-minute closes.
   - **Buy:** a bar closes back *inside* the lower band after the previous bar closed below it.
   - **Short:** the mirror image at the upper band.
   - **Stop:** the extreme of the move outside the band.
   - **Exit:** at the middle band (the 20-bar average), at the stop, or at 15:15.
   - No entries before 09:45 (the bands need 20 bars of the day and the previous day).
2. **RSI reversal** (long and short)
   - **RSI:** 14 bars, on 5-minute closes.
   - **Buy:** RSI rises back above 30 after being below it.
   - **Short:** RSI falls back below 70 after being above it.
   - **Stop:** the lowest low (or, for a short, the highest high) of the last 5 bars.
   - **Exit:** at 2R, at the stop, or at 15:15.
3. **Candlestick reversal** (long and short)
   - **Hammer (buy):**
     - the lower wick is at least 2× the body
     - the upper wick is at most 0.5× the body
     - the bar's low is the lowest of the last 6 bars
     - its volume is above the 20-bar average
   - **Shooting star (short):** the mirror image.
   - **Entry:** the next bar breaks the hammer's high (or, for a short, the star's low).
   - **Stop:** the other end of the hammer or star.
   - **Exit:** at 2R, at the stop, or at 15:15.
4. **Pair trade** (buy one share, short the other, the same rupee amount each)
   - **Fixed pairs**, in the same sector, chosen now:
     - HDFCBANK–ICICIBANK
     - TCS–INFY
     - RELIANCE–ONGC
     - TATASTEEL–JSWSTEEL
     - MARUTI–M&M
     - SUNPHARMA–CIPLA
   - **Gap:** the log-price ratio of the two shares, measured in standard deviations (z) over the last 20 days of 5-minute bars, up to the day before.
   - **Entry:** when |z| goes above 2 during the day, buy the cheaper share and short the dearer one.
   - **Exit:** when z comes back to 0, when |z| reaches 3 (the stop), or at 15:15.
   - **R:** the rupee result ÷ the loss at |z| = 3. Charges are paid on both legs.

**Judged the same way as Step 3:**
- They are chosen or dropped on the first half only.
- They must make money after charges on both check parts.
- They are **not** mixed into the combined version: each one passes or fails on its own.

With these, the search tries at most **12 ideas**. The final check part is still looked at once.

## Step 3: how a change is judged, without fooling ourselves

- **Days are split in three, in order:**
  - **first half:** used to see which changes help
  - **the next quarter:** check (no choosing here)
  - **the last quarter:** final check, looked at **once**, after the combined version is fixed
- **A change "helps"** if it raises the average R on the first half, with 100+ trades.
- **The combined version passes** only if **both** of these hold:
  - its average R is **above zero after charges** on both check parts
  - it beats today's rules on both
- **The same charges, slippage and no-look-ahead rules** as every other test apply.
- The list, the split and the pass rule are written into the code's settings **before** the first run, and they are not changed after seeing results.

## Step 4: if something passes

- It goes into **daily practice as a new experiment** beside today's rules (like the course ideas). It does **not** replace the main plan.
- After **30 live paper trades** it is judged the same way on the Scoreboard. Only a pass there counts.
- **If nothing passes,** the page says so plainly: "No intraday change made money after charges. Intraday practice stays as a learning exercise."

## Where it shows

**Practice → Scoreboard → "Can the intraday rules be fixed?"** It holds:
- a Run button (a background job)
- the Step 1 breakdown
- a table of each change against today's rules (first-half average R, trades, whether it helped), and one for the four new strategies
- the combined version's result on both check parts, and the verdict
- a monthly reminder, because the saved days grow

## Approaches considered

- (a) A short, fixed list tested on unseen days (**chosen**: honest, and a "no" is still a useful answer).
- (b) A wide automatic search over many settings: finds something that looks good almost every time, usually by luck.
- (c) Give up on intraday and focus on swing momentum: reasonable, and still possible after this test if nothing passes.

## Known limits (shown on the page)

- Only about 61 days now, so each check part is about 15 days. That is thin, and a pass is a reason to practise, not to trust.
- Pair trades assume every share can be shorted for the day; a broker may not allow every share.
- Yahoo's 5-minute prices are rough, and the order of the high and low inside a bar is unknown, so the stop is counted first.
- Real fills around breakouts can be worse than the 0.05% slippage used.
- This is research, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- The exact cut days of the three parts.
- The table layout.
- How Step 1's breakdown is drawn.
