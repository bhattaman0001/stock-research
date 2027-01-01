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


# ---- Swing page: every share's prices in one read

def test_one_read_for_many_shares_equals_one_read_each():
    from stock_research import market_data as md
    from tests.test_market_data import _bars
    md.upsert_prices("A", _bars([100.0, 101.0, 0.5, 0.5, 102.0, 103.0, 104.0], end="2026-12-30"))   # a glitch bar
    md.upsert_prices("MOTILALOFS", _bars([1200.0] * 5, end="2023-12-29"))                          # an adjusted share
    md.upsert_prices("MOTILALOFS", _bars([300.0] * 5, end="2024-01-05"))
    many = md.load_prices_many(["A", "MOTILALOFS", "NONE"])
    for s in ("A", "MOTILALOFS"):
        pd.testing.assert_frame_equal(many[s], md.load_prices(s))
    assert "NONE" not in many


def test_swing_page_reads_all_shares_at_once(monkeypatch):
    from stock_research import market_data, scanner, swing_view
    monkeypatch.setattr(scanner, "members", lambda key: [{"symbol": "A"}, {"symbol": "B"}])
    monkeypatch.setattr(market_data, "load_prices", lambda s: pytest.fail("one read per share") if s != "^NSEI" else pd.DataFrame())
    monkeypatch.setattr(market_data, "load_prices_many", lambda syms: {s: pd.DataFrame({"close": [1.0]},
                                                                                        index=pd.to_datetime(["2026-12-30"])) for s in syms})
    swing_view._tested_frames.clear()
    frames, _ = swing_view._tested_frames()
    swing_view._tested_frames.clear()
    assert set(frames) == {"A", "B"}


def test_rsi2_list_and_model_check_are_not_redone_on_every_click(monkeypatch):
    from stock_research import assistant, swing_view, tested
    counts = {"rsi": 0, "models": 0}
    real = tested.rsi2_signals
    monkeypatch.setattr(tested, "rsi2_signals", lambda df: counts.__setitem__("rsi", counts["rsi"] + 1) or real(df))
    monkeypatch.setattr(assistant, "chat_models", lambda: counts.__setitem__("models", counts["models"] + 1) or ["m"])
    from tests.test_tested import RISE, _prices
    monkeypatch.setattr(swing_view, "_tested_frames", lambda: ({"DIP": _prices(RISE + [206, 203, 195])}, pd.Series(dtype=float)))
    first = swing_view._fired_now()
    again = swing_view._fired_now()
    assert first == again == ["DIP"] and counts["rsi"] == 1
    from stock_research import app
    app._models_cached.clear()
    app._models_cached(); app._models_cached()
    assert counts["models"] == 1


def test_rsi2_list_always_matches_the_prices_on_the_page(monkeypatch):
    from stock_research import swing_view
    from tests.test_tested import RISE, _prices
    fired_day = {"DIP": _prices(RISE + [206, 203, 195])}                              # fires on the last close
    next_day = {"DIP": _prices(RISE + [206, 203, 195, 210], end="2026-12-31")}        # new prices: no longer fires
    monkeypatch.setattr(swing_view, "_tested_frames", lambda: (fired_day, pd.Series(dtype=float)))
    assert swing_view._fired_now() == ["DIP"]
    monkeypatch.setattr(swing_view, "_tested_frames", lambda: (next_day, pd.Series(dtype=float)))
    assert swing_view._fired_now() == []                                              # refreshed with the prices, not 10 min later


# ---- batch 2: same results, measured against golden copies recorded from the code before the change

