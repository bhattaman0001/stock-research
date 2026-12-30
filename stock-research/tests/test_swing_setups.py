"""Swing Setups: leaders (trend template + strength), six famous setups, and the trade plan with quantity."""

import numpy as np
import pandas as pd
import pytest

from stock_research import swing_setups as ss


def _frame(n=320, start=100.0, step=0.4, seed=0):
    """A steady riser with small noise: passes the trend template at the end."""
    idx = pd.bdate_range("2025-01-01", periods=n)
    rng = np.random.default_rng(seed)
    c = pd.Series(start + step * np.arange(n) + rng.normal(0, 0.3, n), index=idx)
    return pd.DataFrame({"open": c.shift(1).fillna(c), "high": c + 1, "low": c - 1, "close": c, "volume": 1000.0}, index=idx)


def test_trend_template_needs_every_rule():
    ind = ss.prepare(_frame())
    assert ss.leaders(ind, pd.Series(0.9, index=ind.index)).iloc[-1]
    falling = ss.prepare(_frame(step=-0.1, start=300))
    assert not ss.leaders(falling, pd.Series(0.9, index=falling.index)).iloc[-1]


def test_rs_top_30_percent_only():
    ind = ss.prepare(_frame())
    assert not ss.leaders(ind, pd.Series(0.69, index=ind.index)).iloc[-1]
    assert ss.leaders(ind, pd.Series(0.70, index=ind.index)).iloc[-1]


def test_rs_rank_ranks_twelve_month_returns_across_shares():
    a, b = _frame(step=0.4), _frame(step=0.1)
    ranks = ss.rs_ranks({"A": ss.prepare(a), "B": ss.prepare(b)})
    assert ranks["A"].iloc[-1] > ranks["B"].iloc[-1]


def _last_day_fires(df, key):
    sig = ss.STRATEGIES[key](ss.prepare(df))
    return bool(sig.iloc[-1]), bool(sig.iloc[-2])


def test_high52_needs_a_new_high_on_big_volume():
    df = _frame()
    df.iloc[-1, df.columns.get_loc("close")] += 5
    df.iloc[-1, df.columns.get_loc("high")] += 5
    assert _last_day_fires(df, "high52") == (False, False)                           # new high, ordinary volume
    df.iloc[-1, df.columns.get_loc("volume")] = 2000.0
    assert _last_day_fires(df, "high52")[0]


def test_pullback20_touches_the_20_day_average_and_closes_above():
    df = _frame()
    ind = ss.prepare(df)
    sma20 = ind["sma20"].iloc[-1]
    df.iloc[-1, df.columns.get_loc("low")] = sma20 - 0.5
    df.iloc[-1, df.columns.get_loc("close")] = sma20 + 0.5
    assert _last_day_fires(df, "pullback20")[0]


def test_nr7_is_the_narrowest_range_of_seven_days():
    df = _frame()
    c = df["close"].iloc[-1]
    df.iloc[-1, df.columns.get_loc("high")] = c + 0.1
    df.iloc[-1, df.columns.get_loc("low")] = c - 0.1
    assert _last_day_fires(df, "nr7")[0]


def test_pocket_pivot_beats_the_biggest_down_day_volume():
    df = _frame()
    for i in (-5, -3):                                                                # two down days with volume 1500
        df.iloc[i, df.columns.get_loc("close")] = df["close"].iloc[i - 1] - 1
        df.iloc[i, df.columns.get_loc("volume")] = 1500.0
    df.iloc[-1, df.columns.get_loc("volume")] = 1600.0
    assert _last_day_fires(df, "pocket_pivot")[0]
    df.iloc[-1, df.columns.get_loc("volume")] = 1400.0
    assert not _last_day_fires(df, "pocket_pivot")[0]


def test_vcp_needs_three_tightening_ranges_and_a_close_above_the_base():
    idx = pd.bdate_range("2025-01-01", periods=320)
    c = pd.Series(np.linspace(100, 228, 320), index=idx)
    df = pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1000.0}, index=idx)
    base = 230.0
    for k, width in zip(range(3), (8.0, 4.0, 2.0)):                                   # the 30 days before the last: three boxes, each tighter
        sl = slice(-31 + 10 * k, -21 + 10 * k)
        df.iloc[sl, df.columns.get_loc("high")] = base - 1
        df.iloc[sl, df.columns.get_loc("low")] = base - 1 - width
        df.iloc[sl, df.columns.get_loc("close")] = base - 1 - width / 2
    df.iloc[-1, df.columns.get_loc("close")] = base + 0.5
    df.iloc[-1, df.columns.get_loc("high")] = base + 0.6
    assert _last_day_fires(df, "vcp")[0]


def test_delivery_surge_kept():
    df = _frame()
    df["deliv_pct"] = 30.0
    df.iloc[-1, df.columns.get_loc("deliv_pct")] = 60.0
    assert _last_day_fires(df, "delivery_surge")[0]


def test_stop_is_setup_low_or_1_5_atr_at_least_1_atr():
    row = pd.Series({"close": 100.0, "atr": 4.0, "low": 99.0, "low10": 90.0})
    p = ss.plan(row, "nr7", capital=100_000)                                          # day's low 99 is within 1 ATR: pushed to 96
    assert p["stop"] == 96.0
    p = ss.plan(row, "vcp", capital=100_000)                                          # base low 90 is beyond 1.5 ATR: 94
    assert p["stop"] == 94.0


