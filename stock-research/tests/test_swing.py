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


def test_entry_is_next_open_not_signal_close():
    df = _trade_frame([(103.0, 104.0, 102.0, 103.0)] * 12)
    t = swing.simulate(df, _signal_on(df, 19))[0]
    assert t["entry_date"] == df.index[20].date() and t["entry"] == 103.0


def test_target_stop_and_time_exits():
    up = _trade_frame([(100.0, 101.0, 99.5, 100.0), (100.0, 107.0, 99.5, 106.0)] + [(106.0, 106.5, 105.5, 106.0)] * 10)
    t = swing.simulate(up, _signal_on(up, 19))[0]
    assert t["reason"] == "target" and t["exit"] == pytest.approx(100.0 + 3 * up["atr"].iloc[19])
    down = _trade_frame([(100.0, 100.5, 99.5, 100.0), (100.0, 100.5, 95.0, 96.0)] + [(96.0, 96.5, 95.5, 96.0)] * 10)
    assert swing.simulate(down, _signal_on(down, 19))[0]["reason"] == "stop"
    flat = _trade_frame([(100.0, 100.5, 99.5, 100.5)] * 12)
    t = swing.simulate(flat, _signal_on(flat, 19))[0]
    assert t["reason"] == "time" and t["exit_date"] == flat.index[29].date() and t["exit"] == 100.5


def test_stop_wins_when_both_hit_same_day():
    df = _trade_frame([(100.0, 100.5, 99.5, 100.0), (100.0, 110.0, 90.0, 100.0)] + [(100.0, 100.5, 99.5, 100.0)] * 10)
    assert swing.simulate(df, _signal_on(df, 19))[0]["reason"] == "stop"


def test_a_gap_through_the_stop_exits_at_the_open():
    df = _trade_frame([(100.0, 100.5, 99.5, 100.0), (90.0, 91.0, 89.0, 90.0)] + [(90.0, 90.5, 89.5, 90.0)] * 10)
    assert swing.simulate(df, _signal_on(df, 19))[0]["exit"] == 90.0


def test_costs_taken_off_each_trade():
    flat = _trade_frame([(100.0, 100.5, 99.5, 100.0)] * 12)
    assert swing.simulate(flat, _signal_on(flat, 19))[0]["ret"] == pytest.approx(-swing.COST)


def test_open_trade_at_end_is_left_out():
    df = _trade_frame([(100.0, 100.5, 99.5, 100.0)] * 5)
    assert swing.simulate(df, _signal_on(df, 19)) == []


def test_no_second_trade_while_one_is_open():
    df = _trade_frame([(100.0, 100.5, 99.5, 100.0)] * 22)
    s = pd.Series(False, index=df.index)
    s.iloc[[19, 21, 30]] = True
    assert [t["signal_date"] for t in swing.simulate(df, s)] == [df.index[19].date(), df.index[30].date()]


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

def test_pivot_levels_match_formula():
    idx = pd.bdate_range("2026-01-01", periods=1)
    p = swing.pivots(pd.DataFrame({"high": [510.0], "low": [490.0], "close": [505.0]}, index=idx)).iloc[0]
    assert p.pp == pytest.approx(501.6667, abs=1e-3) and p.r1 == pytest.approx(513.3333, abs=1e-3)
    assert p.s1 == pytest.approx(493.3333, abs=1e-3) and p.r2 == pytest.approx(521.6667, abs=1e-3) and p.s2 == pytest.approx(481.6667, abs=1e-3)


def _ind_rows(rows, atr=2.0):
    idx = pd.bdate_range("2023-01-02", periods=len(rows))
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)
    df["volume"] = 1.0
    ind = swing.indicators(df)
    ind["atr"] = atr
    return ind


def test_support_stop_clamped_between_1_5_and_3_atr():
    near = _ind_rows([(100.0, 101.0, 99.5, 100.0)] * 60)          # 20-day low only 0.5 below: stop pushed to 1.5 ATR
    assert swing.levels(near, "support")["stop"].iloc[-1] == pytest.approx(97.0)
    far2 = _ind_rows([(100.0, 101.0, 99.5, 100.0)] * 50 + [(100.0, 101.0, 80.0, 100.0)] + [(100.0, 101.0, 99.5, 100.0)] * 9)
    assert swing.levels(far2, "support")["stop"].iloc[-1] == pytest.approx(94.0)


