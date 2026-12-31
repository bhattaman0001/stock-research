# Plan 13: Tested swing strategies (momentum, RSI(2) pullback) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the two published strategies with their exact rules, test both once on 10 years of Nifty 200 prices with Indian
costs, show the results on the Swing page, switch daily practice's swing part to RSI(2), and run a 30-share momentum paper
portfolio.

**Architecture:** One new pure module, `stock_research/tested.py`, holds both strategies' rules, their 10-year tests and the
momentum paper portfolio. Results are saved in the existing `swing_stats` table under the keys `tested:rsi2` and
`tested:momentum`. `practice.py` swaps the six swing strategies for RSI(2) in new plans; old rows stay for the record.
`swing_view.py` gets a first tab, "Tested strategies".

**Tech Stack:** Python 3, pandas, numpy, SQLite through `storage.connect`, Streamlit 1.68 (AppTest), pytest.

**Spec:** `docs/superpowers/specs/2026-12-31-tested-swing-strategies-design.md`

## Global Constraints

- Rules are copied exactly and are never tuned. The test runs once, and no setting changes after seeing its results.
- Universe: Nifty 200 members (`scanner.members("nifty200")`). Benchmark: Nifty 50 (`market_data.load_prices("^NSEI")`).
- Costs: `technicals.charges_rupees` (delivery) plus slippage `paper.SLIPPAGE = 0.0005` on each side, inside fill prices.
- Periods: `swing.stats` periods, 2016–2022 and 2023–today (`swing.SPLIT_YEAR = 2022`).
- Momentum: 6-month (126 days) and 12-month (252 days) return, each divided by 1-year annualised volatility (std of daily
  returns over 252 days × √252); z-scores capped at ±3; score = mean of the two; top 30; equal weight; rebalance on the first
  trading day of June and December; no stop and no target. Needs at least 252 days of prices.
- RSI(2): close > 200-day SMA and Wilder RSI(2) < 5 → buy at that close; sell at the close of the first day that closes above
  the 5-day SMA; no stop and no target; record the worst drop while held; size 10% of the practice account (₹10,000 of ₹1 lakh).
  Needs at least 200 days of prices.
- The page states: equal weight instead of free-float weight; today's members only (survivorship bias, results look better);
  momentum can crash in sharp rebounds; RSI(2) has no stop; results before tax; "This is research, not advice: I am not a licensed
  advisor."
- The app never places orders. No Dhan token. `data/` and `secrets.toml` are never committed.
- Tests: `cd stock-research && .venv/bin/python -m pytest -q` stays green (853 before this plan).

## Review Focus

1. A share priced above ₹10,000 (MRF, PAGEIND): 10% of ₹1 lakh buys 0 shares; expected: no trade, shown as "too dear", no crash.
2. A share with fewer than 252 (momentum) or 200 (RSI(2)) days of prices: expected: left out of that strategy, not an error.
3. An RSI(2) trade still open when the data ends: expected: left out of the 10-year record, kept open in practice.
4. The first rebalance day is a holiday (1 June on a Sunday): expected: the first trading day on or after 1 June / 1 December.
5. Clicking Plan a trade twice, or the same RSI(2) share firing on two days in a row: expected: one open practice trade per share,
   no duplicate.

---

### Task 1: RSI(2) rules and their 10-year trades

**Files:**
- Create: `stock-research/stock_research/tested.py`
- Test: `stock-research/tests/test_tested.py`

**Interfaces:**
- Produces: `rsi2(close: pd.Series) -> pd.Series` (Wilder RSI with n=2, via `technicals.rsi(close, 2)`);
  `rsi2_signals(df: pd.DataFrame) -> pd.Series[bool]` (close > SMA200 and RSI(2) < 5; False where SMA200 is NaN);
  `rsi2_trades(df: pd.DataFrame, capital: float = 100_000.0) -> list[dict]` in `swing.stats`'s row shape
  (`signal_date, entry_date, exit_date, entry, exit, days, ret`) plus `worst` (lowest close while held ÷ entry − 1, ≤ 0).
  Constants `RSI2_ENTRY = 5`, `RSI2_SHARE = 0.10`, `RSI2_MIN_DAYS = 200`.

- [ ] **Step 1: Write the failing tests**

