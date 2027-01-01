# Plan 16: Buying Nifty options (calls up, puts down), estimated test then live paper — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:**
- Test buying one lot of at-the-money Nifty calls or puts on the app's intraday signals, first with estimated option prices.
- Then, only if that passes, paper-trade it live with real NSE option prices in a separate ₹1 lakh account.

**Architecture:**
- A new module, `stock_research/options.py`, holds:
  - the settings block
  - option maths (strike, expiry, Black–Scholes price, charges)
  - the estimated test
  - the NSE option-chain reader with a saved price history
  - the live paper plans
- Signals come from `intraday.plans(..., shorts=True)` run on the Nifty index (`^NSEI`). A long signal means buy a call; a short
  signal means buy a put.
- The daily 5-minute collector also saves `^NSEI`.
- `practice_view` gets a "Nifty options" section.

**Tech Stack:** Python 3 (`math.erf` for the normal curve, no new dependency), pandas, requests (already installed), SQLite,
Streamlit 1.68 AppTest, pytest.

**Spec:** `docs/superpowers/specs/2027-01-01-nifty-options-buying-design.md`

## Global Constraints

- **Only buying.** No selling or writing of options, 1 lot, closed the same day by 15:15. The app never places orders.
- **Settings block** (`options.SETTINGS`), each value with its source. LOT and EXPIRY_WEEKDAY are confirmed from the current NSE
  circular during Task 1.
  - `LOT` (Nifty lot size)
  - `STRIKE_STEP = 50`
  - `EXPIRY_WEEKDAY`
  - `MIN_DAYS_LEFT = 2`
  - `RATE = 0.065` (risk-free rate)
  - `BID_ASK = 0.01` (premium cost each side, estimated test only)
  - `ACCOUNT = 100_000`
  - `MAX_PREMIUM = 15_000` (per lot)
  - `MAX_TRADES = 2` (per day)
  - charges: brokerage ₹20 per order, STT 0.1% of the sale premium, NSE option exchange fee, SEBI fee, stamp duty on the buy,
    GST 18% on brokerage and fees
- **Signals:** the intraday strategies except VWAP, with the volume filter off. Trend rule: calls only if the Nifty's last close
  is above its 50-day EMA, puts only if below (Nifty only; the share and Nifty are the same here). Exit on the Nifty's stop,
  2R target, or 15:15.
- **Estimated test:**
  - Black–Scholes with volatility = India VIX ÷ 100 at the previous close (`^INDIAVIX`, saved daily).
  - Time to expiry in trading minutes ÷ (252 × 375).
  - Judged in two halves with `practice._judge(run, None)`: at least 30 trades, average R above zero in both halves.
  - R = P&L ÷ premium paid.
  - Labelled "estimated, not real option prices".
- **Live trading starts only if the estimated test passed.** Otherwise the section shows the result and makes no plans.
- Tests are run on their own, never piped into a commit chain.

## Review Focus

1. **Expiry week:** an option with 1 trading day left is never chosen; the next weekly expiry is used instead.
2. **A day NSE's chain cannot be read:** the plan waits and says "no live price", and never fills at a made-up price.
3. **Premium above ₹15,000 per lot:** the trade is skipped with a reason, not sized down.
4. **A third signal in a day:** it is ignored (at most 2 trades).
5. **The estimated price at entry equals the price at exit when nothing moves:** only time decay and costs lose money; no
   rounding gain.

---

### Task 1: Settings and option maths

**Files:**
- Create: `stock-research/stock_research/options.py`
- Test: `stock-research/tests/test_options.py`

**Interfaces:**
- Produces:
  - `SETTINGS: dict`
  - `atm_strike(level: float) -> int`
  - `expiry_for(day: date) -> date`: the nearest expiry weekday with at least MIN_DAYS_LEFT trading days left, counting the
    expiry day
  - `bs_price(spot, strike, years, vol, kind: "call" | "put", rate=SETTINGS["RATE"]) -> float`
  - `charges(buy_value: float, sell_value: float) -> float`

- [ ] **Step 1: Write the failing tests:**
  - `atm_strike(24013) == 24000` and `atm_strike(24026) == 24050`.
  - `expiry_for` on the expiry weekday itself and on the day before it gives the **following** week's expiry; two days before
    gives this week's.
  - Black–Scholes matches a textbook value: spot 100, strike 100, 1 year, 20% volatility, 5% rate gives a call of about 10.45
    and a put of about 5.57. Put–call parity holds.
  - A call is worth more when spot rises; a put is worth more when spot falls.
  - The price falls as time to expiry shrinks (time decay).
  - `charges` has STT only on the sale, and is above zero with brokerage.
- [ ] **Step 2: Run** `tests/test_options.py`. Expected: FAIL (no module).
- [ ] **Step 3: Confirm LOT and EXPIRY_WEEKDAY** from NSE's current circular (save its URL in SETTINGS). Then implement, using
  `math.erf` for the normal CDF.
- [ ] **Step 4: Run** the file, then the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Options: settings, strike, expiry, Black-Scholes, charges"`.

### Task 2: Save the Nifty's 5-minute bars too

**Files:**
- Modify: `stock-research/stock_research/intraday.py` (Yahoo ticker via `config.yahoo_ticker`, so `^NSEI` is not turned into
  `^NSEI.NS`), `stock-research/stock_research/practice.py` (the collector also saves `^NSEI`)
- Test: `tests/test_intraday.py`, `tests/test_practice.py`

- [ ] **Step 1: Write the failing tests:**
  - `intraday.yahoo_5m` asks Yahoo for `^NSEI`, and for `RELIANCE.NS` for a share (monkeypatched yfinance).
  - `practice.collect_5m` saves `^NSEI` alongside the Nifty 100.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Save the Nifty index's 5-minute bars daily"`.

