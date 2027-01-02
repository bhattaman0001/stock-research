"""The swing background jobs (one at a time): the delivery-% backfill from NSE's daily files, and the backtest of every setup on
every saved share. Results are saved in research.db: swing_stats (each setup's record) and swing_signals (the setups showing on
the last day). Research only; never places orders."""

import json
import threading
from contextlib import closing
from datetime import date, datetime, timedelta

import pandas as pd

from stock_research import swing

_SCHEMA = """
CREATE TABLE IF NOT EXISTS swing_stats (setup TEXT PRIMARY KEY, at TEXT, stats TEXT);
CREATE TABLE IF NOT EXISTS swing_picks (day TEXT, symbol TEXT, strategy TEXT, data TEXT, PRIMARY KEY (day, symbol, strategy));
"""
BACKFILL_DAYS = 5 * 252
RECENT_DELIVERY_DAYS = 15       # Find today's setups first fetches any of the last 15 weekdays' delivery files not saved yet

_lock = threading.Lock()
_job: dict = {"running": False, "kind": "", "done": 0, "total": 0, "current": "", "error": None}


def _connect():
    from stock_research import nse_data, storage
    return storage.connect(nse_data._SCHEMA, _SCHEMA)


def status() -> dict:
    return dict(_job)


# ---------------------------------------------------------------- delivery backfill

def _saved_days() -> set[date]:
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT DISTINCT day FROM nse_bhav UNION SELECT day FROM nse_missing").fetchall()
    return {date.fromisoformat(r[0]) for r in rows}


def _one_day(day: date, get=None, today: date | None = None) -> None:
    """One past day's NSE file into nse_bhav (closes and delivery), or the day remembered as having none. Not kept as a whole
    saved copy (about 300 KB a day), unlike nse_data.bhavcopy."""
    from stock_research import nse_data, nse_gateway
    if get is None:
        from stock_research import news
        get = lambda url: news._nse(url, False)
    nse_gateway.space()
    try:
        rows = nse_data._parse(get(nse_data.ARCHIVE.format(stamp=day.strftime("%d%m%Y"))), day)
    except Exception:
        return                                         # timeout, refusal, blocked: not a holiday, so the next run asks again
    with closing(_connect()) as conn, conn:           # an answer with no rows for this date is a holiday (NSE sends the day before's file)
        if rows:
            conn.executemany("INSERT OR REPLACE INTO nse_bhav VALUES (?, ?, ?, ?, ?, ?)",
                             [(day.isoformat(), r["symbol"], r["close"], r["traded_qty"], r["deliv_qty"], r["deliv_pct"]) for r in rows])
        else:
            conn.execute("INSERT OR IGNORE INTO nse_missing (day) VALUES (?)", (day.isoformat(),))


def backfill(days: int = BACKFILL_DAYS, today: date | None = None, get=None) -> int:
    """Fetch the past `days` weekdays' NSE files not saved yet (newest first). Returns how many were asked for."""
    today = today or date.today()
    have = _saved_days()
    want = [d.date() for d in pd.bdate_range(end=today - timedelta(days=1), periods=days)][::-1]
    want = [d for d in want if d not in have]
    _job.update(total=len(want))
    for n, d in enumerate(want, 1):
        _job.update(done=n - 1, current=d.isoformat())
        _one_day(d, get=get, today=today)
    _job.update(done=len(want))
    return len(want)


# ---------------------------------------------------------------- backtest

def _delivery(symbol: str) -> pd.Series:
    with closing(_connect()) as conn:
        df = pd.read_sql_query("SELECT day, deliv_pct FROM nse_bhav WHERE symbol = ? ORDER BY day", conn, params=(symbol,))
    return pd.Series(df["deliv_pct"].to_numpy(), index=pd.to_datetime(df["day"]), dtype=float)


_EMPTY_DELIVERY = pd.Series(dtype=float, index=pd.DatetimeIndex([]))


def _delivery_all() -> dict[str, pd.Series]:
    """Every share's delivery %, read in one query (the table has no index on symbol, so one query per share scans it ~500
    times); each Series is exactly what _delivery(symbol) returns."""
    with closing(_connect()) as conn:
        df = pd.read_sql_query("SELECT symbol, day, deliv_pct FROM nse_bhav ORDER BY symbol, day", conn)
    return {sym: pd.Series(g["deliv_pct"].to_numpy(), index=pd.to_datetime(g["day"]), dtype=float)
            for sym, g in df.groupby("symbol", sort=False)}


def _members() -> dict[str, str]:
    """Nifty 500 member -> its industry, from the saved index list."""
    from stock_research import storage
    with closing(storage.connect()) as conn:
        try:
            return dict(conn.execute("SELECT symbol, industry FROM index_members WHERE idx = 'nifty500'").fetchall())
        except Exception:
            return {}