def test_replay_gives_exactly_the_golden_results():
    import json
    from pathlib import Path
    import numpy as np
    from stock_research import intraday as it
    gold = json.loads((Path(__file__).parent / "fixtures" / "replay_golden.json").read_text())
    by_seed = {}
    for g in gold:
        by_seed.setdefault(g["seed"], []).append(g)
    for seed, items in list(by_seed.items())[:120]:
        r = np.random.default_rng(seed)
        n = 80
        idx = pd.bdate_range(end="2026-12-30", periods=n)
        c = 1000 * np.exp(np.cumsum(r.normal(0, 0.015, n)))
        daily = pd.DataFrame({"open": c * (1 + r.normal(0, .003, n)), "high": c * (1 + abs(r.normal(0, .01, n))),
                              "low": c * (1 - abs(r.normal(0, .01, n))), "close": c, "volume": 1e6}, index=idx)
        bi = pd.date_range("2026-12-31 09:15", "2026-12-31 15:29", freq="1min")
        bc = c[-1] * np.exp(np.cumsum(r.normal(0, 0.0012, len(bi))))
        o = np.r_[c[-1] * (1 + r.normal(0, 0.006)), bc[:-1]]
        bars = pd.DataFrame({"open": o, "high": np.maximum(o, bc) * (1 + abs(r.normal(0, .0006, len(bi)))),
                             "low": np.minimum(o, bc) * (1 - abs(r.normal(0, .0006, len(bi)))), "close": bc,
                             "volume": r.integers(100, 5000, len(bi)).astype(float)}, index=bi)
        ok, lv = it.volume_ok(bars), it.levels(daily)
        plans = {p["strategy"]: p for p in it.plans("X", daily, 100_000, shorts=True)}
        for g in items:
            p = plans[g["strategy"]]
            res = it.replay(p, bars, p["prev_close"], vol_ok=ok if g["vol"] else None, skip_levels=lv if g["skip"] else None)
            res.pop("r_gross", None)                          # added by Plan 18; every older field must stay identical
            assert {k: (round(x, 9) if isinstance(x, float) else x) for k, x in res.items()} == g["res"], (seed, g["strategy"])


def test_replay_is_faster():
    import time
    from stock_research import intraday as it
    from tests.test_intraday import _bars, _flat_open, _plan
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8)])                             # enters 9:30, held to 15:15
    p = _plan("orb")
    t = time.time()
    for _ in range(200):
        it.replay(p, b, prev_close=100.0)
    assert time.time() - t < 0.8                                                       # was ~2.3 s for 200 full-day replays


def test_member_lists_and_check_match_the_golden_copy_and_are_fast():
    import json, time
    from datetime import date
    from pathlib import Path
    from stock_research import members
    gold = json.loads((Path(__file__).parent / "fixtures" / "members_golden.json").read_text())
    today = set((Path(__file__).parent / "fixtures" / "nifty200_2026-12-31.txt").read_text().split())
    for d, names in gold["members"].items():
        assert sorted(members.members_on(date.fromisoformat(d), today)) == names
    t = time.time()
    out = members.check(today, [date(y, m, 1) for y in range(2017, 2027) for m in (6, 12)])
    assert out == gold["check"] and time.time() - t < 0.8                              # was ~3.3 s


def test_saved_history_reads_the_same_frames_faster():
    import time
    from io import StringIO
    from stock_research import intraday as it
    from tests.test_intraday import _five
    it.save_5m("ABC", get=lambda s: _five(60))
    def old(symbol):                                                                   # the read before this change
        from contextlib import closing
        from stock_research import storage
        with closing(storage.connect(it._SCHEMA_5M)) as conn:
            rows = conn.execute("SELECT data FROM bars_5m WHERE symbol = ? ORDER BY day", (symbol,)).fetchall()
        return pd.concat([pd.read_json(StringIO(r[0]), orient="split") for r in rows]).sort_index()
    new = it.load_5m("ABC")
    pd.testing.assert_frame_equal(new, old("ABC"), check_dtype=False)                  # the same values, every bar
    assert all(new[c].dtype == "float64" for c in ("open", "high", "low", "close"))    # prices stay decimals (the old reader
                                                                                       # turned all-round prices into integers)
    t = time.time(); old("ABC"); slow = time.time() - t
    t = time.time(); it.load_5m("ABC"); fast = time.time() - t
    assert fast < slow / 2
