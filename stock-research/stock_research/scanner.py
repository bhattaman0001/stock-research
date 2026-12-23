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
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import date, datetime, timedelta

import pandas as pd

from stock_research import fundamentals, market_data, news, storage, technicals, valuation

INDEXES = {"nifty100": "Nifty 100", "nifty200": "Nifty 200", "nifty500": "Nifty 500"}
LIST_URL = "https://nsearchives.nseindia.com/content/indices/ind_{key}list.csv"
STRONG_SCORE, MAX_FLAGS = 60, 1
FAIR_MARGIN = -0.15                    # fair-price test: base value at most this far below the price (valuation.is_fair has the rest)
STATEMENTS_DAYS = 30

_SCHEMA = """
CREATE TABLE IF NOT EXISTS index_members (idx TEXT, symbol TEXT, name TEXT, industry TEXT, fetched_at TEXT, PRIMARY KEY (idx, symbol));
CREATE TABLE IF NOT EXISTS scans (idx TEXT, as_of TEXT, rows TEXT, PRIMARY KEY (idx, as_of));
"""


def _connect():
    conn = storage.connect()
    conn.executescript(_SCHEMA)
    return conn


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
        res = fundamentals.analyse_stock(sym, sector, {})
        score, flags = res["quality"].get("score"), res["red_flags"]
        val = valuation.fair_value(sym, price, "stock")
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
                   return_1y=float(price / df["close"].iloc[-252] - 1) if len(df) > 252 else None)
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {str(exc)[:80]}"
    return row


def scan(key: str = "nifty100", progress=None, force: bool = False, workers: int = 6, refresh: bool = True, members_fn=None) -> dict:
    """{'index', 'as_of', 'rows': [...best first], 'failed': n}. Kept for the day."""
    today = date.today().isoformat()
    if not force:
        with closing(_connect()) as conn:
            row = conn.execute("SELECT rows FROM scans WHERE idx=? AND as_of=?", (key, today)).fetchone()
        if row:
            rows = json.loads(row[0])
            return {"index": key, "as_of": today, "rows": rows, "failed": sum(1 for r in rows if r["error"])}
    ms = (members_fn or members)(key)
    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(check, m, refresh) for m in ms]
        for n, f in enumerate(as_completed(futures), 1):
            rows.append(f.result())
            if progress:
                progress(n, len(ms), rows[-1]["symbol"])
    rows.sort(key=lambda r: (r["error"] is None, r.get("passed", -1), r.get("score") or 0), reverse=True)
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO scans VALUES (?,?,?)", (key, today, json.dumps(rows)))
    return {"index": key, "as_of": today, "rows": rows, "failed": sum(1 for r in rows if r["error"])}


if __name__ == "__main__":
    key = sys.argv[1] if len(sys.argv) > 1 else "nifty100"
    res = scan(key, progress=lambda n, total, s: print(f"\r{n}/{total} {s:<15}", end="", flush=True), force="--force" in sys.argv)
    print(f"\n{INDEXES[key]}: {len(res['rows'])} checked, {res['failed']} failed")
    for r in [r for r in res["rows"] if not r["error"]][:15]:
        print(f"{r['passed']}/{r['out_of']}  {r['symbol']:<12} score {r['score'] or 0:>3.0f}  strong {r['strong']!s:<5} fair {r['fair']!s:<5} rising {r['rising']!s:<5}")
