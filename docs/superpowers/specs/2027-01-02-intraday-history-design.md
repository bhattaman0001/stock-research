# Load years of intraday history (Nifty and about 100 shares) into a separate bars.db — design

**Why:** every intraday test (the picker test, the rules search, the course ideas, the options estimated test) runs on
only the 61 days of 5-minute prices saved so far, because Yahoo gives just the last 60 days. Each check part of the
rules search was about 15 days, which is too few to tell a small real edge from luck. Two public GitHub repos hold years
of 1-minute bars. Loading them turns 61 days into years, so every existing test becomes far more trustworthy without
changing a single rule. It is research only; the app never places orders.

## The two sources (checked on 2027-01-02)

| | technovusin/nifty50-historical-data | aeron7/nifty-banknifty-intraday-data |
|---|---|---|
| What | Nifty 50 index, 1-minute | 1-minute: Nifty, Bank Nifty, India VIX and about 100 F&O shares, including some that later left (HDFC, Cairn, Infratel and others) |
| Period | Apr 2017 → today (updated daily) | shares about 2013/2017 → **Feb 2023** (no longer updated) |
| Licence | MIT | unclear (the README says MIT, but there is no licence file) |
| Prices | index, nothing to adjust | **raw**, not adjusted for splits or bonuses |
| Known problems | source not named | messy folders with duplicates; timestamps mark the **end** of each minute; pre-open and after-hours rows; symbols use old names |

**Rules for both:**
- The data stays in `data/`, which is git-ignored. It is **never committed** and never shared.
- Only CSV/text data is read; nothing from the repos is run.
- The repos are never cloned (aeron7 is about 3 GB). Only the files needed are downloaded.
- **The download is asked for first:** before it starts, the build will say which files, from where, and their total
  size, and wait for your yes.

## What changes

1. **A new database file, `data/bars.db`,** kept apart from `research.db`, so years of bars neither bloat it nor slow
   its writers. It has:
   - one table, `bars (symbol, day, source, data)`, holding one row per share per day of **5-minute bars**, compressed
   - a table of import runs and checks
2. **Importing:**
   - 1-minute bars are turned into 5-minute bars, labelled at the bar's start like Yahoo's.
     - aeron7's end-of-minute stamps are shifted back one minute first.
     - Only 09:15–15:30 is kept.
     - Duplicate rows from overlapping folders are dropped.
   - **Old names are mapped to today's** with `reference/renames.csv`, extended where needed (for example `TATAGLOBAL` →
     `TATACONSUM`). A share that left the index keeps its own name.
   - **Splits and bonuses:**
     - the existing `market_data.ADJUSTMENTS` list is applied
     - a break it doesn't cover is found by comparing each day's close with Yahoo's adjusted daily close
     - a new break is reported, not guessed
   - The existing glitch filter runs on the result.
3. **Checking, before any test uses the data:**
   - Per share per day, the day's open, high, low and close made from the 5-minute bars must match the daily prices we
     already hold (Yahoo, adjusted) within 1%. Days that fail are **left out and counted**, never silently kept.
   - The Nifty from technovusin is checked the same way against `^NSEI`, and against our own saved 5-minute Nifty bars
     on the days both have.
   - The import report shows the checks: shares, days, bars per day, days left out and why.
4. **Reading:**
   - `intraday.load_5m(symbol)` returns the saved history from `bars.db` joined with the app's own daily-saved bars.
   - Where both have a day, **the app's own saved day wins.**
   - Nothing else changes for the live practice.
5. **Which shares count on each day (no survivorship bias):**
   - With years of data, "today's Nifty 100" would be the same bias we removed from momentum.
   - For days from the history, the tests use **the shares that had bars that day**. aeron7 only holds F&O shares, so this
     is the F&O list of that time, including shares that later left.
   - For the app's own saved days, the list stays as it is.
6. **Re-running the tests** (no rule changes), each showing which days it used:
   - the options estimated test, on about 10 years of Nifty
   - the picker test, the rules search and the course ideas, on years of share bars
   - The rules search keeps its fixed list and its three parts in day order. With years of data, each part is now
     hundreds of days.

## The gap, stated plainly

For shares, aeron7 ends in Feb 2023 and our own saved bars start in Oct 2026, so about 3½ years are missing in between.
The tests run on all the days that exist; a missing stretch is simply missing, never filled in. The page shows the
periods used.

## In two stages

1. **Nifty first (the quick win):** load technovusin's data and rerun the options estimated test on about 10 years. It
   is small (28 MB), MIT-licensed and kept up to date.
2. **Shares second:** load aeron7's data for the F&O shares, then rerun the picker test, the rules search and the course
   ideas.

## Approaches considered

- (a) Import both repos into a separate `bars.db`, with 5-minute bars, checks against our daily prices, and the app's
  own days winning (**chosen**).
- (b) Keep 1-minute bars too: 5× the size. No test uses 1-minute bars, and 1-minute scalping isn't realistic with our
  costs and delayed prices. They can be added later if a test needs them.
- (c) Move the existing `bars_5m` out of `research.db` as well: cleaner, but it risks the live daily saving for no test
  gain now. It can be done later in its own change.
- (d) Buy paid intraday data: the most complete, with no gap, but it costs money. Worth it only if these tests show
  something promising.

## Known limits (shown on the page)

- The sources don't name where their data comes from. Our checks against Yahoo's daily prices catch most errors, but not
  all of them.
- There are no shares' bars from Mar 2023 to Sep 2026.
- aeron7 covers F&O shares only, not every Nifty 100 share.
- The licences are unclear or not commercial, so this is personal research only and never redistributed.
- This is research, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- The compression format.
- The exact rename additions.
- How aeron7's folders are walked.
- The import page's layout.
