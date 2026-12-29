"""Scanner: every share in a Nifty index checked against three tests, best first, so you find candidates without knowing a name.

The three tests (each one is the same rule the share card uses):
  1. Strong business: health score 60/100 or more, and at most one warning in its numbers (fundamentals.py).
  2. Fair price: base fair value no more than 15% below the price, or the price assumes little more than the business has shown: at
     most 5 points more yearly growth (cash-flow method), or for banks and NBFCs at most 3 points more return on equity (P/B method).
     Insurers and shares with no usable numbers skip this test (valuation.py).
  3. Rising trend: the price above its 50-day average and that above its 200-day average (technicals.py).
A share passing all three is a candidate to look at closely, not a buy order. Results are kept for the day.

First run of an index downloads 10 years of prices and the statements of every member: a few minutes for Nifty 100. After that only new
days are fetched, and statements are re-read once a month.

Run: python -m stock_research.scanner nifty100
"""

import io
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import date, datetime, timedelta

import pandas as pd

from stock_research import verdict, fundamentals, market_data, news, storage, technicals, valuation

INDEXES = {"nifty100": "Nifty 100", "nifty200": "Nifty 200", "nifty500": "Nifty 500"}
LIST_URL = "https://nsearchives.nseindia.com/content/indices/ind_{key}list.csv"
STRONG_SCORE, MAX_FLAGS = 60, 1
FAIR_MARGIN = -0.15                    # fair-price test: base value at most this far below the price (valuation.is_fair has the rest)
STATEMENTS_DAYS = 30

_SCHEMA = """
CREATE TABLE IF NOT EXISTS index_members (idx TEXT, symbol TEXT, name TEXT, industry TEXT, fetched_at TEXT, PRIMARY KEY (idx, symbol));
CREATE TABLE IF NOT EXISTS scans (idx TEXT, as_of TEXT, rows TEXT, PRIMARY KEY (idx, as_of));
CREATE TABLE IF NOT EXISTS scan_progress (idx TEXT, as_of TEXT, symbol TEXT, row TEXT, PRIMARY KEY (idx, as_of, symbol));
"""


def _connect():
    return storage.connect(_SCHEMA)


def members(key: str, get=None) -> list[dict]:
    """The index's members from NSE's published list, kept for a week: [{symbol, name, industry}]."""
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT symbol, name, industry, fetched_at FROM index_members WHERE idx=?", (key,)).fetchall()
    if rows and not get and datetime.fromisoformat(rows[0][3]) > datetime.now() - timedelta(days=7):
        return [{"symbol": s, "name": n, "industry": i} for s, n, i, _ in rows]
    raw = (get or news._fetch)(LIST_URL.format(key=key)).decode("utf-8", "ignore")
    df = pd.read_csv(io.StringIO(raw))
    out = [{"symbol": str(r["Symbol"]).strip(), "name": str(r["Company Name"]).strip(), "industry": str(r["Industry"]).strip()}
           for _, r in df.iterrows() if str(r.get("Series", "EQ")).strip() == "EQ"]
    now = datetime.now().isoformat(timespec="seconds")
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM index_members WHERE idx=?", (key,))
        conn.executemany("INSERT INTO index_members VALUES (?,?,?,?,?)", [(key, m["symbol"], m["name"], m["industry"], now) for m in out])
    return out


def _statements_fresh(symbol: str) -> bool:
    with closing(fundamentals._connect()) as conn:
        (at,) = conn.execute("SELECT MAX(fetched_at) FROM statements WHERE symbol=?", (symbol,)).fetchone()
    return bool(at) and datetime.fromisoformat(at[:19]) > datetime.now() - timedelta(days=STATEMENTS_DAYS)


def _investor_checks(symbol: str, metrics: dict, val: dict | None, lender: bool) -> dict | None:
    """Buffett and Coffee Can from what is stored (no NSE calls), so the scan's long-run call matches the card's. No stored yearly
    results: Coffee Can is not known and the call is unchanged."""
    from stock_research import annual_results, checklists
    try:
        lender = lender or checklists.is_lender(symbol)
        return {"buffett": checklists.buffett(metrics, val, lender), "coffee_can": checklists.coffee_can(annual_results.history(symbol), lender)}
    except Exception:
        return None


