# F&O stage 1: buying Nifty options (calls for up, puts for down), paper only — design

*(Replaces the earlier Nifty futures design: one futures lot is about ₹18 lakh with ₹2–3 lakh margin, too much for a simple
start. Buying options needs only the option's price, and that price is also the most a trade can lose.)*

**Why:** you want a simple way to practise F&O. Buying Nifty options is the simplest: think the market will rise, buy a call;
think it will fall, buy a put. The most a trade can lose is what was paid. This is paper practice only: the app never places
orders, and it never sells (writes) options. Not advice.

## What is traded

- **One lot of a Nifty 50 option, bought, then sold the same day.**
  - Up signal: buy the at-the-money **call** (strike nearest the Nifty level, in 50-point steps).
  - Down signal: buy the at-the-money **put**.
- **Expiry:** the nearest weekly Nifty expiry with **at least 2 trading days left**. Options on their last day lose value very
  fast, so they are avoided.
- **Lot size, expiry weekday and charges** sit in one settings block, confirmed from NSE circulars when building. NSE has changed
  them recently.
- **Never:** selling options, holding past 15:15, or more than 1 lot.

## When to buy and sell (fixed before any test)

- **Signals** come from the intraday rules already in the app, applied to the Nifty index:
  - opening-range break up or down
  - yesterday's high or low break
  - gap-and-go up or down
  - NR7 break
  - pivot bounce at S1 or rejection at R1

  VWAP and the volume check are left out, because the index has no traded volume.
- **Trend:** calls only when the Nifty closed above its 50-day average, puts only when it closed below. This is the same rule as
  the course-ideas test.
- **Exit:** when the Nifty reaches the signal's stop or its 2R target, or at 15:15. The option is sold at its price at that
  moment. One trade per signal.
- **Result in R:** profit ÷ premium paid, so −1 R is a total loss of the premium.

## Prices: the honest problem and how it is handled

Free history of Indian option prices does not exist, so there are two steps:

1. **An estimated test (first, before practice).**
   - Option prices are **estimated** each 5 minutes from the Nifty level, the time to expiry and India VIX (the market's own
     measure of expected movement, already saved daily), using the standard Black–Scholes formula.
   - A bid–ask cost of 1% of the premium is added on each side.
   - The page labels it **"estimated, not real option prices"**.
   - Same two-halves judging as before. **Only if** it makes money after charges in both halves, with at least 30 trades, does
     step 2 start.
2. **Live paper trading with real prices (the real test).**
   - During market hours the checker reads the real price of the chosen option from NSE's public option chain. If it is
     unavailable, the plan waits and the page says so.
   - Every price read is saved, so the app builds its **own real option price history** over time.
   - After 30 live trades, the Scoreboard judges them the same way. **That** result is the one to trust.

## Charges (option buying)

- Brokerage ₹20 per order
- STT 0.1% of the premium on the sale
- NSE exchange fee on option premium
- SEBI fee
- Stamp duty on the buy
- GST 18% on brokerage and fees

Exact rates go in the settings block, with their source.

## Paper account

- **A separate F&O paper account, ₹1 lakh,** kept apart from the share practice.
- A trade is **skipped if one lot's premium is above ₹15,000** (15% of the account), so a single trade can never lose more than
  that.
- At most **2 option trades a day**, to avoid overtrading.

## Where it shows

- **Practice → a new "Nifty options" section:** today's plan (the signal, call or put, strike, expiry, premium), its live status
  and result, and the scoreboard in R.
- **The estimated test's result,** with its label, and the live result once 30 trades exist.

## Approaches considered

- (a) Estimated test first, then live paper trading with real prices (**chosen**: cheap, honest about its limits, and builds real
  history).
- (b) Live paper trading only, with no test: simple, but gives no early warning if the idea clearly fails.
- (c) Paid historical option data: most exact, but costly. It can be added later if this proves worthwhile.

## Known limits (shown on the page)

- Estimated prices are not real prices: real premiums can be higher, especially around news.
- NSE's option chain is a public web page, not an official feed, and can be slow or blocked.
- Most option buyers lose money, mainly because options lose value every day the market doesn't move.
- SEBI found about 9 in 10 individual F&O traders lost money.
- This is research, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- The settings block's figures, confirmed from NSE.
- How often live prices are read (aim: every 10 seconds only while a trade is open).
- The section's layout.
