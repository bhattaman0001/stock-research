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


def _rising(n=700, start="2016-01-01"):
    idx = pd.bdate_range(start, periods=n)
    c = pd.Series(np.linspace(100, 300, n) + 5 * np.sin(np.arange(n) / 3), index=idx)
    return pd.DataFrame({"open": c, "high": c + 2, "low": c - 2, "close": c, "volume": 1.0}, index=idx)


def test_backtest_saves_stats_per_setup_and_period():
    frames = {"AAA": _rising(), "BBB": _rising()}
    nifty = _rising()["close"]
    swing_jobs.backtest(symbols=["AAA", "BBB"], prices_fn=lambda s: frames[s], nifty=nifty,
                        delivery_fn=lambda s: pd.Series(dtype=float), results_fn=lambda s: [])
    rows = {r["setup"]: r for r in swing_jobs.stats_rows()}
    assert set(rows) == set(swing.SETUPS)
    assert set(rows["pullback"]["stats"]["periods"]) == {"2016–2022", "2023–today"}
    assert rows["breakout"]["stats"]["periods"]["2016–2022"]["n"] == 0        # no delivery data: delivery setups never fire


def _save_signal(setup="pullback", symbol="AAA", day="2026-12-24", close=200.0, atr=4.0):
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_signals VALUES (?, ?, ?, ?, ?)", (day, setup, symbol, close, atr))


def _save_stats(setup="pullback", edge=True, shown=True):
    s = {"periods": {}, "edge": edge, "shown": shown}
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (setup, "2026-12-24T18:00", json.dumps(s)))


def test_today_signals_use_unadjusted_close_and_risk_one_percent(monkeypatch):
    _save_stats()
    _save_signal(close=200.0, atr=4.0)                         # adjusted close 200, ATR 4
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: 250.0)  # NSE's actual close 250 -> ATR 5
    monkeypatch.setattr(swing_jobs, "_capital", lambda: 100_000.0)
    (s,) = swing_jobs.today_signals()
    assert s["close"] == 250.0 and s["stop"] == pytest.approx(240.0) and s["target"] == pytest.approx(265.0)
    assert s["shares"] == 100                                  # ₹1,000 risk / ₹10 to the stop


def test_today_signals_hide_setups_without_an_edge(monkeypatch):
    _save_stats("pullback", edge=False)
    _save_signal()
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: None)
    monkeypatch.setattr(swing_jobs, "_capital", lambda: None)
    assert swing_jobs.today_signals() == []
    assert swing_jobs.today_signals(all_setups=True)[0]["shares"] is None


def test_a_network_error_is_not_saved_as_a_holiday():
    def boom(url):
        raise TimeoutError("NSE slow")
    swing_jobs._one_day(date(2026, 3, 4), get=boom, today=date(2026, 12, 25))
    assert date(2026, 3, 4) not in swing_jobs._saved_days()


def test_a_day_with_no_rows_is_saved_as_a_holiday(monkeypatch):
    monkeypatch.setattr(nse_data, "_parse", lambda data, day=None: [])
    swing_jobs._one_day(date(2026, 3, 3), get=lambda url: b"old file", today=date(2026, 12, 25))
    assert date(2026, 3, 3) in swing_jobs._saved_days()


def test_a_share_whose_prices_stopped_gives_no_signal_today():
    old = _rising(n=600)
    new = _rising(n=700)
    swing_jobs.backtest(symbols=["OLD", "NEW"], prices_fn=lambda s: old if s == "OLD" else new, nifty=new["close"],
                        delivery_fn=lambda s: pd.Series(dtype=float), results_fn=lambda s: [])
    with closing(swing_jobs._connect()) as conn:
        syms = {r[0] for r in conn.execute("SELECT symbol FROM swing_signals")}
    assert "OLD" not in syms


def test_a_share_a_few_days_behind_nifty_still_signals():
    import pandas as pd
    share = _rising(n=700)
    nifty = _rising(n=703)["close"]                             # Nifty refreshed 3 trading days later
    calls = []
    import stock_research.swing as sw
    orig = sw.SETUPS["pullback"]
    sw.SETUPS["pullback"] = lambda df, r=frozenset(): pd.Series(True, index=df.index)
    try:
        swing_jobs.backtest(symbols=["AAA"], prices_fn=lambda s: share, nifty=nifty,
                            delivery_fn=lambda s: pd.Series(dtype=float), results_fn=lambda s: [])
    finally:
        sw.SETUPS["pullback"] = orig
    with closing(swing_jobs._connect()) as conn:
        assert conn.execute("SELECT symbol FROM swing_signals WHERE setup = 'pullback'").fetchall() == [("AAA",)]
