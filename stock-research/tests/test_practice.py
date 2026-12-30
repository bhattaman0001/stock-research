"""The daily practice plan: picks, the practice book, scoreboard and month review."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from stock_research import intraday as it, practice


def _daily(seed, price=500.0, rng_pct=0.025, turnover=1.0, n=40, end="2026-12-30", close_near_high=False):
    idx = pd.bdate_range(end=end, periods=n)
    r = np.random.default_rng(seed)
    c = price + r.normal(0, 1, n).cumsum()
    half = price * rng_pct / 2                                                         # the same range every day: no accidental NR7
    df = pd.DataFrame({"open": c, "high": c + half, "low": c - half, "close": c, "volume": 1e6 * turnover}, index=idx)
    if close_near_high:
        df.iloc[-1, df.columns.get_loc("close")] = df["high"].iloc[-1] - 0.01
    return df


def test_intraday_picks_liquid_mid_range_shares_one_per_sector():
    frames = {"BIG1": _daily(1, turnover=9), "BIG2": _daily(2, turnover=8), "BIG3": _daily(3, turnover=7),
              "WILD": _daily(4, turnover=10, rng_pct=0.08), "CALM": _daily(5, turnover=10, rng_pct=0.005), "SMALL": _daily(6, turnover=1)}
    sectors = {"BIG1": "Banks", "BIG2": "Banks", "BIG3": "IT", "WILD": "Power", "CALM": "FMCG", "SMALL": "Auto"}
    picks = it.pick(frames, sectors, n=3, now=datetime(2026, 12, 31, 9, 0))
    assert picks == ["BIG1", "BIG3", "SMALL"]                                         # too wild and too calm left out; one bank


def test_a_setup_forming_comes_first():
    frames = {"A": _daily(1, turnover=9), "B": _daily(2, turnover=5, close_near_high=True)}
    assert it.pick(frames, {"A": "x", "B": "y"}, n=1, now=datetime(2026, 12, 31, 9, 0)) == ["B"]


def test_swing_picks_top_three_by_strength_one_per_sector():
    picks = [{"symbol": s, "rs": rs, "strategy": "nr7"} for s, rs in [("A", 0.99), ("B", 0.98), ("C", 0.95), ("D", 0.9), ("A", 0.99)]]
    assert practice.swing_pick(picks, {"A": "Banks", "B": "Banks", "C": "IT", "D": "Power"}, n=3) == ["A", "C", "D"]


def test_picks_use_the_last_finished_session():
    frames = {"OLD": _daily(1, turnover=9, end="2026-12-24"), "NEW": _daily(2, turnover=5)}
    assert "OLD" not in it.pick(frames, {"OLD": "x", "NEW": "y"}, n=3, now=datetime(2026, 12, 31, 9, 0))