def test_target_is_two_times_risk():
    p = ss.plan(pd.Series({"close": 100.0, "atr": 4.0, "low": 95.0, "low10": 95.0}), "high52", capital=100_000)
    assert p["stop"] == 95.0 and p["target"] == 110.0 and p["rr"] == 2.0


def test_quantity_from_one_percent_risk_capped_at_20_percent():
    p = ss.plan(pd.Series({"close": 100.0, "atr": 4.0, "low": 95.0, "low10": 95.0}), "high52", capital=100_000)
    assert p["quantity"] == 200 and p["at_risk"] == 1000.0                              # 1% of 1 lakh = 1000 / 5 = 200, value 20,000 = 20%
    p = ss.plan(pd.Series({"close": 100.0, "atr": 1.0, "low": 99.0, "low10": 99.0}), "high52", capital=100_000)
    assert p["quantity"] == 200                                                        # risk 1 would give 1000 shares; 20% cap: 200


def test_only_last_day_signals_listed():
    a = _frame()
    a.iloc[-1, a.columns.get_loc("high")] = a["close"].iloc[-1] + 0.1
    a.iloc[-1, a.columns.get_loc("low")] = a["close"].iloc[-1] - 0.1
    picks = ss.today({"AAA": a, "BBB": _frame(step=0.1, seed=3)}, capital=100_000)
    assert {(p["symbol"], p["strategy"]) for p in picks} >= {("AAA", "nr7")}
    assert all(p["day"] == a.index[-1].date().isoformat() for p in picks)
    assert not any(p["symbol"] == "BBB" for p in picks)                               # weaker share: not a leader


# ---- Task 4: records with the paper rules

def test_backtest_uses_the_same_fill_rules_as_paper(monkeypatch):
    from datetime import datetime
    from stock_research import paper
    df = _frame()
    ind = ss.prepare(df)
    i = len(df) - 6                                                                    # a signal 6 days before the end
    sig = pd.Series(False, index=ind.index)
    sig.iloc[i] = True
    trades = ss.trades(ind, sig, "nr7", hold=3, capital=1_000_000)
    assert len(trades) == 1
    t = trades[0]
    p = ss.plan(ind.iloc[i], "nr7", capital=1_000_000, hold=3)
    paper.start(10_000_000.0)
    paper.record([{"symbol": "X", "day": ind.index[i].date().isoformat(), "strategy": "nr7", **p}])
    paper.settle(prices_fn=lambda s: df, now=datetime(2030, 1, 1))
    pt = paper.trades()[0]
    assert t["reason"].upper() == pt["reason"] and t["exit"] == pytest.approx(pt["exit_price"])
    assert t["entry"] == pytest.approx(pt["fill_price"]) and t["ret"] == pytest.approx(pt["pnl"] / (pt["qty"] * pt["fill_price"]), abs=2e-4)


def test_records_saved_for_each_strategy_and_hold():
    from stock_research import swing_jobs
    frames = {f"S{i}": _frame(seed=i, step=0.4 - 0.03 * i) for i in range(5)}
    nifty = _frame(seed=9)["close"]
    swing_jobs.setups_backtest(frames=frames, nifty=nifty)
    keys = {r["key"] for r in swing_jobs.stats_rows()}
    assert {f"setup:{s}|{h}" for s in ss.STRATEGIES for h in ss.HOLDS} <= keys


def test_leader_filter_applied_in_the_test():
    weak = _frame(step=-0.05, start=200)
    ind = ss.prepare(weak)
    lead = ss.leaders(ind, pd.Series(1.0, index=ind.index))
    sig = ss.STRATEGIES["nr7"](ind).fillna(False) & lead
    assert ss.trades(ind, sig, "nr7", hold=10) == []


def test_the_backtest_saves_todays_picks_sized_from_the_paper_account():
    from stock_research import paper, swing_jobs
    paper.start(200_000.0)
    a = _frame()
    a.iloc[-1, a.columns.get_loc("high")] = a["close"].iloc[-1] + 0.1
    a.iloc[-1, a.columns.get_loc("low")] = a["close"].iloc[-1] - 0.1
    swing_jobs.setups_backtest(frames={"AAA": a, "BBB": _frame(step=0.1, seed=3)}, nifty=_frame(seed=9)["close"])
    picks = swing_jobs.picks()
    nr7 = next(p for p in picks if p["symbol"] == "AAA" and p["strategy"] == "nr7")
    assert nr7 == next(p for p in ss.today({"AAA": a, "BBB": _frame(step=0.1, seed=3)}, capital=200_000) if p["strategy"] == "nr7")


def test_finding_setups_first_fetches_recent_delivery_days(monkeypatch):
    from stock_research import swing_jobs
    asked = []
    monkeypatch.setattr(swing_jobs, "backfill", lambda days=None, **kw: asked.append(days) or 0)
    monkeypatch.setattr(swing_jobs, "_members", lambda: {})
    swing_jobs.setups_backtest(nifty=_frame(seed=9)["close"])
    assert asked == [swing_jobs.RECENT_DELIVERY_DAYS]
