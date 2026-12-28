"""Swing setups: indicators, the four rules, trade simulation and statistics."""

from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from stock_research import swing


def _frame(closes, deliv=None, start="2020-01-01", spread=1.0):
    idx = pd.bdate_range(start, periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    df = pd.DataFrame({"open": c, "high": c + spread, "low": c - spread, "close": c, "volume": 1000.0}, index=idx)
    if deliv is not None:
        df["deliv_pct"] = deliv
    return df


# ---------------------------------------------------------------- indicators

def test_atr_and_rsi_match_wilder_on_known_series():
    df = swing.indicators(_frame([100.0] * 30, spread=1.0))
    assert df["atr"].iloc[-1] == pytest.approx(2.0)                 # high - low every day
    up = swing.indicators(_frame(list(range(100, 140))))
    assert up["rsi"].iloc[-1] == pytest.approx(100.0)               # only gains
    assert np.isnan(up["atr"].iloc[5])                              # not before 14 days


def test_setups_need_full_history():
    df = swing.indicators(_frame(list(range(100, 300)), deliv=50.0))   # 200 rows < 252
    assert not swing.SETUPS["breakout"](df).any() and not swing.SETUPS["pullback"](df).any()


# ---------------------------------------------------------------- the four setups

def test_breakout_needs_a_52_week_high_and_rising_delivery():
    closes = [100.0] * 260 + [120.0]
    deliv = [40.0] * 260 + [60.0]
    df = swing.indicators(_frame(closes, deliv))
    assert bool(swing.SETUPS["breakout"](df).iloc[-1]) is True
    low_deliv = swing.indicators(_frame(closes, [40.0] * 260 + [30.0]))
    assert bool(swing.SETUPS["breakout"](low_deliv).iloc[-1]) is False


def test_pullback_in_an_uptrend():
    closes = list(np.linspace(100, 200, 240)) + [200 - 4 * k for k in range(1, 8)]     # long rise, then a short drop
    df = swing.indicators(_frame(closes, spread=8.0))
    sig = swing.SETUPS["pullback"](df)
    last = df.iloc[-1]
    assert bool(sig.iloc[-1]) == bool(last.close > last.sma200 and (last.low <= last.sma20 or last.low <= last.sma50) and last.rsi < 40)
    assert sig.iloc[-1]
    assert not swing.SETUPS["pullback"](swing.indicators(_frame(list(np.linspace(200, 100, 260))))).any()   # a downtrend never


def test_delivery_surge_on_an_up_day():
    closes = [100.0] * 30 + [102.0]
    assert bool(swing.SETUPS["delivery_surge"](swing.indicators(_frame(closes, [30.0] * 30 + [50.0]))).iloc[-1]) is True
    assert bool(swing.SETUPS["delivery_surge"](swing.indicators(_frame([100.0] * 30 + [98.0], [30.0] * 30 + [50.0]))).iloc[-1]) is False


def test_delivery_setups_skip_missing_delivery():
    df = swing.indicators(_frame([100.0] * 30 + [102.0], [30.0] * 30 + [np.nan]))
    assert not swing.SETUPS["delivery_surge"](df).any()
    no_col = swing.indicators(_frame([100.0] * 300 + [130.0]))
    assert not swing.SETUPS["breakout"](no_col).any() and not swing.SETUPS["delivery_surge"](no_col).any()


def test_results_drift_on_a_strong_results_day():
    df = _frame([100.0] * 20 + [104.0])
    df.loc[df.index[-1], ["high", "low"]] = [104.5, 101.0]             # closed in the top third
    day = df.index[-1].date()
    assert bool(swing.SETUPS["results_drift"](swing.indicators(df), {day}).iloc[-1]) is True
    assert not swing.SETUPS["results_drift"](swing.indicators(df), set()).any()


def test_results_after_the_close_count_from_the_next_trading_day():
    days = pd.bdate_range("2026-11-02", periods=5)
    got = swing.public_days([datetime(2026, 11, 3, 17, 30), datetime(2026, 11, 4, 11, 0), datetime(2026, 11, 6, 19, 0)], days)
    assert got == {date(2026, 11, 4)}                               # 3rd after close -> 4th; 4th in market hours -> 4th; 6th (last day) -> none
