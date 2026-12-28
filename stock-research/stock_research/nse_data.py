"""NSE's own numbers: the official daily close and delivery of every share, FII/DII flows and shareholding.

All of it comes through the NSE gateway (own request, then the nselib backup, then the saved copy). Display only: the price
history the calls use stays Yahoo's, so nothing here changes a call.

The daily "full bhavcopy" (sec_bhavdata_full_DDMMYYYY.csv) lists every share traded that day with its close and how many of the
traded shares were delivered (bought to keep). One file a day serves both the official close and delivery %, so each day is
downloaded once and kept in the nse_bhav table.
"""

import csv
import io
from contextlib import closing
from datetime import date, timedelta

import pandas as pd

from stock_research import nse_gateway, storage

ARCHIVE = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{stamp}.csv"
_SCHEMA = """CREATE TABLE IF NOT EXISTS nse_bhav (day TEXT, symbol TEXT, close REAL, traded_qty REAL, deliv_qty REAL, deliv_pct REAL,
                                               PRIMARY KEY (day, symbol));"""
GAP_WARN = 0.01            # NSE's and Yahoo's close more than 1% apart on the same day: worth a warning


def _connect():
    conn = storage.connect()
    conn.executescript(_SCHEMA)
    return conn


def _num(text) -> float | None:
    try:
        return float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _parse(data: bytes) -> list[dict]:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8", "replace")), skipinitialspace=True)
    out = []
    for r in reader:
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if r.get("SERIES") != "EQ":
            continue
        out.append({"symbol": r["SYMBOL"], "series": "EQ", "close": _num(r.get("CLOSE_PRICE")), "traded_qty": _num(r.get("TTL_TRD_QNTY")),
                    "deliv_qty": _num(r.get("DELIV_QTY")), "deliv_pct": _num(r.get("DELIV_PER"))})
    return out


def _library(day: date) -> list[dict]:
    """The backup route: nselib reads the same NSE file."""
    from nselib import capital_market
    df = capital_market.bhav_copy_with_delivery(day.strftime("%d-%m-%Y"))
    return _parse(df.to_csv(index=False).encode())


def _stored(day: date) -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT symbol, close, traded_qty, deliv_qty, deliv_pct FROM nse_bhav WHERE day = ?", (day.isoformat(),)).fetchall()
    return [{"symbol": s, "series": "EQ", "close": c, "traded_qty": t, "deliv_qty": dq, "deliv_pct": dp} for s, c, t, dq, dp in rows]


def bhavcopy(day: date, get=None) -> list[dict] | None:
    """Every EQ share's official close and delivery for one trading day, or None when NSE has no file for it (holiday, weekend)."""
    have = _stored(day)
    if have:
        return have
    if get is None:
        from stock_research import news
        get = lambda url: news._nse(url, False)
    url = ARCHIVE.format(stamp=day.strftime("%d%m%Y"))
    got = nse_gateway.fetch(f"bhav:{day.isoformat()}", own=lambda: _parse(get(url)), library=lambda: _library(day), max_age_days=3650)
    rows = got["data"]
    if not rows:
        return None
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO nse_bhav VALUES (?, ?, ?, ?, ?, ?)",
                         [(day.isoformat(), r["symbol"], r["close"], r["traded_qty"], r["deliv_qty"], r["deliv_pct"]) for r in rows])
    return rows


def latest_days(n: int, today: date | None = None, get=None) -> list[date]:
    """The last n days NSE published a bhavcopy for, newest first; holidays and weekends are stepped over."""
    day, out = today or date.today(), []
    for _ in range(n + 15):
        if day.weekday() < 5 and bhavcopy(day, get):
            out.append(day)
            if len(out) == n:
                break
        day -= timedelta(days=1)
    return out


def _row(day: date, symbol: str, get=None) -> dict | None:
    return next((r for r in bhavcopy(day, get) or [] if r["symbol"] == symbol.upper()), None)


def price_check(symbol: str, yahoo_close: pd.Series, days: int = 5, today: date | None = None, get=None) -> dict:
    """NSE's latest official close, and the days (of the last `days`) where Yahoo's close is more than 1% away from it."""
    out = {"nse_close": None, "date": None, "differences": []}
    yahoo = {pd.Timestamp(i).date(): float(v) for i, v in yahoo_close.items()} if yahoo_close is not None else {}
    for day in latest_days(days, today, get):
        row = _row(day, symbol, get)
        if not row or row["close"] is None:
            continue
        if out["nse_close"] is None:
            out.update(nse_close=row["close"], date=day.isoformat())
        if day in yahoo and yahoo[day]:
            gap = row["close"] / yahoo[day] - 1
            if abs(gap) > GAP_WARN:
                out["differences"].append({"date": day.isoformat(), "nse": row["close"], "yahoo": yahoo[day], "gap": gap})
    return out


DELIVERY_NAME = "Delivery %"
DELIVERY_HELP = ("Of the shares traded, the part bought to keep rather than sold again the same day. "
                 "Higher than usual often means buyers are holding, not just trading.")


def delivery(symbol: str, days: int = 20, today: date | None = None, get=None) -> dict | None:
    """{'latest', 'date', 'average', 'days'}: delivery % on the latest trading day and its average over the last `days`;
    None with fewer than 5 days found."""
    found = []
    for day in latest_days(days, today, get):
        row = _row(day, symbol, get)
        if row and row["deliv_pct"] is not None:
            found.append((day, row["deliv_pct"]))
    if len(found) < 5:
        return None
    return {"latest": found[0][1], "date": found[0][0].isoformat(), "average": sum(p for _, p in found) / len(found), "days": len(found)}
