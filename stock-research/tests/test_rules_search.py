"""The rules search (Plan 18): where intraday loses, seven fixed changes and four new strategies, judged on unseen days."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from stock_research import rules_search as rs

D0 = date(2026, 10, 1)


def _days(n):
    return [D0 + timedelta(days=i) for i in range(n)]


def _trades(days, r, rule="orb", per_day=2, r_gross=None, status="stop", time="09:40"):
    return [{"day": d, "rule": rule, "r": r, "r_gross": r if r_gross is None else r_gross, "status": status,
             "entry_time": time} for d in days for _ in range(per_day)]


def test_parts_split_in_order_half_quarter_quarter():
    p = rs.parts(_days(60))
    assert [len(p[k]) for k in ("choose", "check", "final")] == [30, 15, 15]
    assert p["choose"][-1] < p["check"][0] and p["check"][-1] < p["final"][0]


def test_breakdown_by_rule_exit_and_entry_window():
    ds = _days(2)
    tr = _trades(ds, -1.0, status="stop", time="09:40") + _trades(ds, 2.0, r_gross=2.2, status="target", time="11:00")
    b = rs.breakdown(tr)["orb"]
    assert b["trades"] == 8 and b["avg_r"] == pytest.approx(0.5) and b["avg_r_gross"] == pytest.approx(0.6)
    assert b["exits"] == {"target": 4, "stop": 4, "time": 0}
    assert b["windows"]["09:15–10:30"] == pytest.approx(-1.0) and b["windows"]["10:30–13:00"] == pytest.approx(2.0)
    assert b["windows"]["after 13:00"] is None


def _versions(ds, base=-0.2, **better):
    out = {"base": _trades(ds, base)}
    for name in rs.CHANGES:
        out[name] = _trades(ds, better.get(name, base - 0.05))
    return out


def test_a_change_that_helps_on_choose_goes_into_the_recipe():
    ds = _days(60)
    v = _versions(ds, rr3=0.1, morning=-0.1)
    assert rs.select(v, rs.parts(ds)) == ["rr3", "morning"]


def test_the_final_part_cannot_change_the_recipe():
    ds = _days(60)
    p = rs.parts(ds)
    v = _versions(ds, rr3=0.1)
    w = {k: [t for t in tr if t["day"] not in p["final"]] + _trades(p["final"], 5.0 if k == "orb30" else -5.0)
         for k, tr in v.items()}
    assert rs.select(v, p) == rs.select(w, p) == ["rr3"]


def test_combined_passes_only_above_zero_and_above_todays_rules_on_both_parts():
    ds = _days(60)
    p = rs.parts(ds)
    base = _trades(ds, -0.2, per_day=4)
    assert rs.judge(_trades(ds, 0.1, per_day=4), p, base)["verdict"] == "passed"
    half = _trades(p["choose"] + p["check"], 0.1, per_day=4) + _trades(p["final"], -0.1, per_day=4)
    assert rs.judge(half, p, base)["verdict"] == "did not pass"
    assert rs.judge(_trades(ds, 0.1, per_day=4), p, _trades(ds, 0.3, per_day=4))["verdict"] == "did not pass"


def test_a_new_strategy_needs_100_choose_trades_and_both_parts_above_zero():
    ds = _days(60)
    p = rs.parts(ds)
    assert rs.judge(_trades(ds, 0.1, per_day=4), p)["verdict"] == "passed"
    assert rs.judge(_trades(ds, 0.1, per_day=2), p)["verdict"] == "did not pass"           # 60 choose trades


def test_not_enough_days_below_40():
    ds = _days(30)
    assert rs.judge(_trades(ds, 0.5, per_day=10), rs.parts(ds))["verdict"] == "not enough days yet"


def test_vix_quiet_day_is_below_its_20_day_average():
    idx = pd.bdate_range(end="2026-12-30", periods=25)
    vix = pd.DataFrame({"close": [15.0] * 24 + [12.0]}, index=idx)
    assert rs.vix_quiet(vix, date(2026, 12, 31)) and not rs.vix_quiet(vix, date(2026, 12, 30))


def _daily(seed, n=60, end="2026-12-30"):
    idx = pd.bdate_range(end=end, periods=n)
    c = 500 + np.random.default_rng(seed).normal(0, 3, n).cumsum()
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)


def _five(days, seed):
    rng = np.random.default_rng(seed)
    parts = []
    for d in days:
        idx = pd.date_range(f"{d} 09:15", f"{d} 15:25", freq="5min")
        c = 500 * np.exp(np.cumsum(rng.normal(0, 0.002, len(idx))))
        o = np.r_[c[0], c[:-1]]
        parts.append(pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.001, "low": np.minimum(o, c) * 0.999,
                                   "close": c, "volume": 1000.0}, index=idx))
    return pd.concat(parts)


def test_run_end_to_end_and_record():
    days = [date(2026, 12, 28), date(2026, 12, 29), date(2026, 12, 30)]
    syms = ["HDFCBANK", "ICICIBANK", "TCS"]
    daily = {s: _daily(i) for i, s in enumerate(syms)} | {"^INDIAVIX": _daily(9).assign(close=15.0)}
    bars = {s: _five(days, i) for i, s in enumerate(syms + ["^NSEI"])}
    out = rs.run(syms, bars_fn=lambda s: bars.get(s), daily_fn=lambda s: daily.get(s), capital=1_000_000.0)
    assert out["days"] == 3 and out["verdict"] == "not enough days yet"
    assert set(out["changes"]) == set(rs.CHANGES) and set(out["new"]) == set(rs.NEW)
    assert set(out["breakdown"]) <= set(rs.intraday.STRATEGIES)
    assert rs.record()["days"] == 3


def test_nifty_direction_uses_the_previous_bar_only():
    idx = pd.date_range("2026-12-31 09:15", periods=4, freq="5min")
    nifty = pd.DataFrame({"open": [100.0, 100, 100, 100], "close": [99.0, 101.0, 101.0, 99.0]}, index=idx)
    share = pd.DataFrame({"close": [1.0] * 4}, index=idx)
    assert list(rs._nifty_up(nifty, share)) == [False, False, True, True]          # bar i uses bar i-1's close


def test_a_record_with_empty_parts_is_stored_without_crashing_the_page():
    assert rs.parts([D0])["choose"] == [] and rs.parts([])["final"] == []
