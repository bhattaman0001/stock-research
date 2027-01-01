"""Speed fixes: each faster path must give exactly the same results as the path it replaces."""

from contextlib import closing
from datetime import datetime

import pandas as pd
import pytest

from stock_research import swing_jobs


def _bhav(rows):
    with closing(swing_jobs._connect()) as conn, conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(nse_bhav)")]
        for sym, day, dp in rows:
            vals = {c: None for c in cols} | {"symbol": sym, "day": day, "deliv_pct": dp}
            conn.execute(f"INSERT OR REPLACE INTO nse_bhav ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                         [vals[c] for c in cols])


def test_delivery_read_once_equals_one_read_per_share():
    _bhav([("A", "2026-12-29", 40.0), ("A", "2026-12-30", 45.5), ("B", "2026-12-30", 20.0), ("A", "2026-12-28", 38.0)])
    allv = swing_jobs._delivery_all()
    for sym in ("A", "B", "NONE"):
        one = swing_jobs._delivery(sym)
        pd.testing.assert_series_equal(allv.get(sym, swing_jobs._EMPTY_DELIVERY), one, check_names=False)


def test_find_setups_no_longer_reads_delivery_share_by_share(monkeypatch):
    from stock_research import market_data, swing_setups as ss
    monkeypatch.setattr(swing_jobs, "_delivery", lambda s: pytest.fail("should read the table once"))
    monkeypatch.setattr(swing_jobs, "backfill", lambda **k: 0)
    monkeypatch.setattr(swing_jobs, "_members", lambda: {"A": "x"})
    from tests.test_swing_setups import _frame
    monkeypatch.setattr(market_data, "load_prices", lambda s: _frame())
    swing_jobs.setups_backtest(nifty=_frame(seed=9)["close"])


# ---- parallel downloads keep the same results and the same order

def test_collector_keeps_the_failed_order_when_run_in_parallel():
    import time
    from stock_research import practice
    def save(s):
        time.sleep({"BAD1": 0.2, "A": 0.0, "BAD2": 0.0}[s] if s in ("BAD1", "A", "BAD2") else 0)
        if s.startswith("BAD"):
            raise ConnectionError("no")
        return 1
    out = practice.collect_5m(datetime(2026, 12, 31, 16, 0), members_fn=lambda: ["BAD1", "A", "BAD2"], save_fn=save)
    assert out["failed"] == ["BAD1", "BAD2"] and out["saved"] == 2                      # A and ^NSEI


def test_parallel_saves_into_the_real_store_never_lose_a_share():
    from concurrent.futures import ThreadPoolExecutor
    from stock_research import intraday as it
    from tests.test_intraday import _five
    syms = [f"S{i}" for i in range(12)]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda s: it.save_5m(s, get=lambda _s: _five(20)), syms))
    assert all(len(set(it.load_5m(s).index.date)) == 20 for s in syms)


def test_course_test_failed_order_is_kept_with_parallel_downloads():
    from stock_research import practice
    from tests.test_practice import _course_inputs
    bars_fn, daily_fn, nifty = _course_inputs()
    def flaky(sym):
        if sym.startswith("BAD"):
            raise ConnectionError("no")
        return bars_fn(sym)
    out = practice.course_test(["BAD2", "A", "BAD1", "B"], bars_fn=flaky, daily_fn=daily_fn, nifty=nifty, capital=100_000)
    assert out["failed"] == ["BAD2", "BAD1"]
    seq = practice.course_test(["A", "B"], bars_fn=bars_fn, daily_fn=daily_fn, nifty=nifty, capital=100_000)
    assert out["runs"] == seq["runs"]


def test_ten_year_test_updates_old_members_in_parallel_then_loads_in_order(monkeypatch):
    import threading
    from stock_research import market_data, tested
    from tests.test_tested import _trend
    threads = set()
    def update(s):
        threads.add(threading.get_ident())
        if s == "GONE":
            raise ConnectionError("no")
    monkeypatch.setattr(market_data, "update_prices", update)
    monkeypatch.setattr(market_data, "load_prices", lambda s: pd.DataFrame() if s == "GONE" else _trend(0.0, 0.01, start="2016-12-26"))
    fr, missing = tested._pit_universe({"C", "GONE", "A", "B"})
    assert list(fr) == ["A", "B", "C"] and missing == ["GONE"]


def _slow(seconds, fn):
    import time
    def inner(*a):
        time.sleep(seconds)
        return fn(*a)
    return inner


def test_collector_downloads_run_in_parallel():
    import time
    from stock_research import practice
    t = time.time()
    practice.collect_5m(datetime(2026, 12, 31, 16, 0), members_fn=lambda: [f"S{i}" for i in range(5)],
                        save_fn=_slow(0.3, lambda s: 1))                                 # 6 downloads of 0.3 s each
    assert time.time() - t < 1.0


def test_course_test_downloads_run_in_parallel():
    import time
    from stock_research import practice
    from tests.test_practice import _course_inputs
    bars_fn, daily_fn, nifty = _course_inputs()
    syms = [f"S{i}" for i in range(6)]
    t = time.time()
    practice.course_test(syms, bars_fn=bars_fn, daily_fn=daily_fn, nifty=nifty, capital=100_000)
    plain = time.time() - t
    t = time.time()
    practice.course_test(syms, bars_fn=_slow(0.3, bars_fn), daily_fn=daily_fn, nifty=nifty, capital=100_000)
    assert time.time() - t - plain < 1.0                                                 # one at a time would add 1.8 s


def test_ten_year_test_updates_run_in_parallel(monkeypatch):
    import time
    from stock_research import market_data, tested
    from tests.test_tested import _trend
    monkeypatch.setattr(market_data, "update_prices", _slow(0.3, lambda s: 0))
    monkeypatch.setattr(market_data, "load_prices", lambda s: _trend(0.0, 0.01, start="2016-12-26"))
    t = time.time()
    tested._pit_universe({f"S{i}" for i in range(6)})
    assert time.time() - t < 1.0