def setups_backtest(frames: dict | None = None, nifty: pd.Series | None = None, prices_fn=None, delivery_fn=None) -> None:
    """Each Swing Setups strategy on Nifty 500 leaders, with the paper-trading rules, for each time limit: its record per period,
    saved as 'setup:<strategy>|<hold>' (old Plan 7/8 rows are dropped)."""
    from stock_research import market_data, swing_setups as ss
    if frames is None:
        backfill(days=RECENT_DELIVERY_DAYS)            # keep delivery % current for the delivery-surge strategy
        prices_fn = prices_fn or market_data.load_prices
        if delivery_fn is None:
            every = _delivery_all()
            delivery_fn = lambda s: every.get(s, _EMPTY_DELIVERY)
        frames = {}
        for sym in _members():
            df = prices_fn(sym)
            if df is not None and len(df) > swing.YEAR:
                dv = delivery_fn(sym)
                frames[sym] = df.join(dv.rename("deliv_pct"), how="left") if len(dv) else df
    nifty = nifty if nifty is not None else market_data.load_prices("^NSEI")["close"]
    _job.update(total=len(frames), current="preparing")
    prepared = {s: ss.prepare(df) for s, df in frames.items() if len(df) > swing.YEAR}
    ranks = ss.rs_ranks(prepared)
    found: dict[str, list] = {}
    latest: dict[str, dict] = {}                        # each strategy's most recent finished 10-day trade, for its chart example
    for n, (sym, ind) in enumerate(prepared.items()):
        _job.update(done=n, current=sym)
        lead = ss.leaders(ind, ranks[sym])
        for key, rule in ss.STRATEGIES.items():
            sig = rule(ind).fillna(False).astype(bool) & lead
            for hold in ss.HOLDS:
                ts = ss.trades(ind, sig, key, hold)
                found.setdefault(f"setup:{key}|{hold}", []).extend(ts)
                if hold == ss.HOLD and ts and (key not in latest or ts[-1]["signal_date"].isoformat() > latest[key]["day"]):
                    t = ts[-1]
                    latest[key] = {"symbol": sym, "day": t["signal_date"].isoformat(), "entry": t["entry"], "stop": t["stop"],
                                   "target": t["target"], "exit_day": t["exit_date"].isoformat(), "exit": t["exit"], "reason": t["reason"],
                                   "ret": t["ret"]}
    from stock_research import paper
    today = ss.today(frames, capital=paper.account()["total"])     # sized from the paper account, so a pick is its paper trade
    at = datetime.now().isoformat(timespec="seconds")
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM swing_picks")
        conn.executemany("INSERT OR REPLACE INTO swing_picks VALUES (?, ?, ?, ?)",
                         [(p["day"], p["symbol"], p["strategy"], json.dumps(p)) for p in today])
        conn.execute("DELETE FROM swing_stats")
        for key in (f"setup:{s}|{h}" for s in ss.STRATEGIES for h in ss.HOLDS):
            conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (key, at, json.dumps(swing.stats(found.get(key, []), nifty))))
        conn.executemany("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)",
                         [(f"example:{k}", at, json.dumps(v)) for k, v in latest.items()])
    _job.update(done=len(prepared))


def picks() -> list[dict]:
    """Today's saved Swing Setups picks (from the last backtest run), each with its trade plan."""
    with closing(_connect()) as conn:
        return [json.loads(r[0]) for r in conn.execute("SELECT data FROM swing_picks ORDER BY symbol, strategy")]


def setups_backtest_start(**kw) -> bool:
    return _start("backtest", lambda **k: setups_backtest(**k), **kw)


def _start(kind: str, fn, **kw) -> bool:
    with _lock:
        if _job["running"]:
            return False
        _job.update(running=True, kind=kind, done=0, total=0, current="", error=None)

    def work():
        try:
            fn(**kw)
        except Exception as exc:
            _job["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        finally:
            _job["running"] = False
    threading.Thread(target=work, name=f"swing-{kind}", daemon=True).start()
    return True


# ---------------------------------------------------------------- reading the results

def stats_rows() -> list[dict]:
    """Every saved variant: key 'setup|variant|plan|hold' split out, with its record."""
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT setup, at, stats FROM swing_stats").fetchall()
    out = []
    for key, at, js in rows:
        parts = key.split("|")
        r = {"key": key, "at": at, "stats": json.loads(js)}
        if len(parts) == 4:
            r.update(setup=parts[0], variant=parts[1], plan=parts[2], hold=int(parts[3]))
        out.append(r)
    return out




def tested_start() -> bool:
    """The one 10-year test of the two published strategies, in the background."""
    from stock_research import tested
    return _start("tested", lambda **k: tested.run_test())


def course_start() -> bool:
    """The course-ideas intraday test on the Nifty 100, in the background."""
    from stock_research import history, practice, scanner
    return _start("course", lambda **k: practice.course_test(history.test_symbols([m["symbol"] for m in scanner.members("nifty100")])))


def picker_start() -> bool:
    """The intraday picker test on the Nifty 100's saved 5-minute prices, in the background."""
    from stock_research import history, picker_test, scanner

    def job(**k):                                        # the member list is read inside the job: a failed fetch is its error
        members = scanner.members("nifty100")
        return picker_test.run(history.test_symbols([m["symbol"] for m in members]),
                               {m["symbol"]: m["industry"] for m in members})
    return _start("picker", job)


def search_start() -> bool:
    """The intraday rules search on the Nifty 100's saved 5-minute prices, in the background; the member list is read inside
    the job, so a failed fetch shows as the job's error, not on the page."""
    from stock_research import history, rules_search, scanner
    return _start("search", lambda **k: rules_search.run(history.test_symbols([m["symbol"] for m in scanner.members("nifty100")])))


def options_start() -> bool:
    """The estimated options test on the saved Nifty bars, in the background."""
    from stock_research import options
    return _start("options", lambda **k: options.estimated_test())
