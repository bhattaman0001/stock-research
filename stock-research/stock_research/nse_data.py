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
_SCHEMA = """CREATE TABLE IF NOT EXISTS nse_missing (day TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS nse_bhav (day TEXT, symbol TEXT, close REAL, traded_qty REAL, deliv_qty REAL, deliv_pct REAL,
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


def _parse(data: bytes, day: date | None = None) -> list[dict]:
    """EQ rows of a bhavcopy file. With `day`, rows dated another day are dropped: NSE answers a holiday's address with the
    previous trading day's file, and its DATE1 column is the only sign."""
    from datetime import datetime
    reader = csv.DictReader(io.StringIO(data.decode("utf-8", "replace")), skipinitialspace=True)
    out = []
    for r in reader:
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if r.get("SERIES") != "EQ":
            continue
        if day is not None:
            try:
                if datetime.strptime(r.get("DATE1", ""), "%d-%b-%Y").date() != day:
                    continue
            except ValueError:
                continue
        out.append({"symbol": r["SYMBOL"], "series": "EQ", "close": _num(r.get("CLOSE_PRICE")), "traded_qty": _num(r.get("TTL_TRD_QNTY")),
                    "deliv_qty": _num(r.get("DELIV_QTY")), "deliv_pct": _num(r.get("DELIV_PER"))})
    return out


def _library(day: date) -> list[dict]:
    """The backup route: nselib reads the same NSE file."""
    from nselib import capital_market
    df = capital_market.bhav_copy_with_delivery(day.strftime("%d-%m-%Y"))
    return _parse(df.to_csv(index=False).encode(), day)


def _stored(day: date) -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT symbol, close, traded_qty, deliv_qty, deliv_pct FROM nse_bhav WHERE day = ?", (day.isoformat(),)).fetchall()
    return [{"symbol": s, "series": "EQ", "close": c, "traded_qty": t, "deliv_qty": dq, "deliv_pct": dp} for s, c, t, dq, dp in rows]


def bhavcopy(day: date, get=None, today: date | None = None) -> list[dict] | None:
    """Every EQ share's official close and delivery for one trading day, or None when NSE has no file for it (holiday, weekend).
    A past day with no file is remembered and not asked for again; today's file may still be coming, so today is always asked."""
    have = _stored(day)
    if have:
        return have
    past = day < (today or date.today())
    with closing(_connect()) as conn:
        if past and conn.execute("SELECT 1 FROM nse_missing WHERE day = ?", (day.isoformat(),)).fetchone():
            return None
    if get is None:
        from stock_research import news
        get = lambda url: news._nse(url, False)
    url = ARCHIVE.format(stamp=day.strftime("%d%m%Y"))
    got = nse_gateway.fetch(f"bhav:{day.isoformat()}", own=lambda: _parse(get(url), day), library=lambda: _library(day), max_age_days=3650)
    rows = got["data"]
    if not rows:
        if past:
            with closing(_connect()) as conn, conn:
                conn.execute("INSERT OR IGNORE INTO nse_missing (day) VALUES (?)", (day.isoformat(),))
        return None
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO nse_bhav VALUES (?, ?, ?, ?, ?, ?)",
                         [(day.isoformat(), r["symbol"], r["close"], r["traded_qty"], r["deliv_qty"], r["deliv_pct"]) for r in rows])
    return rows


def latest_days(n: int, today: date | None = None, get=None) -> list[date]:
    """The last n days NSE published a bhavcopy for, newest first; holidays and weekends are stepped over."""
    day, out = today or date.today(), []
    for _ in range(n + 15):
        if day.weekday() < 5 and bhavcopy(day, get, today):
            out.append(day)
            if len(out) == n:
                break
        day -= timedelta(days=1)
    return out


def _row(day: date, symbol: str, get=None, today: date | None = None) -> dict | None:
    return next((r for r in bhavcopy(day, get, today) or [] if r["symbol"] == symbol.upper()), None)


def price_check(symbol: str, yahoo_close: pd.Series, days: int = 5, today: date | None = None, get=None) -> dict:
    """NSE's latest official close, and the days (of the last `days`) where Yahoo's close is more than 1% away from it."""
    out = {"nse_close": None, "date": None, "differences": []}
    yahoo = {pd.Timestamp(i).date(): float(v) for i, v in yahoo_close.items()} if yahoo_close is not None else {}
    for day in latest_days(days, today, get):
        row = _row(day, symbol, get, today)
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
        row = _row(day, symbol, get, today)
        if row and row["deliv_pct"] is not None:
            found.append((day, row["deliv_pct"]))
    if len(found) < 5:
        return None
    return {"latest": found[0][1], "date": found[0][0].isoformat(), "average": sum(p for _, p in found) / len(found), "days": len(found)}


