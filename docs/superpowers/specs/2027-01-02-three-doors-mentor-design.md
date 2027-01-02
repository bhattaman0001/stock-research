# Three doors and a mentor: a simpler app built around one share at a time — design

**Why:** the app grew one section per feature and per test. Today there are:
- five sidebar dialogs
- a Practice area with 4 tabs and about 8 test sections
- long captions everywhere
- strategies that failed their tests, still on the daily screen

It has become too crowded to use for what you actually need: **a trader mentor that helps you look at a share's
financials and technical picture, and helps you decide.** This redesign keeps every working part and every number.
It changes where things are and how much is shown at once.

**Kept unchanged:**
- Python computes every number; the local model only explains them.
- The app never places orders.
- Every results screen says *"This is research, not advice: I am not a licensed advisor."*

## What you come to the app for (three doors)

```
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│ Look up a share  │ │ Find a trade     │ │ Grow long-term   │
│ any share: long- │ │ one intraday or  │ │ momentum picks   │
│ term verdict +   │ │ swing share, the │ │ for your money,  │
│ financials +     │ │ full plan, paper │ │ next swap date   │
│ technicals       │ │ only             │ │                  │
└──────────────────┘ └──────────────────┘ └──────────────────┘
                 My holdings · More
```

1. **Look up a share:** "I have a share in mind", whether to judge it for the long term or to understand it.
2. **Find a trade:** "Give me one share to trade today, intraday or swing, with the full plan, and teach me how the plan
   was made."
3. **Grow long-term:** "Pick shares for me to hold": the momentum portfolio, the one method that beat the Nifty in
   testing.
4. **More:** everything else, as it is today: the research lab (all the tests and their tables), the journal, IPOs,
   funds, bonds, schemes, the track record and the raw tables.

## Goals, non-goals, anti-goals

- **Goals:**
  - Each door is **one screen: one card, with the mentor under it.**
  - The answer comes first, with the reasons one click away.
  - Every number on a card comes from existing Python code, and the mentor can explain how it was worked out.
- **Non-goals:**
  - No new strategy, no new test, and no change to any verdict rule, except the 1:3 target that you chose (Door 2).
  - No features are removed. They move to "More".
- **Anti-goals (a failure even if it works):**
  - a door screen that again shows several tables at once, or needs scrolling past test details to reach the answer
  - a card that makes a failed method look recommended
  - a mentor that states a number Python didn't compute
  - a paper trade that can be logged after the price has already moved

## The structure (your choice: real pages, built one door at a time)

- The app becomes a **multipage app** with Streamlit's page navigation (`st.navigation` / `st.Page`). There are four
  pages: **Look up**, **Find a trade**, **Grow long-term** and **More**. Each has its own address.
- **Home** is the Look up page with the three door cards above its search box. The top strip shows the market status
  (open or closed, India VIX) and the time the prices are from.
- **My holdings** stays reachable from every page (the sidebar or the top bar).
- **The build order, one door at a time.** After each step the app fully works. Today's screens stay in "More" until
  their replacement ships.
  1. Home + Door 1 (Look up a share)
  2. Door 2 (Find a trade)
  3. Door 3 (Grow long-term)
  4. "More" (housing everything else)
- **Layout rules for every door page:**
  - one question per screen
  - the verdict before the numbers
  - at most one table visible at a time
  - long explanations behind a "How this works" expander
  - the Material icons and sentence case the app already uses
  - `st.segmented_control` to switch views, instead of tabs that run every body
  - ECharts for new charts
  - no new section without folding an old one away

## Door 1: Look up a share

For any share, fund, ETF, REIT, bond or scheme, exactly as today's search finds them. For a share, the card shows:

```
TCS · ₹3,412 · prices as of 02 Jan 15:30
Long-term verdict: Invest slowly over 6 months · ₹X of your money   [why ▾]
Momentum: in the top 30 today (rank 12) / not in the list
┌ Financials ─────────────────┐ ┌ Technicals ──────────────────┐
│ Sales growth, profit growth │ │ Trend vs 50/200-day average  │
│ debt, return on equity,     │ │ Support / resistance zones   │
│ valuation (cheap/fair/dear) │ │ Recent move, volatility      │
│ red flags                   │ │ Any swing setup today        │
└─────────────────────────────┘ └──────────────────────────────┘
Mentor: a few plain sentences on what these numbers mean together.
[Ask the mentor ▸]   [Full report ▾]
```

