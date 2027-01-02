"""Years of intraday history in a separate bars.db (Plan 19)."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import config, history, intraday


def _day(d, price=100.0, n=75):
    idx = pd.date_range(f"{d} 09:15", periods=n, freq="5min")
    c = price + np.arange(n) * 0.05
    return pd.DataFrame({"open": c, "high": c + 0.1, "low": c - 0.1, "close": c + 0.02, "volume": 1000.0}, index=idx)


def test_save_and_load_round_trip_exactly():
    b = _day("2021-03-01", 1263.3)
    history.save("INFY", date(2021, 3, 1), "aeron7", b)
    got = history.load("INFY")
    pd.testing.assert_frame_equal(got, b, check_freq=False)


def test_tests_never_touch_the_real_bars_db():
    assert config.BARS_DB != config.DATA_DIR / "bars.db" or "tmp" in str(config.BARS_DB)


def test_load_5m_joins_history_and_saved_days_in_order():
    history.save("INFY", date(2021, 3, 1), "aeron7", _day("2021-03-01", 1263.0))
    intraday.save_5m("INFY", get=lambda s: _day("2026-12-30", 1600.0))
    df = intraday.load_5m("INFY")
    assert sorted(set(df.index.date)) == [date(2021, 3, 1), date(2026, 12, 30)] and df.index.is_monotonic_increasing


def test_on_a_shared_day_the_apps_own_bars_win():
    history.save("INFY", date(2026, 12, 30), "aeron7", _day("2026-12-30", 1.0))
    intraday.save_5m("INFY", get=lambda s: _day("2026-12-30", 1600.0))
    df = intraday.load_5m("INFY")
    assert len(df) == 75 and df["open"].iloc[0] == 1600.0


def test_load_5m_unchanged_without_history():
    intraday.save_5m("INFY", get=lambda s: _day("2026-12-30", 1600.0))
    pd.testing.assert_frame_equal(intraday.load_5m("INFY"), _day("2026-12-30", 1600.0), check_freq=False)


# ---- Task 2: minutes to checked 5-minute bars

NIFTY_TXT = "Epoch,Timestamp,Open,High,Low,Close\n" + "".join(
    f"0,2021-03-01T{9 + (15 + k) // 60:02d}:{(15 + k) % 60:02d}:00,{100 + k},{100.5 + k},{99.5 + k},{100.2 + k}\n" for k in range(375))


def _aeron(day="20210301", sym="INFY", n=375, start_min=16, price=100.0, extra=""):
    rows = [f"{sym},{day},09:08,1,1,1,1,5,0\n"]                               # pre-open row
    for k in range(n):
        m = start_min + k
        rows.append(f"{sym},{day},{9 + m // 60:02d}:{m % 60:02d},"                 # m minutes after 09:00
                    f"{price + k},{price + k + 0.5},{price + k - 0.5},{price + k + 0.2},10,0\n")
    return "".join(rows) + extra


def test_nifty_minute_stamps_are_starts():
    m = history.parse_nifty(NIFTY_TXT)
    assert m.index[0] == pd.Timestamp("2021-03-01 09:15") and m["open"].iloc[0] == 100


def test_aeron_stamps_shift_back_one_minute_and_pre_open_and_1530_go():
    m = history.parse_aeron(_aeron(n=376))                                     # 09:16 … 15:31 end stamps
    assert m.index[0] == pd.Timestamp("2021-03-01 09:15") and m["open"].iloc[0] == 100.0
    assert m.index[-1] == pd.Timestamp("2021-03-01 15:29")
    assert (m.index.time >= pd.Timestamp("09:15").time()).all()


def test_duplicate_minutes_keep_one():
    dup = _aeron(n=10) + "INFY,20210301,09:16,100,100.5,99.5,100.2,10,0\n"
    assert history.parse_aeron(dup).index.is_unique


def test_five_minute_bars_have_the_right_values():
    days = history.to_5m(history.parse_nifty(NIFTY_TXT))
    b = days[date(2021, 3, 1)]
    assert len(b) == 75 and b.index[0] == pd.Timestamp("2021-03-01 09:15")
    first = b.iloc[0]
    assert (first["open"], first["high"], first["low"], first["close"]) == (100, 104.5, 99.5, 104.2)


def test_a_short_day_is_left_out():
    m = history.parse_nifty("Epoch,Timestamp,Open,High,Low,Close\n" + NIFTY_TXT.split("\n", 1)[1].split("\n")[0] + "\n")
    assert history.to_5m(m) == {}


def _days(n, ratio=1.0, start="2021-03-01"):
    out = {}
    for d in pd.bdate_range(start, periods=n).date:
        idx = pd.date_range(f"{d} 09:15", periods=75, freq="5min")
        out[d] = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0}, index=idx)
    daily = pd.DataFrame({"close": [100.0 * ratio] * n}, index=pd.to_datetime(list(out)))
    return out, daily


def test_days_matching_the_daily_close_are_kept_as_they_are():
    days, daily = _days(3)
    kept, left, stretches = history.align("X", days, daily)
    assert len(kept) == 3 and left == [] and stretches == []


def test_a_steady_ratio_over_3_days_is_scaled_and_reported():
    days, daily = _days(5, ratio=0.5)                                          # raw prices before a 1:1 bonus
    kept, left, stretches = history.align("X", days, daily)
    assert len(kept) == 5 and left == []
    d0 = min(kept)
    assert kept[d0]["close"].iloc[-1] == pytest.approx(50.0) and kept[d0]["volume"].iloc[0] == pytest.approx(2000.0)
    assert stretches == [{"symbol": "X", "from": "2021-03-01", "to": "2021-03-05", "ratio": pytest.approx(0.5), "days": 5}]


def test_a_one_off_mismatch_is_left_out():
    days, daily = _days(5)
    daily.iloc[2] = 102.0                                                      # 2% off on one day
    kept, left, _ = history.align("X", days, daily)
    assert len(kept) == 4 and left == [{"day": "2021-03-03", "reason": "daily_mismatch"}]


def test_a_day_without_a_daily_price_is_left_out():
    days, daily = _days(3)
    kept, left, _ = history.align("X", days, daily.iloc[:2])
    assert len(kept) == 2 and left[0]["reason"] == "no_daily"


# ---- Task 3: listing, approved download, import

def _tree(paths):
    return {"tree": [{"path": p, "type": "blob", "size": 100} for p in paths], "truncated": False}


SHARE_PATHS = ["2017/APR/NIFTY50_APR2017/NIFTY50_APR2017/INFY.txt", "2017/APR/NIFTY50_APR2017/NIFTY50_APR2017/INFY_F1.txt",
               "2017/CRUDEOIL_F1/CRUDEOIL_F1.txt", "2021/MAR/01MAR/01MAR/INFY.txt", "2021/MAR/01MAR/01MAR/TATAGLOBAL.txt",
               "2021/MAR/01MAR/01MAR/NOTWANTED.txt", "2021/MAR/01MAR/01MAR/NIFTY.txt", "README.md"]


def test_listing_keeps_wanted_share_files_in_both_folder_shapes_and_skips_futures():
    got = history.listing("shares", tree=lambda: _tree(SHARE_PATHS), wanted={"INFY", "TATACONSUM"},
                          ren={"TATAGLOBAL": "TATACONSUM"})
    assert [(f["path"], f["symbol"]) for f in got] == [
        ("2017/APR/NIFTY50_APR2017/NIFTY50_APR2017/INFY.txt", "INFY"), ("2021/MAR/01MAR/01MAR/INFY.txt", "INFY"),
        ("2021/MAR/01MAR/01MAR/NIFTY.txt", "^NSEI"), ("2021/MAR/01MAR/01MAR/TATAGLOBAL.txt", "TATACONSUM")]


def test_listing_the_nifty_keeps_only_1_minute_files():
    got = history.listing("nifty", tree=lambda: _tree(["1min/2017/NIFTY50_1min_2017.csv", "15sec/2026/x.csv", "README.md"]))
    assert [f["path"] for f in got] == ["1min/2017/NIFTY50_1min_2017.csv"]


def test_download_skips_files_already_there_and_counts_a_failure_without_stopping(tmp_path):
    files = [{"path": "a/INFY.txt", "size": 3, "symbol": "INFY"}, {"path": "b/TCS.txt", "size": 3, "symbol": "TCS"}]
    (config.IMPORTS_DIR / "shares" / "a").mkdir(parents=True)
    (config.IMPORTS_DIR / "shares" / "a" / "INFY.txt").write_text("old")
    def get(url):
        raise ConnectionError("no")
    assert history.download("shares", files, get=get) == {"downloaded": 0, "kept": 1, "failed": 1}


def test_download_needs_the_listing_and_a_yes():
    with pytest.raises(PermissionError):
        history.main(["download", "shares"])


def test_import_saves_kept_days_under_current_names_and_writes_a_report(monkeypatch):
    from stock_research import market_data
    root = config.IMPORTS_DIR / "shares" / "2021/MAR/01MAR/01MAR"
    root.mkdir(parents=True)
    (root / "TATAGLOBAL.txt").write_text(_aeron(sym="TATAGLOBAL", n=375))
    files = [{"path": "2021/MAR/01MAR/01MAR/TATAGLOBAL.txt", "size": 1, "symbol": "TATACONSUM"}]
    daily = pd.DataFrame({"close": [100 + 374 + 0.2]}, index=pd.to_datetime(["2021-03-01"]))
    monkeypatch.setattr(market_data, "load_prices", lambda s: daily if s == "TATACONSUM" else pd.DataFrame())
    rep = history.import_source("shares", files)
    assert history.symbols() == ["TATACONSUM"] and rep["symbols"] == 1 and rep["days_kept"] == 1
    assert rep["left_out"] == {} and history.runs()[0]["source"] == "shares"


# ---- Task 4: history days in the tests

def test_periods_split_at_gaps_longer_than_a_week():
    days = [date(2023, 2, 27), date(2023, 2, 28), date(2026, 10, 5), date(2026, 10, 6)]
    assert history.periods(days) == [["2023-02-27", "2023-02-28"], ["2026-10-05", "2026-10-06"]]
    assert history.periods([]) == []


def test_jobs_include_shares_that_exist_only_in_the_history(monkeypatch):
    from stock_research import scanner, swing_jobs
    got = {}
    monkeypatch.setattr(scanner, "members", lambda k: [{"symbol": "INFY", "industry": "IT"}])
    monkeypatch.setattr(history, "symbols", lambda: ["INFY", "HDFC", "^NSEI"])
    monkeypatch.setattr(swing_jobs, "_start", lambda kind, fn, **k: got.setdefault(kind, fn) and True)
    assert history.test_symbols(["INFY"]) == ["HDFC", "INFY"]                  # index symbols stay out
    for start in (swing_jobs.picker_start, swing_jobs.search_start, swing_jobs.course_start):
        start()
    assert set(got) == {"picker", "search", "course"}


def test_a_month_held_both_as_a_bundle_and_as_day_folders_uses_only_the_day_folders():
    paths = ["2021/MAR/B/B/INFY.txt", "2021/MAR/01MAR/01MAR/INFY.txt", "2019/JAN/B/B/INFY.txt"]
    got = history.listing("shares", tree=lambda: _tree(paths), wanted={"INFY"}, ren={})
    assert [f["path"] for f in got] == ["2019/JAN/B/B/INFY.txt", "2021/MAR/01MAR/01MAR/INFY.txt"]


# ---- faster downloads: one kept-open connection per worker, 16 workers

def test_one_connection_is_reused_for_many_files(monkeypatch):
    import http.client
    made = []

    class Resp:
        status = 200
        def read(self):
            return b"data"

    class Conn:
        def __init__(self, host, timeout=None, context=None):
            made.append(host)
        def request(self, method, path, headers=None):
            self.path = path
        def getresponse(self):
            return Resp()
        def close(self):
            pass
    monkeypatch.setattr(http.client, "HTTPSConnection", Conn)
    get = history._Raw()
    for p in ("a/1.txt", "a/2.txt", "a/3.txt"):
        assert get(f"https://raw.githubusercontent.com/{history.REPOS['shares']}/main/{p}") == b"data"
    assert made == ["raw.githubusercontent.com"]                  # one handshake, three files


def test_a_failed_reply_raises_and_a_broken_connection_is_replaced(monkeypatch):
    import http.client
    made = []

    class Resp:
        def __init__(self, status): self.status = status
        def read(self): return b""

    class Conn:
        def __init__(self, host, timeout=None, context=None):
            made.append(1)
            self.n = len(made)
        def request(self, method, path, headers=None):
            if self.n == 1:
                raise ConnectionResetError("dropped")
        def getresponse(self):
            return Resp(404)
        def close(self):
            pass
    monkeypatch.setattr(http.client, "HTTPSConnection", Conn)
    get = history._Raw()
    with pytest.raises(OSError):
        get("https://raw.githubusercontent.com/x/main/a.txt")      # a dropped connection is reopened once, then the 404 raises
    assert len(made) == 2


def test_download_runs_16_workers_by_default(monkeypatch):
    seen = {}
    import concurrent.futures as cf
    real = cf.ThreadPoolExecutor
    monkeypatch.setattr(cf, "ThreadPoolExecutor", lambda n: seen.setdefault("n", n) and real(n))
    history.download("shares", [{"path": "a/X.txt", "size": 1, "symbol": "X"}], get=lambda u: b"x")
    assert seen["n"] == history.WORKERS == 16


def test_a_file_appears_only_when_complete():
    files = [{"path": "a/X.txt", "size": 1, "symbol": "X"}]
    def get(url):
        raise ConnectionError("dropped mid-way")
    history.download("shares", files, get=get)
    root = config.IMPORTS_DIR / "shares" / "a"
    assert not (root / "X.txt").exists() and not list(root.glob("*.part")) if root.exists() else True
    history.download("shares", files, get=lambda u: b"full")
    assert (root / "X.txt").read_bytes() == b"full" and not list(root.glob("*.part"))


def test_a_row_with_a_garbled_number_is_skipped_not_fatal():
    bad = _aeron(n=20) + "INFY,20210301,09:40,-1.#R,1,1,1,10,0\nINFY,20210301,09:41,nan,1,1,1,10,0\n"
    m = history.parse_aeron(bad)
    assert len(m) == 20 and m["open"].notna().all()
