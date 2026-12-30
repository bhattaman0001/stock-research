"""Swing setups: indicators, the four rules, trade simulation and statistics."""

from datetime import date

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




# ---------------------------------------------------------------- the four setups













# ---------------------------------------------------------------- trades

def _trade_frame(path, atr_rows=20):
    """atr_rows flat days (ATR = 2) then the path given as (open, high, low, close) rows."""
    flat = [(100.0, 101.0, 99.0, 100.0)] * atr_rows
    rows = flat + path
    idx = pd.bdate_range("2023-01-02", periods=len(rows))
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)
    df["volume"] = 1.0
    return swing.indicators(df)


def _signal_on(df, i):
    s = pd.Series(False, index=df.index)
    s.iloc[i] = True
    return s
















# ---------------------------------------------------------------- statistics

def _trades(year, rets):
    return [{"signal_date": date(year, 3, 1), "entry_date": date(year, 3, 2), "exit_date": date(year, 3, 10), "ret": r, "days": 6} for r in rets]


def _nifty(change):
    idx = pd.to_datetime(["2016-03-01", "2016-03-10", "2023-03-01", "2023-03-10"])
    return pd.Series([100.0, 100.0 * (1 + change), 100.0, 100.0 * (1 + change)], index=idx)


def test_stats_split_periods_and_hide_small_samples():
    s = swing.stats(_trades(2016, [0.02] * 40) + _trades(2023, [0.03] * 35 + [-0.01] * 5), _nifty(0.0))
    old, new = s["periods"]["2016–2022"], s["periods"]["2023–today"]
    assert old["n"] == 40 and new["n"] == 40 and new["win"] == pytest.approx(35 / 40) and new["median"] == pytest.approx(0.03)
    assert s["shown"] and s["edge"]
    assert not swing.stats(_trades(2016, [0.02] * 40) + _trades(2023, [0.03] * 10), _nifty(0.0))["shown"]


def test_no_edge_when_recent_median_not_above_nifty():
    s = swing.stats(_trades(2016, [0.02] * 40) + _trades(2023, [0.01] * 40), _nifty(0.02))
    assert s["periods"]["2023–today"]["nifty_median"] == pytest.approx(0.02) and not s["edge"]


def test_no_edge_without_a_nifty_benchmark():
    s = swing.stats(_trades(2016, [0.02] * 40) + _trades(2023, [0.03] * 40), pd.Series(dtype=float))
    assert s["shown"] and not s["edge"]


# ---------------------------------------------------------------- Plan 8: plans, filters, holds



def _ind_rows(rows, atr=2.0):
    idx = pd.bdate_range("2023-01-02", periods=len(rows))
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)
    df["volume"] = 1.0
    ind = swing.indicators(df)
    ind["atr"] = atr
    return ind




















def test_stats_judge_the_edge_on_the_average_trade():
    from datetime import date
    import pandas as pd
    idx = pd.bdate_range("2015-01-01", "2026-12-31")
    nifty = pd.Series(100.0, index=idx)
    mk = lambda y, r: {"signal_date": date(y, 3, 2), "entry_date": date(y, 3, 3), "exit_date": date(y, 3, 10), "ret": r, "days": 5}
    trades = [mk(2018, r) for r in [-0.01] * 30 + [0.03] * 30] + [mk(2024, r) for r in [-0.01] * 20 + [0.03] * 15]
    s = swing.stats(trades, nifty)
    recent = s["periods"]["2023–today"]
    assert recent["median"] < 0 < recent["mean"] and recent["nifty_mean"] == 0
    assert s["edge"] is True                                                           # wins 43% of the time but makes money on average
