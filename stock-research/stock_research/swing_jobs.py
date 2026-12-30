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
CREATE TABLE IF NOT EXISTS swing_checklist (symbol TEXT PRIMARY KEY, day TEXT, data TEXT);
"""
BACKFILL_DAYS = 5 * 252
STALE_DAYS = 7                  # a share's prices may lag Nifty's by a refresh or two; a week behind means they stopped
RISK = 0.01                     # of the capital you set in your investor profile, lost if the stop is hit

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


def _members() -> dict[str, str]:
    """Nifty 500 member -> its industry, from the saved index list."""
    from stock_research import storage
    with closing(storage.connect()) as conn:
        try:
            return dict(conn.execute("SELECT symbol, industry FROM index_members WHERE idx = 'nifty500'").fetchall())
        except Exception:
            return {}


def _variants():
    for setup in swing.SETUPS:
        for plan in swing.PLANS:
            for hold in swing.HOLDS:
                yield setup, plan, hold


def backtest(symbols=None, prices_fn=None, nifty=None, nifty_frame=None, vix=None, members=None, delivery_fn=None, results_fn=None) -> None:
    """Every setup on every share, bare and with the five filters (and with each filter left out), for both trade plans and
    both holds: the trades it would have made and its record per period. Then the checklist row of every Nifty 500 share."""
    from stock_research import market_data, swing_market
    prices_fn = prices_fn or market_data.load_prices
    delivery_fn, results_fn = delivery_fn or _delivery, results_fn or _results
    nifty_frame = nifty_frame if nifty_frame is not None else market_data.load_prices("^NSEI")
    nifty = nifty if nifty is not None else nifty_frame["close"]
    vix = vix if vix is not None else market_data.load_prices("^INDIAVIX")["close"]
    members = members if members is not None else _members()
    symbols = symbols if symbols is not None else _symbols()
    market = swing_market.market_frame(nifty_frame, vix)
    _job.update(total=len(symbols), current="loading prices")
    frames = {}
    for sym in symbols:
        df = prices_fn(sym)
        if df is not None and len(df) >= 30:
            frames[sym] = df
    lines = swing_market.industry_lines({s: f for s, f in frames.items() if s in members}, members)
    fresh_from = nifty.index.max() - pd.Timedelta(days=STALE_DAYS)
    trades: dict[str, list] = {}
    add = lambda key, ts: trades.setdefault(key, []).extend(ts)
    checklist = []
    for n, (sym, df) in enumerate(frames.items()):
        _job.update(done=n, current=sym)
        dv = delivery_fn(sym)
        if len(dv):
            df = df.join(dv.rename("deliv_pct"), how="left")
        ind = swing.indicators(df)
        sector = swing_market.sector_strength(sym, members[sym], lines, df, nifty) if sym in members else pd.Series(False, index=ind.index)
        f = swing.add_filters(ind, market, sector)
        res = swing.public_days(results_fn(sym), f.index)
        lv = {plan: swing.levels(f, plan) for plan in swing.PLANS}
        others = {x: f[[y for y in swing.FILTERS if y != x]].all(axis=1) for x in swing.FILTERS}
        today = []
        for setup, rule in swing.SETUPS.items():
            sig = rule(f, res).fillna(False).astype(bool)
            if sig.iloc[-1]:
                today.append(setup)
            for plan in swing.PLANS:
                for hold in swing.HOLDS:
                    add(f"{setup}|bare|{plan}|{hold}", swing.simulate(f, sig, plan, hold, lv[plan]))
                    add(f"{setup}|filtered|{plan}|{hold}", swing.simulate(f, sig & f["all_filters"], plan, hold, lv[plan]))
                    for x in swing.FILTERS:
                        add(f"{setup}|without_{x}|{plan}|{hold}", swing.simulate(f, sig & others[x], plan, hold, lv[plan]))
        if sym in members and f.index[-1] >= fresh_from:
            last = f.iloc[-1]
            p = swing.pivots(f.iloc[[-1]]).iloc[0]
            checklist.append((sym, f.index[-1].date().isoformat(), json.dumps({
                "industry": members[sym], "close": float(last["close"]), "setups": today,
                "checks": {x: bool(last[x]) for x in swing.FILTERS}, "all": bool(last["all_filters"]),
                "levels": {plan: {k: (None if pd.isna(lv[plan][k].iat[-1]) else float(lv[plan][k].iat[-1])) for k in ("stop", "target", "rr")}
                           for plan in swing.PLANS},
                "pp": float(p.pp), "r1": float(p.r1), "s1": float(p.s1), "r2": float(p.r2), "s2": float(p.s2)})))
    at = datetime.now().isoformat(timespec="seconds")
    keys = {f"{s}|{v}|{p}|{h}" for s, p, h in _variants() for v in ("bare", "filtered", *(f"without_{x}" for x in swing.FILTERS))}
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM swing_stats")                    # Plan 7 rows (keyed by setup alone) go too
        for key in sorted(keys):
            conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (key, at, json.dumps(swing.stats(trades.get(key, []), nifty))))
        conn.execute("DELETE FROM swing_checklist")
        conn.executemany("INSERT OR REPLACE INTO swing_checklist VALUES (?, ?, ?)", checklist)
    _job.update(done=len(frames))


def setups_backtest(frames: dict | None = None, nifty: pd.Series | None = None, prices_fn=None, delivery_fn=None) -> None:
    """Each Swing Setups strategy on Nifty 500 leaders, with the paper-trading rules, for each time limit: its record per period,
    saved as 'setup:<strategy>|<hold>' (old Plan 7/8 rows are dropped)."""
    from stock_research import market_data, swing_setups as ss
    if frames is None:
        prices_fn, delivery_fn = prices_fn or market_data.load_prices, delivery_fn or _delivery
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
    for n, (sym, ind) in enumerate(prepared.items()):
        _job.update(done=n, current=sym)
        lead = ss.leaders(ind, ranks[sym])
        for key, rule in ss.STRATEGIES.items():
            sig = rule(ind).fillna(False).astype(bool) & lead
            for hold in ss.HOLDS:
                found.setdefault(f"setup:{key}|{hold}", []).extend(ss.trades(ind, sig, key, hold))
    at = datetime.now().isoformat(timespec="seconds")
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM swing_stats")
        for key in (f"setup:{s}|{h}" for s in ss.STRATEGIES for h in ss.HOLDS):
            conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (key, at, json.dumps(swing.stats(found.get(key, []), nifty))))
    _job.update(done=len(prepared))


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


def backfill_start(**kw) -> bool:
    return _start("backfill", lambda **k: backfill(**k), **kw)


def backtest_start(**kw) -> bool:
    return _start("backtest", lambda **k: backtest(**k), **kw)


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


def _edge(key: str) -> bool:
    with closing(_connect()) as conn:
        row = conn.execute("SELECT stats FROM swing_stats WHERE setup = ?", (key,)).fetchone()
    s = json.loads(row[0]) if row else {}
    return bool(s.get("shown") and s.get("edge"))


def _nse_close(symbol: str, day: str) -> float | None:
    with closing(_connect()) as conn:
        row = conn.execute("SELECT close FROM nse_bhav WHERE symbol = ? AND day = ?", (symbol, day)).fetchone()
    return row[0] if row else None


def _capital() -> float | None:
    from stock_research import allocation
    return allocation.profile().get("investable")


def checklist_rows(plan: str = "support", hold: int = 2, results_due: dict | None = ...) -> list[dict]:
    """Every Nifty 500 share at the last close: its setups today, the six checks (results_ok None = unknown), how many pass,
    and the chosen plan's entry (NSE's actual close; fills at the next open), stop, target, reward-to-risk, time limit, shares
    at 1% risk, and pivot levels. signal = a setup today, every tested filter passing, R:R at least 2, and that setup's
    filtered version for this plan and hold has an edge."""
    if results_due is ...:
        results_due = results_due_soon()
    capital = _capital()
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT symbol, day, data FROM swing_checklist ORDER BY symbol").fetchall()
    out = []
    for sym, day, js in rows:
        d = json.loads(js)
        close = _nse_close(sym, day) or d["close"]
        k = close / d["close"] if d["close"] else 1.0                # Yahoo's closes are dividend-adjusted; NSE's are not
        lv = d["levels"][plan]
        stop = lv["stop"] * k if lv["stop"] is not None else None
        target = lv["target"] * k if lv["target"] is not None else None
        rr = lv["rr"]
        checks = dict(d["checks"])
        checks["results_ok"] = None if results_due is None else sym not in results_due
        passed = sum(1 for v in checks.values() if v)
        signal = bool(d["setups"]) and d["all"] and rr is not None and rr >= swing.MIN_RR and \
            any(_edge(f"{s}|filtered|{plan}|{hold}") for s in d["setups"])
        shares = int(capital * RISK // (close - stop)) if capital and stop is not None and close > stop else None
        out.append({"symbol": sym, "day": day, "industry": d.get("industry"), "setups": d["setups"], "checks": checks, "passed": passed,
                    "entry": close, "stop": stop, "target": target, "rr": rr, "hold_days": hold, "shares": shares,
                    "pp": d["pp"] * k, "r1": d["r1"] * k, "s1": d["s1"] * k,
                    "r2": d["r2"] * k if d.get("r2") is not None else None, "signal": signal})
    return out


def results_due_soon(days: int = 2, today: date | None = None, get=None) -> dict | None:
    """{symbol: meeting date} for board meetings on financial results today or within the next `days` trading days (weekdays),
    from NSE's event calendar. None when NSE cannot be reached, so the check shows as unknown, never as clear."""
    import re
    if get is None:
        from stock_research import ipo
        get = ipo._get
    today = today or date.today()
    window = {d.date() for d in pd.bdate_range(today, periods=days + 1)}     # today too: results tonight land before an AMO fills
    try:
        cal = get("/api/event-calendar")
    except Exception:
        return None
    if not isinstance(cal, list):
        return None
    out = {}
    for e in cal:
        if not re.search(r"financial result", str(e.get("purpose", "")) + " " + str(e.get("bm_desc", "")), re.I):
            continue
        try:
            d = datetime.strptime(str(e.get("date", "")), "%d-%b-%Y").date()
        except ValueError:
            continue
        if d in window:
            out[str(e.get("symbol", "")).upper()] = d
    return out


def today_signals(plan: str = "support", hold: int = 2) -> list[dict]:
    """The checklist rows marked as signals for this plan and hold."""
    return [r for r in checklist_rows(plan, hold) if r["signal"]]