- **All from existing code:** the verdict, amount and holding period (the share card and the decision panel), the
  financials and valuation (the report), the technicals (the snapshot and zones), the momentum rank (the momentum
  scores), and today's swing setup (swing setups).
- **The mentor chat under the card** answers "why?", "what would change this?" and "explain this ratio" from the card's
  own fact sheet (today's chat), and never brings in new numbers.
- Funds and other products keep their existing result screens, shown inside this page.

## Door 2: Find a trade (paper only)

You pick **Intraday** or **Swing** (a segmented control). The page shows **one suggested share** with its full plan:

```
Intraday · Yesterday's high break · RELIANCE   ⚠ This method lost money in testing — paper only
Entry ₹1,312.50   Stop ₹1,304.00   Target (1:3) ₹1,338.00   Qty 58   Max loss ₹493
How these were worked out ▾
  Entry: above yesterday's high (₹1,312.50)
  Stop: half a day's average range below, at least 0.5% away (₹1,304.00) → risk ₹8.50 a share
  Target: entry + 3 × risk = 1,312.50 + 3 × 8.50 = ₹1,338.00
  Quantity: ₹500 you're willing to lose (0.5% of ₹1,00,000) ÷ ₹8.50 = 58 shares
  Charges if it hits the target: ₹…  · net ₹…
Mentor: why this share and this setup today; what would cancel the plan.
[Log paper trade]     Other candidates ▾
```

- **Which share:**
  - **Intraday:** the picker's first share of the day, with its first plan that has a fixed entry.
  - **Swing:** the first swing setup on today's list (leaders first, as today).
  - The other candidates sit in a closed expander below.
- **1:3 targets (your choice):** the target is **entry + 3 × |entry − stop|**, for intraday and swing plans from the day
  this ships.
  - The risk per trade stays as today: 0.5% of capital for intraday, 1% for swing. Quantity is risk money ÷ risk per
    share, capped at the whole account.
  - **The card says honestly** that both 1:2 and 1:3 lost money in testing.
- **"Log paper trade", with an anti-hindsight lock:**
  - It saves the plan **exactly as shown**, only **before the trade can start**: before 09:15 for intraday, before the
    next open for swing.
  - After that the button is disabled and says why. A logged plan can't be edited.
  - It saves into the existing practice records, so the checker follows and settles it like every other plan.
  - One log per share, per style, per day.
- **The Scoreboard** draws a divider at the day 3R targets began: *"Before this line: 2R targets. After: 3R targets."*
  The two are never averaged together.
- **The honest banner** uses each style's latest test verdict from its saved record, never hard-coded text.

## Door 3: Grow long-term

```
Momentum portfolio · beat the Nifty 2023–today (9.3% vs 8.7% a year; earlier years uncertain)
Your money: ₹ [  5,00,000 ]  →  hold the top N (₹ per share ≥ one share's price)
Next swap: last trading day of June 2027 (scores use prices to the end of May)
┌ Rank · Share · Why (6- and 12-month strength) · Buy ₹ / Qty ┐
└──────────────────────────────────────────────────────────────┘
Mentor: how momentum works, why these, what to expect (it can lag badly for months).
```

- **Top N from your capital:** N is the largest number (at most 30) for which equal money per share still buys at least
  one share of every pick. If that's below 10, the page says the portfolio will be less spread out.
- **All from existing code:** the scores, ranks and rebalance dates (the momentum rules and `score_cutoff`), the verdict
  text (the saved test record), and the paper momentum book, shown as "your paper portfolio" if it exists.

## More

Today's features, unchanged, behind one page:
- the research lab (Practice tests, the Scoreboard, experiments, the picker test, the rules search, the course ideas,
  the options tests, the intraday history, the 10-year tests)
- the journal
- IPOs
- find investments (funds, ETFs, bonds, schemes, REITs)
- the track record
- holdings tools
- clearing history

Failed strategies live here only.

## Approaches considered

- (a) Three door cards on today's home page, with the old dialogs behind "More": the smallest change, but the single
  long page keeps growing back.
- (b) Real pages with Streamlit navigation, built door by door (**chosen**): the cleanest structure and the recommended
  pattern. Each door stays one screen.
- (c) A separate new mentor app beside the current one: leaves today's app untouched, but means two apps to maintain
  and duplicated logic.

## Constraints

- Today's background loops (the practice checker, auto-reading) and jobs keep working, whichever page is open.
- Tests never touch the real databases or the network (the existing conftest rules).
- The 1:3 change affects **new** plans only. Saved plans and their results are never rewritten.
- Each door ships with AppTest tests and a live check before the next door starts.

## Known limits (shown where they apply)

- Intraday and swing methods lost money in testing. Door 2 is for learning how a plan is built, on paper.
- Momentum's earlier years are marked uncertain (missing prices for old members).
- Prices are from Yahoo and a few minutes late; the card shows their time.
- This is research, not advice: I am not a licensed advisor.

## Decisions from the builder check (my calls, marked so you can check them)

1. **3R applies to new practice plans only; every test keeps 2R.**
   - `intraday.RR` and `swing_setups.RR` stay 2.0, because the replay, the research tests and the backtests read them,
     and changing them would silently change every saved verdict.
   - A new setting, `config.PRACTICE_RR = 3.0`, goes into each new plan as `plan["rr"]`. The replay uses the plan's
     `rr` when it has one.
2. **The card shows the plan; settling uses the real fill.**
   - The card shows the planned entry, stop, target and quantity.
   - The checker settles exactly as today: the fill price plus 0.05% slippage, the stop at least 0.5% away, and the
     target recomputed from the fill at the plan's `rr`.
   - The card says so in one line: *"Results use the real fill price, which can differ slightly from the plan."*
3. **Intraday cards show only plans whose numbers exist before the open.**
   - Those are yesterday's high break, NR7 and the pivot bounce. The example above is illustrative; the real first
     card will usually be yesterday's high break.
   - Opening-range, gap-and-go and VWAP plans are listed below as "waiting for 09:30 / 10:00". The opening range is
     09:15–09:30, the 15 minutes before 09:30.
4. **"Log paper trade" marks an existing plan; it creates no second copy.**
   - Each morning's practice plans are already saved for every strategy. Logging sets `plan["logged"] = true` with the
     time, before the lock, so the Scoreboard can show "your logged trades" separately.
   - If today isn't planned yet, Door 2 runs the normal morning planning first.
5. **Swing on Door 2 means the swing setups** (stop, target, 1% risk), which matches the trade you described: buy for
   the next open, with the target and stop decided in advance.
   - Logging saves them into the existing swing paper trades (`paper.record`), which the daily paper settling already
     follows.
   - RSI(2) stays in the research lab. It has no target, so 1:3 doesn't apply to it.
6. **Swing logging window:** from 15:30 (when the day's setups exist) to 09:15 on the next trading day (holidays
   through `practice.next_session`).
7. **The Scoreboard groups by each plan's `rr`** (2R before, 3R after) instead of using a date. This is a display
   grouping; no verdict rule changes.
8. **Where the banners and figures come from:**
   - **Intraday:** the rules search's saved verdict ("nothing passed").
   - **Swing setups:** each setup's saved backtest result (`swing_stats`).
   - **Door 3:** the momentum figures are read from the saved 10-year test record, never typed in.
9. **Door 3's "top N from your money" is display-only.** It never changes the paper momentum book.
   - Ranks on both doors use **today's** scores, labelled "if the swap were today".
   - The real swap uses the rules' cutoff, at the end of May or November.
10. **The multipage move:**
    - The background starters (the checker, auto-reading, the model warm-up) stay in the entry script, so they run
      whichever page is open.
    - "More" keeps today's dialogs and Practice tabs as they are, because that's the smallest change.
    - The app tests move page by page as each door ships.
11. **Technicals:** the builder uses the existing snapshot and zone functions where they exist. A figure with no
    existing function is left off the card, not invented.
12. **The mentor's number check** (it rewrites once if it quotes a number not in the facts) covers all three doors' fact
    sheets. Door 2's "how these were worked out" lines, including charges and the net result, are computed by Python
    (`intraday.costs`) and added to the facts.

## Left to the builder (my calls)

- Exact card styling, colours and spacing, within the app's existing theme.
- Which existing functions each card calls, and small refactors to reuse them.
- Where "My holdings" sits: the sidebar or the top bar.
- The wording of the mentor's prompt, within the rule "explain only the card's numbers".
