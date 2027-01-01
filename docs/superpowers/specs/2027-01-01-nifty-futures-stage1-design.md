# F&O stage 1: Nifty futures, tested first, then paper-practised — design

**Why:** you want futures and options in daily practice. Stage 1 is Nifty futures only: they move almost exactly with the Nifty
index, so we can test them on the index prices we already save, before any paper trade. Options come later, and only if this
stage makes sense. Research and paper practice only; the app never places orders. Not advice.

## What is traded

- **One lot of the current-month Nifty 50 future**, long or short, opened and closed the same day.
- **Lot size, expiry day and charges** come from one settings block, checked against NSE's circulars when building. NSE has
  changed lot sizes and expiry days recently, so they are written down with their source, not guessed.
- **Prices:** the Nifty 50 index's 5-minute bars (Yahoo `^NSEI`). Within a day the future moves with the index point for point.
  Its premium over the index (the "basis") barely moves intraday, so it is not modelled. Slippage is 0.01% each way: the Nifty
  future is far more liquid than single shares.
- **History:** Yahoo's 60 days now. The app's daily 5-minute saving adds `^NSEI` from now on, so the test grows over time.

## The rules (fixed before the test)

- **Strategies:** the intraday rules already in the app, on the Nifty itself:
  - opening-range breakout and breakdown
  - yesterday's high breakout and yesterday's low breakdown
  - gap-and-go up and down
  - NR7 breakout and breakdown
  - pivot bounce at S1 and rejection at R1
- **VWAP is left out,** because the index has no traded volume to build VWAP from. The **volume filter is left out** for the same
  reason.
- **Direction:** longs only on uptrend days and shorts only on downtrend days. Uptrend means the Nifty's last close is above its
  50-day EMA; downtrend, below it. This is the trend rule from the course-ideas test.
- **Exits:** stop as in each rule, target 2R, exit at 15:15, stop first if one bar touches both.
- **Size:** always 1 lot. The rupee risk is the stop distance × lot size. A plan whose risk is above 2% of the F&O paper account is
  skipped, so a wide stop cannot risk too much.

## Charges (F&O, per NSE and broker rates)

- Brokerage ₹20 per order
- STT 0.02% on the sale side
- NSE exchange fee on futures
- SEBI fee
- Stamp duty on the buy side
- GST 18% on brokerage and fees

The exact rates sit in the settings block, with their source.

## The test

- **Data:** every saved 5-minute Nifty day: 60 now, growing daily.
- **Two runs:** every signal taken, and trend-filtered (the main one).
- **Judged in two halves** (first and second half of the days), as before:
  - **Passed:** average R above zero after charges in both halves, with at least 30 trades.
  - **Better than nothing, still losing:** average R improves but stays below zero.
  - **Did not work:** everything else.
- **Margin** is shown per trade, so you can see what a real account would need: about 12–15% of one lot's value, roughly
  ₹2–3 lakh.

## Daily practice: only if it passes

- **A separate F&O paper account, ₹5 lakh by default,** kept apart from the share practice money.
- Each morning, with the intraday plans, the app locks the Nifty futures plans for the day: the trend decides long or short.
  The checker follows them every 10 seconds, the same as the share plans.
- **The Scoreboard gets a "Nifty futures" section.** It is scored in R after F&O charges, with the month review, exactly like
  the share strategies.
- **If the test fails,** the section shows the test result and stays out of daily practice, the same rule as the course ideas.

## Approaches considered

- (a) Index prices as a stand-in for futures, tested first (**chosen**: free, the data exists, and the difference within a day is
  tiny).
- (b) Real futures prices from a broker API: more exact, but it needs your API key, and history is limited or paid.
- (c) Go straight to daily practice without a test: repeats the mistake the tests have kept catching.

## Known limits (shown on the page)

- 60 days is a short start; the saved history grows daily.
- The index stands in for the future (the basis is ignored intraday).
- One lot is a large position: a 1% Nifty move is about ₹18,000 on 75 units at 24,000.
- Leverage makes both wins and losses large.
- SEBI found about 9 in 10 individual F&O traders lost money.
- This is research, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- The settings block's exact figures, confirmed from NSE circulars when building.
- How the short versions reuse the Plan 14 short code.
- The Scoreboard layout.