### Task 3: Estimated test

**Files:**
- Modify: `stock-research/stock_research/options.py`
- Test: `stock-research/tests/test_options.py`

**Interfaces:**
- Produces:
  - `estimate_trade(signal: dict, day: date, vix: float, spot_in: float, spot_out: float, t_in: str, t_out: str) -> dict`.
    Returns `{kind, strike, expiry, premium_in, premium_out, lots, cost, pnl, r}`, or `{"skipped": reason}` when the premium is
    above MAX_PREMIUM.
  - `estimated_test(bars=None, daily=None, vix=None) -> dict`. Over every saved `^NSEI` day it returns
    `{"trades", "avg_r", "first", "second", "verdict", "days", "split_day", "skipped"}`, saves it as `options_estimated`, and is
    read back with `estimated_record()`.

- [ ] **Step 1: Write the failing tests:**
  - With no move between entry and exit, the P&L is negative (time decay + bid–ask + charges) and never positive.
  - A strong move the right way gives R > 0; against gives R > −1 and < 0 (an option can't lose more than its premium).
  - A put is bought on a short signal.
  - Premium above the cap gives `skipped`.
  - At most 2 trades a day: a third signal on the same day is ignored.
  - The trend rule blocks calls on a downtrend day.
  - The verdict uses `practice._judge`.
  - The result is saved and read back.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.** For each saved day:
  - Build the plans from the Nifty's daily prices before that day with `intraday.plans("^NSEI", prior, capital, shorts=True)`,
    dropping the `vwap`, `vwap_s` and `no_setup` plans.
  - Apply the trend rule.
  - `intraday.replay` each plan in time order (first entry first), up to 2 trades a day.
  - Price the option at the entry and exit bars.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Options: estimated test on saved Nifty bars, judged in two halves"`.

### Task 4: Live option prices from NSE, saved

**Files:**
- Modify: `stock-research/stock_research/options.py`
- Test: `stock-research/tests/test_options.py`

**Interfaces:**
- Produces:
  - `fetch_chain(get=None) -> dict`: reads NSE's public option chain for NIFTY with a browser-like session (visit the homepage
    for cookies first). It returns `{"time", "spot", "rows": [{expiry, strike, call_ltp, put_ltp}]}`, or raises on failure.
  - `live_price(expiry, strike, kind, get=None) -> float | None`: returns None on any failure, never a guess. Every successful
    read is saved to `option_prices (time, expiry, strike, kind, price)`.
- Tests use a saved fixture of the chain's JSON shape. There are no network calls in tests: `conftest` blocks `fetch_chain`, as
  it already does for other downloads.

- [ ] **Step 1: Write the failing tests:**
  - A price is read from the fixture.
  - A missing strike gives None.
  - A raising fetch gives None.
  - Every read is saved once.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Options: read and save live NSE option prices"`.

### Task 5: Live paper practice (only after a passing estimated test)

**Files:**
- Modify: `stock-research/stock_research/options.py`, `stock-research/stock_research/practice.py` (the checker calls
  `options.tick(now)`; `conftest` blocks it)
- Test: `stock-research/tests/test_options.py`

**Interfaces:**
- Produces:
  - tables `option_plans` and `option_trades`
  - `plan_day(day, now)`: locks the day's Nifty signals (trend-filtered) if the estimated verdict is "passed"; otherwise returns
    `{"off": reason}`
  - `tick(now, bars_fn=None, price_fn=None)`: during market hours, replays the Nifty bars for each plan. On entry it buys at
    `live_price` (and waits if None); on the stop, target or 15:15 it sells at `live_price` (if None, it retries each tick and
    shows "no live price"). It enforces MAX_TRADES and MAX_PREMIUM.
  - `account() -> dict` with start ₹1 lakh, realised profit, open trades and R per trade
  - `scoreboard() -> dict` in the `practice._judge` shape after 30 trades
- The **Plan a trade** button also calls `options.plan_day` for the same session.

- [ ] **Step 1: Write the failing tests:**
  - With no passing estimate, nothing is planned and a reason is given.
  - With a passing estimate:
    - an up signal buys a call at the live price
    - the stop sells it at the live price
    - R is P&L ÷ premium
  - A missing live price waits and never fills.
  - The third signal is ignored.
  - A premium over ₹15,000 is skipped.
  - Everything is closed by 15:15.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Options: live paper practice with real NSE prices"`.

### Task 6: Practice page section

**Files:**
- Modify: `stock-research/stock_research/practice_view.py`, `stock-research/README.md`
- Test: `stock-research/tests/test_practice_view.py`

- [ ] **Step 1: Write the failing AppTest tests:**
  - A "Nifty options" tab or section shows:
    - the estimated test with "estimated, not real option prices" and its verdict
    - a "Run the estimated test" button (key `options_test`)
    - when live practice is off, why
    - when on: today's plans (call or put, strike, expiry, premium, status) and the live scoreboard
  - The caption says "only buying", "most a trade can lose is the premium", "9 in 10" and "not a licensed advisor".
  - Empty cells are blank.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement**, and add a README line.
- [ ] **Step 4: Run** the view tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Practice page: Nifty options section"`.

### Final checks (no code)

- Run the estimated test on the saved Nifty days. Show you the result before merging. No setting changes after seeing it.
- Check the option-chain reader once live, during market hours, when you next have the app open.
- Run a fresh Workflow review, with Critical/Important findings fixed test-first.
- Restart the app deliberately after the merge.
