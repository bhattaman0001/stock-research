"""The swing background jobs: delivery backfill, the full backtest, and today's signals."""

import json
import threading
import time
from contextlib import closing
from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import nse_data, swing, swing_jobs


def _wait():
    for _ in range(500):
        if not swing_jobs.status()["running"]:
            return
        time.sleep(0.02)


def test_backfill_skips_days_already_saved(monkeypatch):
    asked = []
    def fake_day(day, get=None, today=None):
        asked.append(day)
        return []
    monkeypatch.setattr(swing_jobs, "_one_day", fake_day)
    monkeypatch.setattr(swing_jobs, "_saved_days", lambda: {date(2026, 12, 21)})
    n = swing_jobs.backfill(days=5, today=date(2026, 12, 25))
    assert date(2026, 12, 21) not in asked and asked and all(d.weekday() < 5 and d < date(2026, 12, 25) for d in asked)
    assert n == len(asked)


def test_a_second_job_is_refused_while_one_runs(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(swing_jobs, "backfill", lambda **k: gate.wait(2))
    assert swing_jobs.backfill_start() is True
    assert swing_jobs.backfill_start() is False and swing_jobs.backtest_start() is False
    gate.set(); _wait()


def _rising(n=700, start="2016-01-01", seed=0):
    idx = pd.bdate_range(start, periods=n)
    rng = np.random.default_rng(seed)
    c = pd.Series(np.linspace(100, 300, n) + 6 * np.sin(np.arange(n) / 3) + rng.normal(0, 1, n), index=idx)
    return pd.DataFrame({"open": c.shift(1).fillna(c), "high": c + 3, "low": c - 3, "close": c, "volume": 1000.0 + 500 * (np.arange(n) % 3)}, index=idx)


MEMBERS = {"AAA": "Banks", "BBB": "Banks", "CCC": "Banks", "DDD": "Banks"}


def _run(frames=None, nifty_n=700, members=MEMBERS, results_due=None):
    frames = frames or {s: _rising(seed=i) for i, s in enumerate(members)}
    nifty = _rising(n=nifty_n, seed=9)
    swing_jobs.backtest(symbols=list(frames), prices_fn=lambda s: frames[s], nifty=nifty["close"], nifty_frame=nifty,
                        vix=pd.Series(15.0, index=nifty.index), members=members,
                        delivery_fn=lambda s: pd.Series(dtype=float), results_fn=lambda s: [])
    return frames


def test_backtest_saves_every_variant_key():
    _run()
    keys = {r["key"] for r in swing_jobs.stats_rows()}
    for setup in swing.SETUPS:
        for plan in swing.PLANS:
            for hold in swing.HOLDS:
                assert f"{setup}|bare|{plan}|{hold}" in keys and f"{setup}|filtered|{plan}|{hold}" in keys


def test_attribution_has_all_and_each_filter_left_out():
    _run()
    keys = {r["key"] for r in swing_jobs.stats_rows()}
    assert all(f"pullback|without_{f}|pivot|2" in keys for f in swing.FILTERS)


def test_old_stats_rows_are_dropped():
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", ("pullback", "x", "{}"))
    _run()
    assert all("|" in r["key"] for r in swing_jobs.stats_rows())


def test_checklist_has_every_member_with_levels_and_rr(monkeypatch):
    _run()
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: None)
    monkeypatch.setattr(swing_jobs, "_capital", lambda: 100_000.0)
    rows = swing_jobs.checklist_rows("support", 2, results_due={})
    assert {r["symbol"] for r in rows} == set(MEMBERS)
    r = rows[0]
    assert r["stop"] < r["entry"] and set(swing.FILTERS) <= set(r["checks"]) and r["checks"]["results_ok"] is True
    assert r["hold_days"] == 2 and r["pp"] and r["r1"] and r["s1"] and "rr" in r


def test_checklist_marks_signal_only_for_edge_variant(monkeypatch):
    _run()
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: None)
    monkeypatch.setattr(swing_jobs, "_capital", lambda: None)
    monkeypatch.setattr(swing_jobs, "_edge", lambda key: False)
    assert not any(r["signal"] for r in swing_jobs.checklist_rows("support", 2, results_due={}))


def test_results_unknown_is_not_a_tick(monkeypatch):
    _run()
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: None)
    monkeypatch.setattr(swing_jobs, "_capital", lambda: None)
    assert all(r["checks"]["results_ok"] is None for r in swing_jobs.checklist_rows("pivot", 2, results_due=None))


def test_checklist_uses_unadjusted_close_and_risk_one_percent(monkeypatch):
    frames = _run()
    monkeypatch.setattr(swing_jobs, "_capital", lambda: 100_000.0)
    adj = float(frames["AAA"]["close"].iloc[-1])
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: adj * 2)
    r = next(x for x in swing_jobs.checklist_rows("support", 2, results_due={}) if x["symbol"] == "AAA")
    assert r["entry"] == pytest.approx(adj * 2)
    assert r["shares"] == int(1000 // (r["entry"] - r["stop"]))


def test_a_network_error_is_not_saved_as_a_holiday():
    def boom(url):
        raise TimeoutError("NSE slow")
    swing_jobs._one_day(date(2026, 3, 4), get=boom, today=date(2026, 12, 25))
    assert date(2026, 3, 4) not in swing_jobs._saved_days()


def test_a_day_with_no_rows_is_saved_as_a_holiday(monkeypatch):
    monkeypatch.setattr(nse_data, "_parse", lambda data, day=None: [])
    swing_jobs._one_day(date(2026, 3, 3), get=lambda url: b"old file", today=date(2026, 12, 25))
    assert date(2026, 3, 3) in swing_jobs._saved_days()




def test_a_share_whose_prices_stopped_is_left_out_of_the_checklist(monkeypatch):
    frames = {s: _rising(seed=i) for i, s in enumerate(MEMBERS)}
    frames["DDD"] = frames["DDD"].iloc[:-30]
    _run(frames=frames)
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: None)
    monkeypatch.setattr(swing_jobs, "_capital", lambda: None)
    assert "DDD" not in {r["symbol"] for r in swing_jobs.checklist_rows("support", 2, results_due={})}


def test_a_share_a_few_days_behind_nifty_is_kept(monkeypatch):
    frames = {s: _rising(seed=i) for i, s in enumerate(MEMBERS)}
    frames["DDD"] = frames["DDD"].iloc[:-3]
    _run(frames=frames)
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: None)
    monkeypatch.setattr(swing_jobs, "_capital", lambda: None)
    assert "DDD" in {r["symbol"] for r in swing_jobs.checklist_rows("support", 2, results_due={})}


CAL = [{"symbol": "TODAY", "purpose": "Financial Results", "date": "29-Dec-2026"},
       {"symbol": "AAA", "purpose": "Financial Results", "date": "30-Dec-2026"},
       {"symbol": "BBB", "purpose": "Financial Results/Dividend", "date": "05-Jan-2027"},
       {"symbol": "CCC", "purpose": "Other business matters", "date": "30-Dec-2026"},
       {"symbol": "DDD", "purpose": "Financial Results", "date": "31-Dec-2026"}]


def test_results_due_keeps_results_meetings_in_window():
    got = swing_jobs.results_due_soon(days=2, today=date(2026, 12, 29), get=lambda path: CAL)
    assert got == {"TODAY": date(2026, 12, 29), "AAA": date(2026, 12, 30), "DDD": date(2026, 12, 31)}   # today + the next 2 trading days


def test_results_due_none_when_unreachable():
    def boom(path):
        raise ConnectionError("NSE down")
    assert swing_jobs.results_due_soon(get=boom) is None