FII_NAME = "FII (Foreign Institutional Investors)"
FII_HELP = "Overseas funds, banks and insurers investing in Indian shares."
DII_NAME = "DII (Domestic Institutional Investors)"
DII_HELP = "Indian mutual funds, insurers such as LIC, banks and pension funds."


def _own_get(get):
    if get is not None:
        return get
    from stock_research import news
    return news._nse


def _flows_library() -> list[dict]:
    from nselib.capital_market import capital_market_data
    return capital_market_data.fii_dii_trading_activity().to_dict("records")


def market_flows(get=None) -> dict | None:
    """{'date', 'fii_net', 'dii_net'} in ₹ crore: what foreign and Indian institutions bought minus sold across NSE on the latest day."""
    import json
    from stock_research import news
    own = lambda: json.loads(_own_get(get)(news.NSE + "/api/fiidiiTradeReact"))
    shaped = lambda d: isinstance(d, list) and any(isinstance(r, dict) and r.get("category") for r in d)
    rows = nse_gateway.fetch("fiidii", own=own, library=None if get else _flows_library, max_age_days=7, valid=shaped)["data"]
    if not rows:
        return None
    by = {str(r.get("category", "")).upper(): r for r in rows}
    fii = next((r for k, r in by.items() if k.startswith("FII")), None)
    dii = by.get("DII")
    if not fii or not dii:
        return None
    from stock_research.news import _nse_date
    return {"date": _nse_date(str(fii.get("date", ""))), "fii_net": _num(fii.get("netValue")), "dii_net": _num(dii.get("netValue"))}


_SHP_TAG = "ShareholdingAsAPercentageOfTotalNumberOfShares"
_SHP_CONTEXTS = {"fii": "InstitutionsForeign", "dii": "InstitutionsDomestic", "promoter": "ShareholdingOfPromoterAndPromoterGroup"}


def _shp_value(xml: str, ctx: str) -> float | None:
    """One group's figure; newer filings name the context '<Group>_ContextI', older ones '<Group>I'."""
    import re
    m = re.search(rf'<[\w-]+:{_SHP_TAG}\b[^>]*contextRef="{ctx}(?:_Context)?I"[^>]*>([0-9.]+)<', xml)
    return float(m.group(1)) if m else None


def _shp_percentages(xml: str) -> dict:
    """FII, DII and promoter holding (% of shares) from one shareholding-pattern XBRL filing; None where the filing has no figure.
    Some filings write fractions (0.3322) and some percents (33.22); the filing's own total (1 or 100) says which."""
    total = _shp_value(xml, "ShareholdingPattern")
    values = {key: _shp_value(xml, ctx) for key, ctx in _SHP_CONTEXTS.items()}
    if total is not None:
        scale = 1.0 if total > 1.5 else 100.0
    else:                                           # no total line: a figure above 1.5 can only be a percent
        scale = 1.0 if any(v is not None and v > 1.5 for v in values.values()) else 100.0
    out = {key: round(v * scale, 2) if v is not None else None for key, v in values.items()}
    return out if any(v is not None for v in out.values()) else {}     # nothing found: an unreadable file, not a filing to keep


def holding(symbol: str, quarters: int = 8, get=None) -> list[dict]:
    """Newest first: [{'quarter': 'Sep 2026', 'fii', 'dii', 'promoter'}] in % of shares, from NSE's quarterly shareholding filings."""
    import json
    import urllib.parse
    from datetime import datetime
    from stock_research import news
    g = _own_get(get)
    path = f"/api/corporate-share-holdings-master?index=equities&symbol={urllib.parse.quote(symbol)}"
    shaped = lambda d: isinstance(d, list) or (isinstance(d, dict) and isinstance(d.get("data"), list) and d["data"])
    listing = nse_gateway.fetch(f"shp:{symbol}", own=lambda: json.loads(g(news.NSE + path)), max_age_days=120, valid=shaped)["data"] or []
    if isinstance(listing, dict):
        listing = listing.get("data", [])
    out = []
    for entry in listing[:quarters]:
        url = entry.get("xbrl")
        if not url:
            continue
        got = nse_gateway.fetch(f"shpx:{url}", own=lambda: _shp_percentages(g(url, False).decode("utf-8", "replace")), max_age_days=3650)
        if not got["data"]:
            continue
        try:
            quarter = datetime.strptime(str(entry.get("date", "")).title(), "%d-%b-%Y").strftime("%b %Y")
        except ValueError:
            continue
        out.append({"quarter": quarter, **got["data"]})
    return out


