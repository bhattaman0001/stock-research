"""The swing background jobs: delivery backfill, the full backtest, and today's signals."""

import threading
import time
from datetime import date

import numpy as np
import pandas as pd

from stock_research import nse_data, swing_jobs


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




def _rising(n=700, start="2016-01-01", seed=0):
    idx = pd.bdate_range(start, periods=n)
    rng = np.random.default_rng(seed)
    c = pd.Series(np.linspace(100, 300, n) + 6 * np.sin(np.arange(n) / 3) + rng.normal(0, 1, n), index=idx)
    return pd.DataFrame({"open": c.shift(1).fillna(c), "high": c + 3, "low": c - 3, "close": c, "volume": 1000.0 + 500 * (np.arange(n) % 3)}, index=idx)


MEMBERS = {"AAA": "Banks", "BBB": "Banks", "CCC": "Banks", "DDD": "Banks"}


















def test_a_network_error_is_not_saved_as_a_holiday():
    def boom(url):
        raise TimeoutError("NSE slow")
    swing_jobs._one_day(date(2026, 3, 4), get=boom, today=date(2026, 12, 25))
    assert date(2026, 3, 4) not in swing_jobs._saved_days()


def test_a_day_with_no_rows_is_saved_as_a_holiday(monkeypatch):
    monkeypatch.setattr(nse_data, "_parse", lambda data, day=None: [])
    swing_jobs._one_day(date(2026, 3, 3), get=lambda url: b"old file", today=date(2026, 12, 25))
    assert date(2026, 3, 3) in swing_jobs._saved_days()








CAL = [{"symbol": "TODAY", "purpose": "Financial Results", "date": "29-Dec-2026"},
       {"symbol": "AAA", "purpose": "Financial Results", "date": "30-Dec-2026"},
       {"symbol": "BBB", "purpose": "Financial Results/Dividend", "date": "05-Jan-2027"},
       {"symbol": "CCC", "purpose": "Other business matters", "date": "30-Dec-2026"},
       {"symbol": "DDD", "purpose": "Financial Results", "date": "31-Dec-2026"}]






def test_a_second_job_is_refused_while_one_runs(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(swing_jobs, "setups_backtest", lambda **k: gate.wait(2))
    assert swing_jobs.setups_backtest_start() is True
    assert swing_jobs.setups_backtest_start() is False
    gate.set(); _wait()