def test_support_target_above_60_day_high_is_three_atr():
    under = _ind_rows([(100.0, 120.0, 99.0, 100.0)] + [(100.0, 101.0, 99.0, 100.0)] * 59)
    assert swing.levels(under, "support")["target"].iloc[-1] == pytest.approx(120.0)
    at_high = _ind_rows([(100.0, 101.0, 99.0, 100.0)] * 59 + [(100.0, 106.0, 99.0, 106.0)])
    assert swing.levels(at_high, "support")["target"].iloc[-1] == pytest.approx(112.0)


def test_trades_under_two_to_one_are_skipped():
    rows = [(100.0, 101.0, 99.0, 100.0)] * 60 + [(100.0, 100.5, 99.5, 100.0)] * 5
    ind = _ind_rows(rows)                                          # target 101 (1 above), stop 97 (3 below): R:R 0.33
    s = pd.Series(False, index=ind.index); s.iloc[59] = True
    assert swing.simulate(ind, s, plan="support", hold=2) == []


def test_open_beyond_target_or_stop_skips_trade():
    rows = [(100.0, 120.0, 99.0, 100.0)] + [(100.0, 101.0, 99.0, 100.0)] * 59 + [(125.0, 126.0, 124.0, 125.0)] * 4
    ind = _ind_rows(rows)                                          # target 120, opens at 125 the next day
    s = pd.Series(False, index=ind.index); s.iloc[59] = True
    assert swing.simulate(ind, s, plan="support", hold=2) == []


def test_two_day_hold_exits_at_second_close():
    rows = [(100.0, 120.0, 99.0, 100.0)] + [(100.0, 101.0, 99.0, 100.0)] * 59 + [(100.0, 101.0, 99.5, 100.5), (100.5, 101.0, 100.0, 101.0)] + [(101.0, 101.5, 100.5, 101.0)] * 3
    ind = _ind_rows(rows)
    s = pd.Series(False, index=ind.index); s.iloc[59] = True
    (t,) = swing.simulate(ind, s, plan="support", hold=2)
    assert t["reason"] == "time" and t["exit_date"] == ind.index[61].date() and t["exit"] == 101.0 and t["days"] == 2


def test_filters_all_needed_for_filtered_signal():
    ind = _ind_rows([(100.0, 101.0, 99.0, 100.0)] * 5)
    market = pd.DataFrame({"mkt_trend": True, "vix_ok": True}, index=ind.index)
    f = swing.add_filters(ind, market, pd.Series(True, index=ind.index))
    assert set(swing.FILTERS) <= set(f.columns) and not f["all_filters"].any()     # flat share: not above its averages
    f.loc[:, ["trend_ok", "volume_ok"]] = True
    assert swing.add_filters_all(f).all()


def test_volume_filter_uses_volume_alone_where_no_delivery_data():
    rows = [(100.0, 101.0, 99.0, 100.0)] * 30
    idx = pd.bdate_range("2020-01-01", periods=30)
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)
    df["volume"] = [1000.0] * 29 + [3000.0]
    ind = swing.indicators(df)                                      # no deliv_pct column at all
    market = pd.DataFrame({"mkt_trend": True, "vix_ok": True}, index=idx)
    f = swing.add_filters(ind, market, pd.Series(True, index=idx))
    assert bool(f["volume_ok"].iloc[-1]) is True
    df["deliv_pct"] = [40.0] * 29 + [30.0]                          # delivery known and falling: fails
    f2 = swing.add_filters(swing.indicators(df), market, pd.Series(True, index=idx))
    assert bool(f2["volume_ok"].iloc[-1]) is False


def test_pivot_r2_plan_targets_r2():
    idx = pd.bdate_range("2026-01-01", periods=1)
    ind = pd.DataFrame({"high": [510.0], "low": [490.0], "close": [505.0], "atr": [5.0]}, index=idx)
    lv = swing.levels(ind, "pivot_r2").iloc[0]
    assert lv.stop == pytest.approx(493.3333, abs=1e-3) and lv.target == pytest.approx(521.6667, abs=1e-3)
    assert lv.rr == pytest.approx((521.6667 - 505) / (505 - 493.3333), abs=1e-3)
    assert "pivot_r2" in swing.PLANS


def test_a_missing_delivery_day_after_delivery_starts_fails_the_volume_filter():
    idx = pd.bdate_range("2022-01-03", periods=30)
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": [1000.0] * 29 + [3000.0]}, index=idx)
    df["deliv_pct"] = [40.0] * 29 + [np.nan]                         # delivery known, then one day missing
    market = pd.DataFrame({"mkt_trend": True, "vix_ok": True}, index=idx)
    f = swing.add_filters(swing.indicators(df), market, pd.Series(True, index=idx))
    assert bool(f["volume_ok"].iloc[-1]) is False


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