def check(m: dict, refresh: bool = True) -> dict:
    """The three tests for one share. Never raises: a share whose data could not be fetched is returned with 'error'."""
    sym = m["symbol"]
    row = {"symbol": sym, "name": m["name"], "industry": m["industry"], "error": None}
    try:
        if refresh:
            market_data.update_prices(sym)
            if not _statements_fresh(sym):
                fundamentals.fetch_fundamentals(sym)
        df = market_data.load_prices(sym)
        if len(df) < 210:
            raise ValueError("less than 210 days of prices")
        price = float(df["close"].iloc[-1])
        snap = technicals.snapshot(df)
        sector = fundamentals.load_info(sym).get("sector") or ""
        res = fundamentals.analyse_stock(sym, sector, fundamentals.load_manual(fundamentals.MANUAL_CSV))   # same figures as the card
        score, flags = res["quality"].get("score"), res["red_flags"]
        val = valuation.fair_value(sym, price, "stock", cyclical=bool(verdict.CYCLICAL.search(f"{sector} {m.get('industry', '')}")))
        strong = score is not None and score >= STRONG_SCORE and len(flags) <= MAX_FLAGS
        fair = valuation.is_fair(val, FAIR_MARGIN)                   # None when no fair value could be worked out: test skipped
        gap = valuation.stretch(val)
        pb = bool(val and val.get("method") == "pb")
        rising = snap.get("trend") == "uptrend"
        tests = [strong, fair, rising]
        row.update(price=price, score=score, flags=len(flags), strong=strong, fair=fair, rising=rising,
                   passed=sum(t is True for t in tests), out_of=sum(t is not None for t in tests),
                   fair_value=val["cases"]["base"] if val and val.get("ok") else None,
                   method="P/B vs ROE" if pb else "cash flow" if val and val.get("ok") else None,
                   implied=(val["implied_roe"] if pb else val.get("implied_growth")) if val and val.get("ok") else None,
                   actual=(val["inputs"]["roe"] if pb else val["inputs"].get("growth_seen")) if val and val.get("ok") else None,
                   measure=gap[1] if gap else None,
                   return_1y=float(price / df["close"].iloc[-252] - 1) if len(df) > 252 else None,
                   return_6m=float(price / df["close"].iloc[-verdict.DAYS_6M - 1] - 1) if len(df) > verdict.DAYS_6M else None)
        metrics = {r["metric"]: r["value"] for r in res.get("metrics", [])}
        long_run = verdict.decide({"kind": "bank" if pb else "stock", "quality": {"score": score}, "flags": flags, "value": val, "snap": snap,
                                   "metrics": metrics, "sector": sector, "industry": m.get("industry", ""),
                                   "checklists": _investor_checks(sym, metrics, val, pb)})
        row.update(long_call=long_run["call"] if long_run else None, long_hold=long_run["hold"] if long_run else "",
                   debt_equity=metrics.get("debt_equity"), lender=pb,
                   equity_to_assets=metrics.get("equity_to_assets") or (fundamentals.equity_to_assets(sym) if pb else None))
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {str(exc)[:80]}"
    return row


def _order(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (r["error"] is None, r.get("passed", -1), r.get("score") or 0), reverse=True)


def _result(key: str, day: str, rows: list[dict]) -> dict:
    return {"index": key, "as_of": day, "rows": rows, "failed": sum(1 for r in rows if r["error"])}


def run_scan(key: str, progress=None, workers: int = 6, refresh: bool = True, members_fn=None, day: str | None = None) -> dict:
    """Check every member, saving each share's result as soon as it is done (table scan_progress), so a scan that is stopped part-way
    carries on from where it stopped instead of starting again. When all are done, the full result is saved in table scans."""
    day = day or date.today().isoformat()
    ms = (members_fn or members)(key)
    with closing(_connect()) as conn:
        done = {sym: json.loads(row) for sym, row in conn.execute("SELECT symbol, row FROM scan_progress WHERE idx=? AND as_of=?", (key, day))}
    todo = [m for m in ms if m["symbol"] not in done]
    if progress:
        progress(len(done), len(ms), "")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(check, m, refresh) for m in todo]
        for f in as_completed(futures):
            row = f.result()
            with closing(_connect()) as conn, conn:
                conn.execute("INSERT OR REPLACE INTO scan_progress VALUES (?,?,?,?)", (key, day, row["symbol"], json.dumps(row)))
            done[row["symbol"]] = row
            if progress:
                progress(len(done), len(ms), row["symbol"])
    rows = _order([done[m["symbol"]] for m in ms if m["symbol"] in done])
    universe, asof = verdict.universe_returns(), verdict.ASOF.get("nifty200")     # ranked against Nifty 200, the same as the share card
    if len(universe) < verdict.MIN_RANKED:                  # stored prices too old: rank within this scan instead
        universe, asof = [r["return_6m"] for r in rows if not r["error"] and r.get("return_6m") is not None], day
    try:
        top200 = {m["symbol"] for m in members("nifty200")}
    except Exception:
        top200 = None
    for r in rows:
        if not r["error"]:
            sv = verdict.short_decide({"kind": "stock", "return_6m": r.get("return_6m"), "quality": {"score": r.get("score")},
                                       "flags": [""] * (r.get("flags") or 0), "value": None, "metrics": {},
                                       "in_universe": None if top200 is None else r["symbol"] in top200}, universe, asof)
            r["short_call"] = sv["call"] if sv else None
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO scans VALUES (?,?,?)", (key, day, json.dumps(rows)))
        conn.execute("DELETE FROM scan_progress WHERE idx=?", (key,))
    return _result(key, day, rows)