```python
def test_rsi2_fires_only_above_the_200_day_average_after_a_sharp_fall():
    up = _prices([100 + i * 0.5 for i in range(220)] + [205, 200, 195])        # long rise, three-day fall
    assert tested.rsi2_signals(up).iloc[-1]
    down = _prices([300 - i * 0.5 for i in range(220)] + [185, 180, 175])     # same fall below the 200-day average
    assert not tested.rsi2_signals(down).iloc[-1]

def test_rsi2_needs_200_days():
    assert not tested.rsi2_signals(_prices([100, 99, 98] * 30)).any()

def test_rsi2_buys_at_the_signal_close_and_sells_at_the_first_close_above_the_5_day_average():
    df = _prices([100 + i * 0.5 for i in range(220)] + [205, 200, 195, 197, 210])
    t = tested.rsi2_trades(df)[0]
    assert t["entry"] == pytest.approx(195 * (1 + paper.SLIPPAGE))
    assert t["exit"] == pytest.approx(210 * (1 - paper.SLIPPAGE)) and t["days"] == 2
    assert t["worst"] <= 0 and t["ret"] < (210 / 195 - 1)                     # costs and slippage taken off

def test_rsi2_trade_still_open_is_left_out():
    assert tested.rsi2_trades(_prices([100 + i * 0.5 for i in range(220)] + [205, 200, 195, 190])) == []

def test_rsi2_one_trade_at_a_time_per_share():
    df = _prices([100 + i * 0.5 for i in range(220)] + [205, 200, 195, 190, 185, 230])
    assert len(tested.rsi2_trades(df)) == 1                                   # later signals while held are ignored

def test_rsi2_share_dearer_than_a_tenth_of_the_account_is_skipped():
    df = _prices([20_000 + i * 50 for i in range(220)] + [30_000, 29_000, 28_000, 31_000])
    assert tested.rsi2_trades(df, capital=100_000) == []
```

`_prices(closes)` in the test file builds a business-day frame with open = high = low = close and volume 1e6. Before writing
the first assertion, run `tested.rsi2` on each path and confirm the signal really fires where the test claims; adjust the
numbers in the path (not the rule) if it does not.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_tested.py -q` — Expected: FAIL, `ModuleNotFoundError: stock_research.tested`.

- [ ] **Step 3: Implement** the three functions. `rsi2_trades` walks the signals like `swing_setups.trades` (one at a time,
  `free_from` after the exit). Fill = signal close × (1 + SLIPPAGE); exit = the first later day whose close > SMA5, at close ×
  (1 − SLIPPAGE); qty = `int(capital * RSI2_SHARE // fill)`, skip when 0; `ret = (exit − fill)/fill − charges_rupees(q*fill,
  q*exit)/(q*fill)`; `days` = trading days from entry to exit.

- [ ] **Step 4: Run** the same command — Expected: PASS. Then the full suite — Expected: 859 passed.

- [ ] **Step 5: Commit** `git add stock_research/tested.py tests/test_tested.py && git commit -m "Tested strategies: RSI(2) pullback rules and trades"`

### Task 2: Momentum score, rebalance days and the 10-year portfolio

**Files:**
- Modify: `stock-research/stock_research/tested.py`
- Test: `stock-research/tests/test_tested.py`

**Interfaces:**
- Produces: `momentum_scores(frames: dict[str, pd.DataFrame], asof: pd.Timestamp) -> pd.Series` (score per symbol from closes
  strictly before `asof`; shares with < 252 prior days left out; highest first);
  `rebalance_days(index: pd.DatetimeIndex) -> list[pd.Timestamp]` (first trading day on or after 1 June and 1 December, once each
  half-year); `momentum_backtest(frames, nifty: pd.Series, capital: float = 100_000.0) -> dict` returning
  `{"periods": {"2016–2022": {...}, "2023–today": {...}}, "passed": bool, "value": pd.Series}` where each period holds `ret`
  (portfolio return), `nifty` (Nifty return, same days), `cagr`, `nifty_cagr`, `worst` (largest fall from a peak).
  Constants `MOM_TOP = 30`, `MOM_Z_CAP = 3.0`, `MOM_MIN_DAYS = 252`.

- [ ] **Step 1: Write the failing tests**

```python
def test_momentum_prefers_a_steady_riser_over_a_wild_one_with_the_same_gain():
    steady, wild = _trend(0.001, vol=0.002), _trend(0.001, vol=0.03)
    s = tested.momentum_scores({"STEADY": steady, "WILD": wild, "FLAT": _trend(0.0, vol=0.01)}, steady.index[-1])
    assert list(s.index[:2]) == ["STEADY", "WILD"] and s.index[-1] == "FLAT"