PE_ARCHIVE = "https://nsearchives.nseindia.com/content/equities/peDetail/PE_{stamp}.csv"


def _pe_parse(data: bytes) -> list[dict]:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8", "replace")))
    out = []
    for r in reader:
        r = {(k or "").replace(" ", ""): (v or "").strip() for k, v in r.items()}
        if r.get("SYMBOL"):
            out.append({"SYMBOL": r["SYMBOL"], "pe": _num(r.get("SYMBOLP/E"))})
    return out


def _pe_library(day: date) -> list[dict]:
    from nselib import capital_market
    return _pe_parse(capital_market.pe_ratio(day.strftime("%d-%m-%Y")).to_csv(index=False).encode())


def pe_today(symbol: str, today: date | None = None, get=None) -> dict | None:
    """{'pe', 'date'}: NSE's own P/E for the share on the last trading day. The P/E file carries no date and NSE answers a
    holiday's address with another day's file, so only a day the bhavcopy confirms as a trading day is asked for."""
    days = latest_days(1, today, get)
    if not days:
        return None
    day = days[0]
    g = _own_get(get) if get is None else get
    url = PE_ARCHIVE.format(stamp=day.strftime("%d%m%y"))
    own = (lambda: _pe_parse(g(url, False))) if get is None else (lambda: _pe_parse(get(url)))
    shaped = lambda d: isinstance(d, list) and any("SYMBOL" in r for r in d)
    rows = nse_gateway.fetch(f"pe:{day.isoformat()}", own=own, library=lambda: _pe_library(day), max_age_days=3650, valid=shaped)["data"] or []
    row = next((r for r in rows if r["SYMBOL"] == symbol.upper()), None)
    return {"pe": row["pe"], "date": day.isoformat()} if row and row["pe"] is not None else None


INSIDER_NAME = "Insider trades"
INSIDER_HELP = ("Promoters, directors and top managers buying or selling the company's shares with their own money, "
                "as they must report to NSE.")
INSIDERS = ("promoter", "director", "key managerial")       # categories counted; relatives and others are left out


def _day(text) -> str:
    from datetime import datetime
    try:
        return datetime.strptime(str(text).strip()[:11].title(), "%d-%b-%Y").date().isoformat()
    except ValueError:
        return ""


