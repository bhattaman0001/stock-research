"""The swing background jobs (one at a time): the delivery-% backfill from NSE's daily files, and the backtest of every setup on
every saved share. Results are saved in research.db: swing_stats (each setup's record) and swing_signals (the setups showing on
the last day). Research only; never places orders."""

import json
import threading
from contextlib import closing
from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd

from stock_research import swing

_SCHEMA = """
CREATE TABLE IF NOT EXISTS swing_stats (setup TEXT PRIMARY KEY, at TEXT, stats TEXT);
CREATE TABLE IF NOT EXISTS swing_signals (day TEXT, setup TEXT, symbol TEXT, close REAL, atr REAL, PRIMARY KEY (day, setup, symbol));
"""
BACKFILL_DAYS = 5 * 252
STALE_DAYS = 7                  # a share's prices may lag Nifty's by a refresh or two; a week behind means they stopped
RISK = 0.01                     # of the capital you set in your investor profile, lost if the stop is hit

_lock = threading.Lock()
_job: dict = {"running": False, "kind": "", "done": 0, "total": 0, "current": "", "error": None}


def _connect():
    from stock_research import nse_data, storage
    conn = storage.connect()
    conn.executescript(nse_data._SCHEMA)
    conn.executescript(_SCHEMA)
    return conn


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

def _symbols() -> list[str]:
    from stock_research import market_data
    with closing(market_data._connect()) as conn:
        return [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM prices WHERE symbol NOT LIKE '^%'").fetchall()]


def _delivery(symbol: str) -> pd.Series:
    with closing(_connect()) as conn:
        df = pd.read_sql_query("SELECT day, deliv_pct FROM nse_bhav WHERE symbol = ? ORDER BY day", conn, params=(symbol,))
    return pd.Series(df["deliv_pct"].to_numpy(), index=pd.to_datetime(df["day"]), dtype=float)


def _results(symbol: str) -> list[datetime]:
    """Results filing dates. The time is not stored, so each counts as filed after the close: public from the next trading day
    (never earlier than it really was)."""
    from stock_research import storage
    with closing(storage.connect()) as conn:
        rows = conn.execute("SELECT DISTINCT published FROM documents WHERE symbol = ? AND doc_type = 'results' AND published <> ''", (symbol,)).fetchall()
    return [datetime.combine(date.fromisoformat(r[0][:10]), time(23, 59)) for r in rows if len(r[0]) >= 10]


def backtest(symbols=None, prices_fn=None, nifty=None, delivery_fn=None, results_fn=None) -> None:
    """Every setup on every share: the trades it would have made, its record per period, and the setups showing on the last day."""
    from stock_research import market_data
    prices_fn = prices_fn or market_data.load_prices
    delivery_fn, results_fn = delivery_fn or _delivery, results_fn or _results
    nifty = nifty if nifty is not None else market_data.load_prices("^NSEI")["close"]
    symbols = symbols if symbols is not None else _symbols()
    trades = {k: [] for k in swing.SETUPS}
    signals = []
    last_day = nifty.index.max() - pd.Timedelta(days=STALE_DAYS)   # prices stopped before this (suspended, delisted): no signal "today"
    _job.update(total=len(symbols))
    for n, sym in enumerate(symbols):
        _job.update(done=n, current=sym)
        df = prices_fn(sym)
        if df is None or len(df) < 30:
            continue
        dv = delivery_fn(sym)
        if len(dv):
            df = df.join(dv.rename("deliv_pct"), how="left")
        ind = swing.indicators(df)
        res = swing.public_days(results_fn(sym), ind.index)
        for name, rule in swing.SETUPS.items():
            sig = rule(ind, res).fillna(False).astype(bool)
            trades[name] += swing.simulate(ind, sig)
            if sig.iloc[-1] and ind.index[-1] >= last_day:
                signals.append((ind.index[-1].date().isoformat(), name, sym, float(ind["close"].iloc[-1]), float(ind["atr"].iloc[-1])))
    at = datetime.now().isoformat(timespec="seconds")
    with closing(_connect()) as conn, conn:
        for name, ts in trades.items():
            conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (name, at, json.dumps(swing.stats(ts, nifty))))
        conn.execute("DELETE FROM swing_signals")
        conn.executemany("INSERT OR REPLACE INTO swing_signals VALUES (?, ?, ?, ?, ?)", signals)
    _job.update(done=len(symbols))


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


def backfill_start(**kw) -> bool:
    return _start("backfill", lambda **k: backfill(**k), **kw)


def backtest_start(**kw) -> bool:
    return _start("backtest", lambda **k: backtest(**k), **kw)


# ---------------------------------------------------------------- reading the results

def stats_rows() -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT setup, at, stats FROM swing_stats").fetchall()
    order = list(swing.SETUPS)
    return sorted(({"setup": s, "at": at, "stats": json.loads(js)} for s, at, js in rows), key=lambda r: order.index(r["setup"]) if r["setup"] in order else 99)


def _nse_close(symbol: str, day: str) -> float | None:
    with closing(_connect()) as conn:
        row = conn.execute("SELECT close FROM nse_bhav WHERE symbol = ? AND day = ?", (symbol, day)).fetchone()
    return row[0] if row else None


def _capital() -> float | None:
    from stock_research import allocation
    return allocation.profile().get("investable")


def today_signals(all_setups: bool = False) -> list[dict]:
    """The setups showing on the last backtested day, with stop, target and a size risking RISK of your capital. Prices are
    NSE's actual close (Yahoo's are adjusted for dividends), with the ATR scaled to it. Only setups shown with an edge, unless
    all_setups."""
    ok = {r["setup"] for r in stats_rows() if all_setups or (r["stats"]["shown"] and r["stats"]["edge"])}
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT day, setup, symbol, close, atr FROM swing_signals ORDER BY setup, symbol").fetchall()
    capital = _capital()
    out = []
    for day, setup, sym, adj, atr in rows:
        if setup not in ok:
            continue
        close = _nse_close(sym, day) or adj
        atr = atr * close / adj if adj else atr
        stop, target = close - swing.STOP_ATR * atr, close + swing.TARGET_ATR * atr
        shares = int(capital * RISK // (close - stop)) if capital and close > stop else None
        out.append({"day": day, "setup": setup, "symbol": sym, "close": close, "stop": stop, "target": target,
                    "hold_days": swing.HOLD_DAYS, "shares": shares})
    return out