def test_momentum_z_scores_are_capped_at_3():
    frames = {f"S{i}": _trend(0.0, vol=0.01, seed=i) for i in range(40)} | {"ROCKET": _trend(0.02, vol=0.01)}
    assert tested.momentum_scores(frames, frames["ROCKET"].index[-1]).max() <= 3.0

def test_momentum_leaves_out_shares_with_under_a_year_of_prices():
    young = _trend(0.002, vol=0.01).iloc[-100:]
    assert "YOUNG" not in tested.momentum_scores({"OLD": _trend(0.001, vol=0.01), "YOUNG": young}, young.index[-1]).index

def test_rebalance_on_the_first_trading_day_of_june_and_december():
    days = tested.rebalance_days(pd.bdate_range("2019-01-01", "2020-12-31"))
    assert [d.date().isoformat() for d in days] == ["2019-06-03", "2019-12-02", "2020-06-01", "2020-12-01"]

def test_momentum_backtest_holds_30_and_compares_with_the_nifty():
    frames = {f"S{i}": _trend(0.0005 * (i % 7), vol=0.01, seed=i, start="2016-12-26") for i in range(45)}
    nifty = _trend(0.0003, vol=0.008, start="2016-12-26")["close"]
    r = tested.momentum_backtest(frames, nifty)
    assert set(r["periods"]) == {"2016–2022", "2023–today"} and r["value"].iloc[0] == pytest.approx(100_000, rel=0.01)
    assert r["passed"] == all(p["ret"] > p["nifty"] for p in r["periods"].values())
```

`_trend(drift, vol, seed=0, start="2018-01-01", n=None)` builds daily closes with that daily drift and noise up to 2026-12-30.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_tested.py -q` — Expected: the five new tests FAIL with `AttributeError`.

- [ ] **Step 3: Implement.** Score on `asof`: for each share with ≥ 252 closes before `asof`, `r6 = c[-1]/c[-127] − 1`,
  `r12 = c[-1]/c[-253] − 1`, `vol = c.pct_change()[-252:].std() * √252`; z = (x − mean)/std across shares, clipped ±3; score =
  mean of the two z's. Backtest: at each rebalance day pick the top 30 by score before that day, sell leavers at that day's close
  × (1 − SLIPPAGE) less charges, split the freed cash equally across new entries bought at close × (1 + SLIPPAGE) less charges;
  the first rebalance invests `capital` equally in 30. Kept shares are not resized (the spec: "keep the rest"). Value each day =
  cash + Σ qty × close (last known close for a share with a gap). Periods split on `SPLIT_YEAR`; `passed` = portfolio return
  above the Nifty's in both.

- [ ] **Step 4: Run** the file — Expected: PASS. Full suite — Expected: 864 passed.

- [ ] **Step 5: Commit** `git commit -am "Tested strategies: momentum score, rebalance days and 10-year portfolio"` (add the test file).

### Task 3: Run the 10-year test and save it

**Files:**
- Modify: `stock-research/stock_research/tested.py`, `stock-research/stock_research/swing_jobs.py`
- Test: `stock-research/tests/test_tested.py`

**Interfaces:**
- Consumes: Tasks 1–2; `swing.stats(trades, nifty)`; `swing_jobs._connect`, `swing_jobs._start`.
- Produces: `run_test(frames: dict | None = None, nifty: pd.Series | None = None) -> dict` saving two rows in `swing_stats`:
  `tested:rsi2` = `swing.stats(...)` plus `passed` (mean > 0 and mean > nifty_mean in both periods) and `worst` (lowest `worst`
  of any trade); `tested:momentum` = the backtest dict without `value`, plus `value` as `{iso_day: value}` sampled monthly.
  `record() -> dict` returns `{"rsi2": ..., "momentum": ...}` from the saved rows (`{}` when not run).
  `swing_jobs.tested_start() -> bool` runs `run_test` in the background job.
  With `frames=None`, it loads Nifty 200 members' prices with `market_data.load_prices`, updating each first with `update_prices`.