def insiders(symbol: str, months: int = 12, today: date | None = None, get=None) -> dict:
    """Open-market buys and sells by promoters, directors and key managers over the last `months`, pledges, and the latest
    large holders crossing SEBI's 5%/2% steps. From NSE's insider-trading (PIT) and takeover (SAST) disclosures."""
    import json
    import urllib.parse
    from stock_research import news
    today = today or date.today()
    g = _own_get(get)
    sym = urllib.parse.quote(symbol)
    frm, to = (today - timedelta(days=round(months * 30.5))).strftime("%d-%m-%Y"), today.strftime("%d-%m-%Y")
    shaped = lambda d: isinstance(d, dict) and isinstance(d.get("data"), list)
    pit = nse_gateway.fetch(f"pit:{symbol}", own=lambda: json.loads(g(f"{news.NSE}/api/corporates-pit?index=equities&symbol={sym}&from_date={frm}&to_date={to}")),
                            max_age_days=7, valid=shaped)["data"] or {}
    sast = nse_gateway.fetch(f"sast:{symbol}", own=lambda: json.loads(g(f"{news.NSE}/api/corporate-sast-reg29?index=equities&symbol={sym}")),
                             max_age_days=7, valid=shaped)["data"] or {}
    out = {"buys": {"count": 0, "value": 0.0}, "sells": {"count": 0, "value": 0.0}, "pledges": 0, "people": [], "big_holders": []}
    for r in pit.get("data", []):
        who, mode = str(r.get("personCategory", "")).lower(), str(r.get("acqMode", "")).lower()
        if not any(k in who for k in INSIDERS):
            continue
        if "pledge" in mode:
            out["pledges"] += 1
            continue
        if "market" not in mode:
            continue
        side = "buys" if "purchase" in mode or "buy" in mode else "sells" if "sale" in mode or "sell" in mode else None
        if not side:
            continue
        value = _num(r.get("secVal")) or 0.0
        out[side]["count"] += 1
        out[side]["value"] += value
        out["people"].append({"name": r.get("acqName", ""), "role": r.get("personCategory", ""), "side": side[:-1], "value": value, "date": _day(r.get("date"))})
    out["people"] = sorted(out["people"], key=lambda p: p["date"], reverse=True)[:5]
    since = (today - timedelta(days=round(months * 30.5))).isoformat()
    for r in sorted(sast.get("data", []), key=lambda r: _day(r.get("timestamp")), reverse=True):
        sold = "sale" in str(r.get("acqSaleType", "")).lower()
        change, when = _num(r.get("totSaleShare") if sold else r.get("totAcqShare")), _day(r.get("timestamp"))
        if not change or when < since:                  # no real change (e.g. a trustee's transfer), or older than the window
            continue
        out["big_holders"].append({"name": r.get("acquirerName", ""), "side": "sold" if sold else "bought", "change": change,
                                   "after": _num(r.get("totAftShare")), "date": when})
        if len(out["big_holders"]) == 3:
            break
    return out


EFFECT_HELP = ("Institutions are large buyers who research before they invest, so their buying and selling can move a share. "
               "Foreign money can leave fast when markets fall. Indian funds' monthly SIP money often buys when foreigners sell.")
EFFECT_NOTE = "This share's past only, {n} quarters; not tested as a rule."
EFFECT_STEP = 0.25            # FII+DII holding must move more than this many points in a quarter to count as rising or falling


def _quarter_end(label: str) -> pd.Timestamp | None:
    try:
        return pd.Timestamp(pd.to_datetime(label, format="%b %Y")) + pd.offsets.MonthEnd(0)
    except (ValueError, TypeError):
        return None


def _close_on(close: pd.Series, when: pd.Timestamp) -> float | None:
    before = close[close.index <= when]
    return float(before.iloc[-1]) if len(before) and (when - before.index[-1]).days <= 10 else None


def _months_apart(a: pd.Timestamp, b: pd.Timestamp) -> int:
    return abs((a.year - b.year) * 12 + a.month - b.month)


def institution_effect(holding: list[dict], close: pd.Series, min_quarters: int = 4) -> dict | None:
    """How this share's price moved in the quarter after institutions (FII+DII) raised or cut their holding.
    {'rose': {'quarters', 'next_return'}, 'fell': {...}, 'used'}; None with fewer than 4 usable quarters. The newest quarter has
    no next quarter yet, so it is never used."""
    if close is None or not len(holding):
        return None
    close = close.dropna()
    groups = {"rose": [], "fell": []}
    for i in range(1, len(holding) - 1):
        now, prev, nxt = holding[i], holding[i + 1], holding[i - 1]
        if None in (now.get("fii"), now.get("dii"), prev.get("fii"), prev.get("dii")):
            continue
        change = (now["fii"] + now["dii"]) - (prev["fii"] + prev["dii"])
        end, next_end, prev_end = _quarter_end(now["quarter"]), _quarter_end(nxt["quarter"]), _quarter_end(prev["quarter"])
        if end is None or next_end is None or prev_end is None:
            continue
        if _months_apart(end, prev_end) != 3 or _months_apart(next_end, end) != 3:     # a missing filing: not a quarter's change
            continue
        a, b = _close_on(close, end), _close_on(close, next_end)
        if not a or b is None:
            continue
        if change > EFFECT_STEP:
            groups["rose"].append(b / a - 1)
        elif change < -EFFECT_STEP:
            groups["fell"].append(b / a - 1)
    used = len(groups["rose"]) + len(groups["fell"])
    if used < min_quarters:
        return None
    avg = lambda xs: sum(xs) / len(xs) if xs else None
    return {"rose": {"quarters": len(groups["rose"]), "next_return": avg(groups["rose"])},
            "fell": {"quarters": len(groups["fell"]), "next_return": avg(groups["fell"])}, "used": used}
