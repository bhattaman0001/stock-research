"""Market frame (Nifty trend, VIX) and equal-weight industry lines for the sector filter."""

import numpy as np
import pandas as pd

from stock_research import swing_market as sm


def _closes(values, start="2020-01-01"):
    idx = pd.bdate_range(start, periods=len(values))
    return pd.DataFrame({"close": np.asarray(values, dtype=float)}, index=idx)


def test_market_trend_needs_both_averages():
    up = _closes(np.linspace(100, 200, 260))
    f = sm.market_frame(up, pd.Series(15.0, index=up.index))
    assert bool(f["mkt_trend"].iloc[-1]) and not f["mkt_trend"].iloc[100]          # no 200-day average yet
    dip = _closes(list(np.linspace(100, 200, 250)) + [180] * 10)                     # below the 50-day, above the 200-day
    assert not sm.market_frame(dip, pd.Series(15.0, index=dip.index))["mkt_trend"].iloc[-1]


def test_vix_filter_at_20():
    n = _closes([100.0] * 5)
    f = sm.market_frame(n, pd.Series([19.9, 20.0, 25.0, np.nan, 12.0], index=n.index))
    assert f["vix_ok"].tolist() == [True, False, False, False, True]


def _prices(rets_by_symbol, n=80):
    out = {}
    for s, r in rets_by_symbol.items():
        out[s] = _closes(100 * np.cumprod(np.r_[1.0, np.full(n - 1, 1 + r)]))
    return out


def test_sector_line_leaves_the_share_out():
    prices = _prices({"A": 0.01, "B": 0.0, "C": 0.0, "D": 0.0})                   # A rises; its peers are flat
    ind = {s: "Banks" for s in prices}
    lines = sm.industry_lines(prices, ind)
    nifty = _closes([100.0] * 80)["close"]
    assert not sm.sector_strength("A", "Banks", lines, prices["A"], nifty).iloc[-1]   # peers flat = not stronger than a flat Nifty
    assert sm.sector_strength("B", "Banks", lines, prices["B"], nifty).iloc[-1]       # B's peers include A


def test_sector_strength_false_with_fewer_than_three_peers():
    prices = _prices({"A": 0.0, "B": 0.01, "C": 0.01})
    lines = sm.industry_lines(prices, {s: "Tiny" for s in prices})
    assert not sm.sector_strength("A", "Tiny", lines, prices["A"], _closes([100.0] * 80)["close"]).any()


def test_sector_strength_uses_only_past_closes():
    prices = _prices({"A": 0.0, "B": 0.01, "C": 0.01, "D": 0.01})
    ind = {s: "X" for s in prices}
    nifty = _closes([100.0] * 80)["close"]
    before = sm.sector_strength("A", "X", sm.industry_lines(prices, ind), prices["A"], nifty)
    prices["B"].iloc[-1, 0] = 1.0                                                  # crash the last day
    after = sm.sector_strength("A", "X", sm.industry_lines(prices, ind), prices["A"], nifty)
    assert before.iloc[:-1].equals(after.iloc[:-1])