def scan(key: str = "nifty100", progress=None, force: bool = False, workers: int = 6, refresh: bool = True, members_fn=None) -> dict:
    """{'index', 'as_of', 'rows': [...best first], 'failed': n}: today's saved scan, or a new one (in this thread; the screen uses start())."""
    today = date.today().isoformat()
    if not force:
        with closing(_connect()) as conn:
            row = conn.execute("SELECT rows FROM scans WHERE idx=? AND as_of=?", (key, today)).fetchone()
        if row:
            return _result(key, today, json.loads(row[0]))
    else:
        _clear_progress(key, today)
    return run_scan(key, progress, workers, refresh, members_fn, today)


def _clear_progress(key: str, day: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM scan_progress WHERE idx=? AND as_of=?", (key, day))


def latest(key: str) -> dict | None:
    """The most recent finished scan of this index, whatever its date, or None if it was never scanned."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT as_of, rows FROM scans WHERE idx=? ORDER BY as_of DESC LIMIT 1", (key,)).fetchone()
    return _result(key, row[0], json.loads(row[1])) if row else None


# ---------------------------------------------------------------- background scans
# The screen starts a scan in a background thread, so clicking elsewhere or closing the window does not stop it (a scan run inside the
# page would be cut off by the next click). One scan per index at a time; status() reports its progress.

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def start(key: str, force: bool = False, **kw) -> bool:
    """Start a background scan of this index. False if one is already running. force: scan again even if today's scan is saved."""
    with _lock:
        if _jobs.get(key, {}).get("running"):
            return False
        job = _jobs[key] = {"running": True, "done": 0, "total": 0, "current": "", "error": None, "started": datetime.now().isoformat(timespec="seconds")}
    if force:
        _clear_progress(key, date.today().isoformat())

    def step(n, total, sym):
        job.update(done=n, total=total, current=sym)

    def work():
        try:
            run_scan(key, progress=step, **kw)
        except Exception as exc:
            job["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        finally:
            job["running"] = False
    threading.Thread(target=work, name=f"scan-{key}", daemon=True).start()
    return True


def status(key: str) -> dict:
    """{'running', 'done', 'total', 'current', 'error'} of this index's background scan ({'running': False} if none was started)."""
    return dict(_jobs.get(key) or {"running": False, "done": 0, "total": 0, "current": "", "error": None})


if __name__ == "__main__":
    key = sys.argv[1] if len(sys.argv) > 1 else "nifty100"
    res = scan(key, progress=lambda n, total, s: print(f"\r{n}/{total} {s:<15}", end="", flush=True), force="--force" in sys.argv)
    print(f"\n{INDEXES[key]}: {len(res['rows'])} checked, {res['failed']} failed")
    for r in [r for r in res["rows"] if not r["error"]][:15]:
        print(f"{r['passed']}/{r['out_of']}  {r['symbol']:<12} score {r['score'] or 0:>3.0f}  strong {r['strong']!s:<5} fair {r['fair']!s:<5} rising {r['rising']!s:<5}")


# ---------------------------------------------------------------- by industry
# Safe = a strong, low-debt business: health 65+, at most one warning sign, debt below its own equity. Banks and other lenders are
# exempt from the debt test (borrowing is their business). Industries are ranked by how many of their companies are a long-run Invest,
# then by their median 1-year return; an industry with fewer than THIN shares is only a rough guide and comes after the rest.

SAFE_SCORE, SAFE_DEBT, THIN, TOP_SAFE = 65, 1.0, 3, 3
LENDER_EQUITY = 0.06                   # a bank or NBFC's own money as a share of its assets: under 6% is thin (banks often run 6-8%)


def is_safe(r: dict) -> bool:
    debt_ok = ((r.get("equity_to_assets") or 0) >= LENDER_EQUITY if r.get("lender") else       # a lender: enough of its own money
               r.get("debt_equity") is not None and r["debt_equity"] < SAFE_DEBT)
    return (r.get("score") or 0) >= SAFE_SCORE and (r.get("flags") or 0) <= 1 and bool(debt_ok)


def by_industry(rows: list[dict]) -> list[dict]:
    """[{'industry', 'shares', 'safe', 'long_invest', 'health', 'return_1y', 'thin', 'top': [rows]}], best industry first."""
    import statistics
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if not r.get("error"):
            groups.setdefault(r.get("industry") or "Other", []).append(r)
    out = []
    for name, rs in groups.items():
        scores = [r["score"] for r in rs if r.get("score") is not None]
        rets = [r["return_1y"] for r in rs if r.get("return_1y") is not None]
        safe = [r for r in rs if is_safe(r)]
        out.append({"industry": name, "shares": len(rs), "safe": len(safe),
                    "long_invest": sum(r.get("long_call") in ("Invest", "Invest small") for r in rs) / len(rs),
                    "health": statistics.median(scores) if scores else None, "return_1y": statistics.median(rets) if rets else None,
                    "thin": len(rs) < THIN,
                    "top": sorted(safe, key=lambda r: -(r.get("return_1y") if r.get("return_1y") is not None else -9))[:TOP_SAFE]})
    return sorted(out, key=lambda g: (g["thin"], -g["long_invest"], -(g["return_1y"] if g["return_1y"] is not None else -9)))