- [ ] **Step 1: Write the failing tests**

```python
def test_run_test_saves_both_records_and_reads_them_back():
    frames = {f"S{i}": _trend(0.0005 * (i % 7), vol=0.01, seed=i, start="2016-12-26") for i in range(35)}
    tested.run_test(frames, _trend(0.0003, vol=0.008, start="2016-12-26")["close"])
    rec = tested.record()
    assert set(rec) == {"rsi2", "momentum"} and "passed" in rec["rsi2"] and "passed" in rec["momentum"]
    assert set(rec["rsi2"]["periods"]) == {"2016–2022", "2023–today"}

def test_rsi2_fails_when_its_average_trade_is_not_positive_in_both_periods():
    assert not tested._rsi2_passed({"periods": {"2016–2022": {"mean": 0.004, "nifty_mean": 0.001},
                                                "2023–today": {"mean": -0.001, "nifty_mean": 0.001}}})
```

- [ ] **Step 2: Run** — Expected: FAIL (`run_test` missing).
- [ ] **Step 3: Implement** `run_test`, `_rsi2_passed`, `record`, `swing_jobs.tested_start` (one line on `_start("tested", ...)`).
- [ ] **Step 4: Run** the file and the full suite — Expected: PASS, 866 passed.
- [ ] **Step 5: Commit** `"Tested strategies: run the 10-year test once and save it"`.

### Task 4: Daily practice swing part uses RSI(2)

**Files:**
- Modify: `stock-research/stock_research/practice.py`, `stock-research/stock_research/practice_view.py`
- Test: `stock-research/tests/test_practice.py`, `stock-research/tests/test_practice_view.py`

**Interfaces:**
- Consumes: `tested.rsi2_signals`, `tested.RSI2_SHARE`.
- Produces: `practice.rsi2_pick(frames: dict[str, pd.DataFrame]) -> list[str]` (every Nifty 200 share whose last row fires);
  `plan_day(..., swing_syms)` now writes one `("swing", sym, "rsi2", plan)` row per share with plan
  `{"entry_ref": close, "signal_day": iso, "quantity": int(capital*0.10 // (close*(1+SLIPPAGE))), "capital": capital}`;
  `_swing` for strategy `"rsi2"`: entry = signal close × (1 + SLIPPAGE) from the start (status `open`), exit at the first later
  close above SMA5 (status `"rule_exit"`), R = pnl ÷ (1% of capital). `STATUS["rule_exit"] = "Sold: closed above its 5-day
  average"`; `STATUS["too_dear"] = "Too dear for 10% of the account"`. `practice.strategy_name(kind, key) -> str` gives the
  display name for intraday keys, the six old swing keys and `"rsi2"` ("RSI(2) pullback"); `practice_view` uses it everywhere it
  now indexes `intraday.NAMES`/`ss.NAMES`.

- [ ] **Step 1: Write the failing tests**

```python
def test_rsi2_practice_plan_buys_at_the_signal_close_and_sells_above_the_5_day_average():
    ...  # plan_day with one firing share on Thu; settle on Mon with a daily frame whose Fri close is above SMA5
    assert p["strategy"] == "rsi2" and res["status"] == "rule_exit" and res["entry"] == pytest.approx(close * (1 + paper.SLIPPAGE))
    assert res["r"] == pytest.approx(res["pnl"] / 1_000)

def test_rsi2_practice_skips_a_share_dearer_than_a_tenth_of_the_account():
    ...  # close 12,000 with capital 1 lakh
    assert status == "too_dear" and "too_dear" in practice.FINAL

def test_a_share_already_held_in_rsi2_practice_is_not_bought_again():
    ...  # fires two days in a row: the second day's plan has no row for it

def test_new_plans_have_no_old_swing_strategies_but_old_rows_still_show():
    assert {p["strategy"] for p in practice.plans(new_day) if p["kind"] == "swing"} <= {"rsi2"}
    assert practice.strategy_name("swing", "high52") == "52-week-high breakout"
```

and in `test_practice_view.py`: the Today tab shows "RSI(2) pullback" and the caption text "bought at the close the signal
fired" for a swing row.

