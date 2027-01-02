"""The picker test: the 3 picks against random draws, all shares, and the picker with one rule off."""

from datetime import date

import numpy as np
import pandas as pd

from stock_research import intraday, picker_test as pt

DAYS = [date(2026, 12, 28), date(2026, 12, 29), date(2026, 12, 30)]


def _daily(seed, turnover=1.0, rng_pct=0.025, end="2026-12-30", n=40):
    idx = pd.bdate_range(end=end, periods=n)
    c = 500 + np.random.default_rng(seed).normal(0, 1, n).cumsum()
    half = 500 * rng_pct / 2
    return pd.DataFrame({"open": c, "high": c + half, "low": c - half, "close": c, "volume": 1e6 * turnover}, index=idx)


def _five(days):
    parts = [pd.DataFrame({"open": 500.0, "high": 501.0, "low": 499.0, "close": 500.0, "volume": 1000.0},
                          index=pd.date_range(f"{d} 09:15", f"{d} 15:25", freq="5min")) for d in days]
    return pd.concat(parts)


def test_each_share_day_is_replayed_once(monkeypatch):
    calls = []
    monkeypatch.setattr(intraday, "replay", lambda p, *a, **k: calls.append(1) or {"status": "target", "r": 1.0})
    daily = {s: _daily(i) for i, s in enumerate("ABC")}
    loaded = [(s, _five(DAYS), daily[s]) for s in "ABC"]
    res = pt.results(loaded, 100_000.0)
    assert len(res) == 9                                                       # 3 shares x 3 days
    assert len(calls) == 9 * len(intraday.STRATEGIES)                          # once per plan, never per draw
    assert res[(DAYS[0], "A")] == [1.0] * len(intraday.STRATEGIES)


def test_picker_uses_only_the_days_before():
    frames = {"A": _daily(1, turnover=9), "B": _daily(2, turnover=5)}
    late = frames["B"].copy()
    late.loc[pd.Timestamp("2026-12-31")] = [500, 520, 480, 519.9, 5e6]         # a D-day close near the high would lift B
    frames["B"] = late
    assert pt.choose(frames, {"A": "x", "B": "y"}, [date(2026, 12, 31)], n=1) == {date(2026, 12, 31): ["A"]}


def test_random_draws_are_one_per_sector_and_repeatable():
    avail = {DAYS[0]: ["A", "B", "C", "D", "E"]}
    sectors = {"A": "bank", "B": "bank", "C": "it", "D": "it", "E": "fmcg"}
    one, two = pt.draws(avail, sectors, 50), pt.draws(avail, sectors, 50)
    assert one == two
    for d in one:
        picked = d[DAYS[0]]
        assert len(picked) == 3 and len({sectors[s] for s in picked}) == 3


def test_a_day_with_two_sectors_draws_two_and_does_not_hang():
    out = pt.draws({DAYS[0]: ["A", "B", "C"]}, {"A": "bank", "B": "bank", "C": "it"}, 5)
    assert all(len(d[DAYS[0]]) == 2 for d in out)


def test_missing_5m_prices_for_a_picked_share_adds_no_trades():
    res = {(DAYS[0], "A"): [1.0, -1.0]}
    assert pt.gather(res, {DAYS[0]: ["A", "NOBARS"]}) == [(DAYS[0], 1.0), (DAYS[0], -1.0)]


def _days(n):
    return [date(2026, 1, 1) + pd.Timedelta(days=i) for i in range(n)]


def _rows(days, r, per_day=3):
    return [(d, r) for d in days for _ in range(per_day)]


def test_verdict_not_enough_days_below_40_days():
    ds = _days(30)
    out = pt.judge(_rows(ds, 1.0, 5), [_rows(ds, 0.0)] * 10, ds)
    assert out["verdict"] == "not enough days yet"


def test_verdict_passed_only_when_both_halves_and_80_percent():
    ds = _days(60)
    first, second = ds[:30], ds[30:]
    draws = [_rows(ds, 0.0)] * 10
    assert pt.judge(_rows(ds, 0.2), draws, ds)["verdict"] == "passed"
    assert pt.judge(_rows(first, 0.5) + _rows(second, -0.1), draws, ds)["verdict"] == "no better than random"   # one half lost
    mixed = [_rows(ds, 0.0)] * 7 + [_rows(ds, 0.5)] * 3                                                       # beats only 70%
    out = pt.judge(_rows(ds, 0.2), mixed, ds)
    assert out["beats"] == 0.7 and out["verdict"] == "no better than random"


def test_a_rule_whose_removal_helps_is_flagged():
    assert pt.hurts({"picker": 0.10, "off_range": 0.15, "off_setup": 0.11, "off_turnover": None, "off_sector": 0.05}) == ["range"]


def test_run_saves_and_record_returns_it(monkeypatch):
    monkeypatch.setattr(intraday, "replay", lambda p, *a, **k: {"status": "stop", "r": -1.0})
    daily = {s: _daily(i, turnover=10 - i) for i, s in enumerate("ABCD")}
    out = pt.run(list("ABCD"), {"A": "x", "B": "y", "C": "z", "D": "w"}, bars_fn=lambda s: _five(DAYS),
                 daily_fn=lambda s: daily[s], capital=100_000.0, n_draws=5)
    assert out["days"] == 3 and out["verdict"] == "not enough days yet"
    assert set(out["groups"]) == {"picker", "random", "all", "off_range", "off_setup", "off_turnover", "off_sector"}
    assert out["groups"]["all"]["trades"] == 4 * 3 * len(intraday.STRATEGIES)
    assert pt.record()["days"] == 3


def test_the_picker_chooses_only_among_shares_with_bars_that_day():
    frames = {"A": _daily(1, turnover=9), "B": _daily(2, turnover=5)}
    d = date(2026, 12, 31)
    assert pt.choose(frames, {"A": "x", "B": "y"}, [d], n=1, avail={d: ["B"]}) == {d: ["B"]}
