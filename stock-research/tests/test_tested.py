"""Tested strategies: RSI(2) pullback (Connors) and Nifty200 Momentum 30 rules, copied exactly and tested once."""

import numpy as np
import pandas as pd
import pytest

from stock_research import paper, tested

RISE = [100 + i * 0.5 for i in range(220)]                     # a long rise: the close stays above its 200-day average


def _prices(closes, end="2026-12-30"):
    idx = pd.bdate_range(end=end, periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6}, index=idx)


# ---- RSI(2)

def test_rsi2_fires_only_above_the_200_day_average_after_a_sharp_fall():
    assert tested.rsi2_signals(_prices(RISE + [206, 203, 195])).iloc[-1]            # RSI(2) 1.2, above the average
    assert not tested.rsi2_signals(_prices(RISE + [206, 203])).iloc[-1]             # RSI(2) exactly 5: not below 5
    down = _prices([300 - i * 0.5 for i in range(220)] + [186, 183, 175])          # same fall, below the 200-day average
    assert not tested.rsi2_signals(down).iloc[-1]


def test_rsi2_needs_200_days():
    assert not tested.rsi2_signals(_prices([100, 99, 98] * 30)).any()


def test_rsi2_buys_at_the_signal_close_and_sells_at_the_first_close_above_the_5_day_average():
    [t] = tested.rsi2_trades(_prices(RISE + [206, 203, 195, 197, 210]))
    assert t["entry"] == pytest.approx(195 * (1 + paper.SLIPPAGE))
    assert t["exit"] == pytest.approx(210 * (1 - paper.SLIPPAGE)) and t["days"] == 2      # 197 is still below its average
    assert t["worst"] == pytest.approx(195 / t["entry"] - 1) and t["worst"] <= 0
    assert t["ret"] < 210 / 195 - 1                                                 # costs and slippage taken off


def test_rsi2_trade_still_open_is_left_out():
    assert tested.rsi2_trades(_prices(RISE + [206, 203, 195, 190])) == []


def test_rsi2_one_trade_at_a_time_per_share():
    [t] = tested.rsi2_trades(_prices(RISE + [206, 203, 195, 190, 185, 230]))        # 190 and 185 fire again while held
    assert t["entry"] == pytest.approx(195 * (1 + paper.SLIPPAGE)) and t["worst"] < -0.05


def test_rsi2_share_dearer_than_a_tenth_of_the_account_is_skipped():
    assert tested.rsi2_trades(_prices([x * 200 for x in RISE + [206, 203, 195, 197, 210]]), capital=100_000) == []