- [ ] **Step 2: Run** both files — Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** `plan_today` loads `scanner.members("nifty200")` for the RSI(2) pick (the intraday pick keeps the
  Nifty 100 subset of the same frames), drops `swing_pick` and `swing_jobs.picks()` from planning, and passes the RSI(2) shares.
  Practice view captions: swing title "Swing: RSI(2) pullback, held until it closes above its 5-day average"; Entry caption
  for swing rows becomes "RSI(2) plans are bought at the close the signal fired".
- [ ] **Step 4: Run** both files and the full suite — Expected: PASS.
- [ ] **Step 5: Commit** `"Practice: swing part uses RSI(2) pullback signals"`.

### Task 5: Momentum paper portfolio

**Files:**
- Modify: `stock-research/stock_research/tested.py`
- Test: `stock-research/tests/test_tested.py`

**Interfaces:**
- Consumes: `momentum_scores`, `rebalance_days`.
- Produces: tables `momentum_book (symbol TEXT PRIMARY KEY, qty INTEGER, price REAL, day TEXT)` and
  `momentum_meta (id INTEGER PRIMARY KEY CHECK (id = 1), started TEXT, cash REAL, last_rebalance TEXT)` in the research db;
  `momentum_start(frames, now: datetime, capital: float = 100_000.0) -> dict` (refuses if started);
  `momentum_check(frames, now: datetime) -> dict` (rebalances when a June/December rebalance day has passed since
  `last_rebalance`, else does nothing); `momentum_status(frames, nifty) -> dict` with `holdings` (symbol, qty, buy price,
  last close, gain %), `value`, `cash`, `ret`, `nifty_ret` since `started`, `next_rebalance`.

- [ ] **Step 1: Write the failing tests**: start buys 30 equal shares from the top scores and leaves the remainder as cash;
  starting twice raises `ValueError`; a check before the next rebalance day changes nothing; a check after 1 June sells leavers,
  buys entrants, keeps stayers' quantities, and sets `last_rebalance`; status compares with the Nifty since the start day.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement**, reusing the Task 2 buy/sell step so the backtest and the paper portfolio trade the same way.
- [ ] **Step 4: Run** file and suite — Expected: PASS.
- [ ] **Step 5: Commit** `"Tested strategies: momentum paper portfolio"`.

### Task 6: Swing page "Tested strategies" tab

**Files:**
- Modify: `stock-research/stock_research/swing_view.py`, `stock-research/README.md`
- Test: `stock-research/tests/test_swing_view.py`

**Interfaces:**
- Consumes: `tested.record`, `swing_jobs.tested_start`, `tested.momentum_status`, `tested.momentum_start`,
  `tested.momentum_check`, `tested.rsi2_signals`.

- [ ] **Step 1: Write the failing AppTest tests**: the first tab is "Tested strategies"; with no saved record it shows a
  "Run the 10-year test" button; with a saved record it shows one row per strategy with both periods, the Nifty, worst drop and
  "Passed" / "Did not survive Indian costs"; the limits caption contains "not a licensed advisor" and "equal weight"; the
  Setups tab caption contains "our own exit rule, lost money in our 10-year test"; with no momentum portfolio it shows a "Start
  the momentum portfolio" button, and with one it shows 30 holdings and the return against the Nifty.
- [ ] **Step 2: Run** `tests/test_swing_view.py` — Expected: the new tests FAIL.
- [ ] **Step 3: Implement** `_tested_tab()` with a source line per strategy (Jegadeesh & Titman 1993 / NSE Nifty200 Momentum 30
  methodology; Connors & Alvarez, *Short Term Trading Strategies That Work*, 2008), the record table, today's RSI(2) signals, and
  the momentum portfolio (calls `momentum_check` when shown). Add a README line.
- [ ] **Step 4: Run** the view tests and the full suite — Expected: PASS.
- [ ] **Step 5: Commit** `"Swing page: Tested strategies tab"`.

### Final checks (no code)

- Run the real 10-year test once on a copy of `data/` and write down both strategies' period results and pass/fail in the
  ledger; show them to the user before merging. Do not change any rule after seeing them.
- Live-check the Swing page and Practice in the running app; clean any `query_log` / `decisions` test rows afterwards.
- Fresh multi-reviewer Workflow review of the branch; fix Critical/Important findings test-first.
