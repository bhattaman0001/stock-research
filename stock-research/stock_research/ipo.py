"""IPOs: open and upcoming issues from NSE, a history of every past mainboard IPO (subscription, listing day, the year after), and
from that history a plain call for an IPO: apply or skip, the likely listing-day range, how long to hold, and when to get out.

Parts (each section below keeps its own notes):
  live: open and upcoming issues, and one issue's details (price band, lot, fresh money vs owners selling, subscription by investor
        type), from NSE's public IPO pages.
  history: every listed mainboard IPO since 2016 with its subscription and returns (listing day, then 1 month, 6 months and 1 year
        after listing, against Nifty), kept in research.db (table ipo_history). Built once in the background (about 15-20 minutes:
        NSE answers each IPO in about 5 seconds), then only new listings are added. A stopped build carries on where it left off.
  evidence: past IPOs grouped by how many times their big-institution (QIB) part was subscribed: how they listed and what followed.
  verdict: for one IPO, Python's call from that evidence and fixed red-flag rules.

What the history says (and the rules use): subscription, above all by big institutions, is the best guide to the listing-day move;
it says little about the year after, when most IPOs trailed Nifty. So the default plan is to apply for the listing and sell on the
first day, and to hold only when the business itself would pass the app's share card.
"""

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from stock_research import market_data, news, storage

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ipo_history (symbol TEXT PRIMARY KEY, row TEXT, fetched_at TEXT);
"""


def _connect():
    conn = storage.connect()
    conn.executescript(_SCHEMA)
    return conn


def _get(path: str, get=None) -> object:
    return json.loads((get or news._nse)(news.NSE + path))


def _num(text) -> float | None:
    try:
        return float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _date(text: str | None) -> str | None:
    """'22-DEC-2026', '22-Dec-2026' or '2026-12-22' -> '2026-12-22'; None if it is not a date."""
    t = str(text or "").strip()[:11]
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(t.title() if fmt == "%d-%b-%Y" else t[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return None


# ====================================================================================================
# live
# ====================================================================================================

def _band(text: str | None) -> tuple[float | None, float | None]:
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(text or "").replace(",", ""))]
    return (nums[0], nums[-1]) if nums else (None, None)


def issues(get=None) -> list[dict]:
    """Open and upcoming IPOs (mainboard and SME): [{symbol, company, segment, series, status, start, end, low, high, issue_type, times}]."""
    out = []
    for path, status in (("/api/ipo-current-issue", "Open"), ("/api/all-upcoming-issues?category=ipo", "Upcoming")):
        try:
            rows = _get(path, get) or []
        except Exception:
            rows = []
        for r in rows:
            low, high = _band(r.get("issuePrice"))
            sme = (r.get("segment") or r.get("series") or "").upper() == "SME"
            out.append({"symbol": r["symbol"], "company": r["companyName"], "segment": "SME" if sme else "Mainboard",
                        "series": "SME" if sme else "EQ", "status": "Open" if status == "Open" and r.get("status") == "Active" else status,
                        "start": _date(r.get("issueStartDate")), "end": _date(r.get("issueEndDate")), "low": low, "high": high,
                        "issue_type": r.get("issueType"), "times": _num(r.get("noOfTime"))})
    return out


CLOSED_DAYS = 15          # an IPO that closed more than this long ago and still has no listing date was delayed or withdrawn


def closed(get=None, today: date | None = None) -> list[dict]:
    """IPOs whose bidding is over but which have not listed yet (NSE's past-issues list, no listing date): the final subscription
    is known and allotment and listing are days away. [{symbol, company, segment, series, status, start, end, low, high, ...}]."""
    today = today or date.today()
    out = []
    for r in _get("/api/public-past-issues", get) or []:
        if (r.get("listingDate") or "-") != "-" or r.get("securityType") not in ("Equity", "SME"):
            continue
        end = _date(r.get("ipoEndDate"))
        if not end or end > today.isoformat() or (today - date.fromisoformat(end)).days > CLOSED_DAYS:
            continue
        low, high = _band(r.get("priceRange"))
        sme = r["securityType"] == "SME"
        out.append({"symbol": r["symbol"], "company": r["company"], "segment": "SME" if sme else "Mainboard", "series": "SME" if sme else "EQ",
                    "status": "Closed", "start": _date(r.get("ipoStartDate")), "end": end, "low": low, "high": high,
                    "issue_type": r.get("issueType"), "times": None, **key_dates(end)})
    return sorted(out, key=lambda r: r["end"], reverse=True)


def _working_days_after(day: str, n: int) -> str:
    d = date.fromisoformat(day)
    while n:
        d += timedelta(days=1)
        if market_data._is_trading_day(d):
            n -= 1
    return d.isoformat()


def _working_days_before(day: str, n: int) -> str:
    d = date.fromisoformat(day)
    while n:
        d -= timedelta(days=1)
        if market_data._is_trading_day(d):
            n -= 1
    return d.isoformat()


def allotment_date(d: dict) -> str | None:
    """The allotment day: T+1 after closing, or for a listed IPO two working days before its listing (T+1 vs T+3)."""
    if d.get("end"):
        return key_dates(d["end"])["allotment"]
    if d.get("listing_date"):
        return _working_days_before(d["listing_date"][:10], 2)
    return None


def key_dates(end: str) -> dict:
    """SEBI's T+3 timetable from the closing day T: allotment on T+1, refunds and shares in your demat account on T+2, listing on T+3
    (working days). Expected dates: the registrar and NSE announce the actual ones."""
    return {"allotment": _working_days_after(end, 1), "credit": _working_days_after(end, 2), "listing": _working_days_after(end, 3)}


CAT_NAMES = {"1": "qib", "2": "nii", "3": "retail"}


def subscription(bids: list[dict]) -> dict:
    """Times subscribed by investor type from NSE's bid table: {'qib', 'nii', 'retail', 'total'} (None when not shown yet)."""
    out = {"qib": None, "nii": None, "retail": None, "total": None}
    for b in bids or []:
        key = CAT_NAMES.get(str(b.get("srNo"))) if b.get("srNo") else "total"
        if key:
            out[key] = _num(b.get("noOfTime") or b.get("noOfTotalMeant"))
    return out


def _info(detail: dict) -> dict:
    return {(it.get("title") or "").strip(): str(it.get("value") or "").strip('" ') for it in (detail.get("issueInfo") or {}).get("dataList", [])}


def split(size_text: str, high: float | None) -> dict:
    """Fresh money for the company vs shares sold by the owners (Offer for Sale), in rupees, from NSE's 'Issue Size' sentence."""
    t = size_text.replace(",", "")
    fresh = re.search(r"fresh issue[^.;]*?Rs\.?\s*([\d.]+)\s*(million|crore|lakh)?", t, re.I)
    ofs = re.search(r"offer for sale of up to\s*([\d.]+)\s*equity shares", t, re.I)
    unit = {"million": 1e6, "crore": 1e7, "lakh": 1e5}
    f = float(fresh.group(1)) * unit.get((fresh.group(2) or "million").lower(), 1e6) if fresh else 0.0
    o = float(ofs.group(1)) * high if ofs and high else 0.0
    total = f + o
    return {"fresh": f, "ofs": o, "ofs_share": (o / total) if total else None}


def detail(symbol: str, series: str = "EQ", get=None) -> dict:
    """One issue in full: dates, price band, lot, fresh vs OFS, lead managers, registrar, the offer document link, subscription."""
    d = _get(f"/api/ipo-detail?symbol={symbol}&series={series}", get)
    info = _info(d)
    low, high = _band(info.get("Price Range"))
    sub = subscription(d.get("bidDetails") or [])
    money = split(info.get("Issue Size", ""), high)
    approx = False
    if sub["total"] is None and high and (money["fresh"] + money["ofs"]) > 0:     # SME pages leave 'times' blank: bid / offered
        bid = next((_num(b.get("noOfshareBid") or b.get("noOfsharesBid")) for b in d.get("bidDetails") or [] if not b.get("srNo")), None)
        if bid:
            sub["total"], approx = bid / ((money["fresh"] + money["ofs"]) / high), True
    period = re.findall(r"\d{1,2}-[A-Za-z]{3}-\d{4}", info.get("Issue Period", ""))
    lot = _num((re.search(r"(\d[\d,]*)", info.get("Bid Lot", "")) or [None, None])[1])
    return {"symbol": symbol, "series": series, "company": (d.get("metaInfo") or {}).get("companyName") or d.get("companyName"),
            "industry": (d.get("metaInfo") or {}).get("industry"), "listing_date": (d.get("metaInfo") or {}).get("listingDate"),
            "start": _date(period[0]) if period else None, "end": _date(period[-1]) if period else None, "low": low, "high": high, "lot": lot,
            "face_value": _num((re.search(r"([\d.]+)", info.get("Face Value", "")) or [None, None])[1]),
            "size_text": info.get("Issue Size", ""), **money, "sub_approx": approx,
            "managers": info.get("Book Running Lead Managers", ""), "registrar": info.get("Name of the Registrar", ""),
            "rhp": info.get("Red Herring Prospectus", "") if info.get("Red Herring Prospectus", "").startswith("http") else None,
            "anchor_report": info.get("Anchor Allocation Report", "") if info.get("Anchor Allocation Report", "").startswith("http") else None,
            "sub": sub, "fetched": datetime.now().isoformat(timespec="seconds")}


# ====================================================================================================
# history
# ====================================================================================================

HORIZONS = {"1m": 21, "6m": 126, "1y": 252}


def past_list(get=None) -> list[dict]:
    """Every listed mainboard IPO in NSE's past-issues list: [{symbol, company, listing_date, issue_price, issue_type}]."""
    rows = _get("/api/public-past-issues", get) or []
    out = []
    for r in rows:
        if r.get("securityType") != "Equity" or (r.get("listingDate") or "-") == "-":
            continue
        price = _num(r.get("issuePrice")) or _band(r.get("priceRange"))[1]
        out.append({"symbol": r["symbol"], "company": r["company"], "listing_date": _date(r["listingDate"]), "issue_price": price,
                    "issue_type": r.get("issueType")})
    return out


def split_factor(symbol: str, since: str, splits_fn=None) -> float:
    """How many shares one share became through splits and bonus issues after `since`. Yahoo's prices are adjusted for them, so a
    listing-day price must be multiplied back by this before it is compared with the issue price (Salasar: 2 x 10 x 5 = 100)."""
    if splits_fn is None:
        import yfinance as yf
        from stock_research import config
        splits_fn = lambda s: yf.Ticker(config.yahoo_ticker(s)).splits
    try:
        sp = splits_fn(symbol)
    except Exception:
        return 1.0
    if sp is None or not len(sp):
        return 1.0
    idx = pd.DatetimeIndex(sp.index)
    idx = idx.tz_localize(None) if idx.tz is not None else idx
    after = sp.to_numpy()[idx > pd.Timestamp(since)]
    return float(np.prod(after)) if len(after) else 1.0


def returns_after(symbol: str, listing_date: str, issue_price: float, prices_fn=None, nifty: pd.Series | None = None,
                  factor: float = 1.0) -> dict:
    """Listing-day open and close against the issue price (Yahoo's split-adjusted prices multiplied back by `factor`), then the return
    from the listing-day close after 1 month, 6 months and 1 year, and the same for Nifty (so 'beat Nifty' can be judged)."""
    df = (prices_fn or market_data.load_prices)(symbol)
    if prices_fn is None and (df.empty or df.index[0] > pd.Timestamp(listing_date) + pd.Timedelta(days=5)):
        try:
            market_data.update_prices(symbol)
            df = market_data.load_prices(symbol)
        except Exception:
            pass
    df = df[df.index >= pd.Timestamp(listing_date)]
    if df.empty or not issue_price:
        return {}
    first = df.iloc[0]
    if not first["close"] or first["close"] <= 0:
        return {}
    opened = float(first["open"]) * factor if first["open"] and first["open"] > 0 else None    # Yahoo sometimes has 0 for the open
    out = {"list_open": opened / issue_price - 1 if opened else None, "list_close": float(first["close"]) * factor / issue_price - 1,
           "listed_on": str(df.index[0].date()), "split_factor": factor}
    close0 = float(first["close"])
    for k, n in HORIZONS.items():
        if len(df) > n:
            out[f"r_{k}"] = float(df["close"].iloc[n]) / close0 - 1
            if nifty is not None and len(nifty):
                a = nifty[nifty.index >= df.index[0]]
                b = nifty[nifty.index >= df.index[n]]
                if len(a) and len(b):
                    out[f"n_{k}"] = float(b.iloc[0]) / float(a.iloc[0]) - 1
    return out


def _nifty() -> pd.Series:
    try:
        market_data.update_prices("^NSEI")
    except Exception:
        pass
    df = market_data.load_prices("^NSEI")
    return df["close"] if len(df) else pd.Series(dtype=float)


def history_rows() -> list[dict]:
    with closing(_connect()) as conn:
        return [json.loads(r[0]) for r in conn.execute("SELECT row FROM ipo_history")]


def build_history(progress=None, get=None, prices_fn=None, workers: int = 4, refresh_days: int = 30) -> int:
    """Add every listed mainboard IPO not yet in the history (and refresh those listed in the last year, whose 6-month and 1-year returns
    fill in over time). Saves each IPO as it is done, so a stopped build carries on. Returns how many were added or refreshed."""
    past = past_list(get)
    with closing(_connect()) as conn:
        have = {s: (json.loads(r), at) for s, r, at in conn.execute("SELECT symbol, row, fetched_at FROM ipo_history")}
    cutoff = (date.today() - timedelta(days=400)).isoformat()
    stale = (datetime.now() - timedelta(days=refresh_days)).isoformat()
    todo = [p for p in past if p["symbol"] not in have or (p["listing_date"] >= cutoff and have[p["symbol"]][1] < stale)]
    nifty = prices_fn("^NSEI")["close"] if prices_fn else _nifty()
    if progress:
        progress(len(past) - len(todo), len(past), "")
    done = len(past) - len(todo)

    def one(p):
        try:
            d = detail(p["symbol"], "EQ", get)
        except Exception:
            d = {"sub": {"qib": None, "nii": None, "retail": None, "total": None}, "ofs_share": None, "industry": None}
        row = {**p, **{k: d["sub"][k] for k in ("qib", "nii", "retail", "total")}, "ofs_share": d.get("ofs_share"), "industry": d.get("industry")}
        try:
            factor = 1.0 if prices_fn else split_factor(p["symbol"], p["listing_date"])
            row.update(returns_after(p["symbol"], p["listing_date"], p["issue_price"], prices_fn, nifty, factor))
        except Exception:
            pass
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for f in as_completed([pool.submit(one, p) for p in todo]):
            row = f.result()
            with closing(_connect()) as conn, conn:
                conn.execute("INSERT OR REPLACE INTO ipo_history VALUES (?,?,?)", (row["symbol"], json.dumps(row), datetime.now().isoformat(timespec="seconds")))
            done += 1
            if progress:
                progress(done, len(past), row["symbol"])
    return len(todo)


def fix_splits(workers: int = 8, splits_fn=None) -> int:
    """Recompute the listing-day figures of every saved IPO with its split factor (for histories built before splits were handled)."""
    rows = history_rows()
    nifty = _nifty() if splits_fn is None else pd.Series(dtype=float)

    def one(r):
        f = split_factor(r["symbol"], r["listing_date"], splits_fn)
        if f == r.get("split_factor", 1.0) and "split_factor" in r:
            return None
        r.update(returns_after(r["symbol"], r["listing_date"], r["issue_price"], None, nifty if len(nifty) else None, f))
        return r
    n = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for r in pool.map(one, rows):
            if r:
                with closing(_connect()) as conn, conn:
                    conn.execute("INSERT OR REPLACE INTO ipo_history VALUES (?,?,?)", (r["symbol"], json.dumps(r), datetime.now().isoformat(timespec="seconds")))
                n += 1
    return n


_job: dict = {"running": False}
_lock = threading.Lock()


def start_build(**kw) -> bool:
    """Build or update the history in a background thread (the screen polls status()). False if a build is already running."""
    with _lock:
        if _job.get("running"):
            return False
        _job.clear()
        _job.update(running=True, done=0, total=0, current="", error=None)

    def step(n, total, sym):
        _job.update(done=n, total=total, current=sym)

    def work():
        try:
            build_history(progress=step, **kw)
        except Exception as exc:
            _job["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        finally:
            _job["running"] = False
    threading.Thread(target=work, name="ipo-history", daemon=True).start()
    return True


def status() -> dict:
    return dict(_job) if _job else {"running": False}


# ====================================================================================================
# evidence
# Past IPOs grouped by how many times the big-institution part was subscribed. Institutions research an issue before bidding, so their
# demand is the most telling number; the total is used when the institution figure is missing.
# ====================================================================================================

PLAUSIBLE = (-0.6, 3.0)      # listing-day moves outside this are data errors (a bonus issue Yahoo does not list as a split), left out
TIERS = [(0, 1, "under 1x"), (1, 5, "1-5x"), (5, 20, "5-20x"), (20, 75, "20-75x"), (75, 1e9, "75x or more")]
MIN_SAMPLE = 8


def tier_of(x: float | None) -> str | None:
    if x is None:
        return None
    return next(name for lo, hi, name in TIERS if lo <= x < hi)


def _demand(r: dict) -> float | None:
    return r.get("qib") if r.get("qib") is not None else r.get("total")


def _stats(vals: list[float]) -> dict:
    a = np.array([v for v in vals if v is not None and np.isfinite(v)])
    if not len(a):
        return {"n": 0}
    return {"n": int(len(a)), "median": float(np.median(a)), "up_share": float((a > 0).mean()), "p10": float(np.percentile(a, 10)),
            "p90": float(np.percentile(a, 90))}


def evidence(rows: list[dict] | None = None) -> dict:
    """Per demand tier: listing-day gain (from the issue price), and what followed from the listing-day close (and against Nifty).
    Also how IPOs that opened below their issue price did, and the rank correlation of demand with the listing gain."""
    rows = rows if rows is not None else history_rows()
    rows = [r for r in rows if r.get("list_close") is not None and PLAUSIBLE[0] <= r["list_close"] <= PLAUSIBLE[1]]
    out = {"tiers": {}, "n": len(rows)}
    for lo, hi, name in TIERS:
        g = [r for r in rows if (d := _demand(r)) is not None and lo <= d < hi]
        t = {"listing": _stats([r["list_close"] for r in g]), "open": _stats([r["list_open"] for r in g]),
             "open_to_close": _stats([(1 + r["list_close"]) / (1 + r["list_open"]) - 1 for r in g if r.get("list_open") is not None])}
        for k in HORIZONS:
            t[k] = _stats([r[f"r_{k}"] for r in g if f"r_{k}" in r])
            beat = [r[f"r_{k}"] - r[f"n_{k}"] for r in g if f"r_{k}" in r and f"n_{k}" in r]
            t[f"{k}_vs_nifty"] = _stats(beat)
        out["tiers"][name] = t
    below = [r for r in rows if r.get("list_open") is not None and r["list_open"] < 0]
    out["opened_below"] = {k: _stats([r[f"r_{k}"] for r in below if f"r_{k}" in r]) for k in HORIZONS}   # list_open None rows excluded above
    out["opened_below"]["n"] = len(below)
    pairs = [(_demand(r), r["list_close"]) for r in rows if _demand(r) is not None]
    if len(pairs) >= 10:
        out["rank_corr"] = float(pd.Series([p[0] for p in pairs]).rank().corr(pd.Series([p[1] for p in pairs]).rank()))
    all_1y = [r["r_1y"] - r["n_1y"] for r in rows if "r_1y" in r and "n_1y" in r]
    out["all_1y_vs_nifty"] = _stats(all_1y)
    return out


# ====================================================================================================
# verdict
# ====================================================================================================

APPLY_MEDIAN, APPLY_UP = 0.10, 0.75     # a demand tier whose IPOs typically listed 10%+ up, 3 in 4 above the issue price: apply
SKIP_MEDIAN, SKIP_UP = 0.0, 0.55        # typically flat or down, or barely more often up than down: skip
OFS_HEAVY = 0.75                        # three quarters or more of the money goes to the owners selling, not the company
ANCHOR_DAYS = (30, 90)                  # anchor investors may sell half their shares 30 days after ALLOTMENT, the rest after 90 (SEBI)


def verdict(d: dict, ev: dict | None = None, today: date | None = None, sme: bool = False) -> dict:
    """The call for one IPO: apply or skip (for the listing), the listing-day range, the hold plan and the dates to watch."""
    ev = ev if ev is not None else evidence()
    today = today or date.today()
    started = d.get("start") is None or today.isoformat() >= d["start"]
    demand = _demand(d["sub"]) if started else None            # an issue that has not opened shows 0x: that is 'no figures yet'
    tier = tier_of(demand)
    who = "institutions" if d["sub"].get("qib") is not None else "total demand"     # SME lists show only the total
    t = ev["tiers"].get(tier) if tier else None
    lst = t["listing"] if t else {"n": 0}
    reasons, flags = [], []
    final = d.get("end") is not None and today.isoformat() >= d["end"]
    if demand is None:
        call, why = "Wait for the subscription figures", "Institutions bid mostly on the last day; check again on the evening of the closing day."
    elif lst.get("n", 0) < MIN_SAMPLE:
        call, why = "Not enough history yet", f"Only {lst.get('n', 0)} past IPOs had demand like this; build or update the IPO history."
    elif lst["median"] >= APPLY_MEDIAN and lst["up_share"] >= APPLY_UP:
        call, why = "Apply (for the listing)", f"Past IPOs with {who} {tier} subscribed listed a median {lst['median']:+.0%}, above the issue price {lst['up_share']:.0%} of the time."
    elif lst["median"] <= SKIP_MEDIAN or lst["up_share"] < SKIP_UP:
        call, why = "Skip", f"Past IPOs with {who} {tier} subscribed listed a median {lst['median']:+.0%}; only {lst['up_share']:.0%} listed above the issue price."
    else:
        call, why = "Optional: a small application at most", f"Past IPOs with {who} {tier} subscribed listed a median {lst['median']:+.0%}, up {lst['up_share']:.0%} of the time: a modest edge."
    if not final and demand is not None and not call.startswith("Not enough"):
        lean = call.split(":")[0].replace(" (for the listing)", "").lower()
        why = (f"So far it leans '{lean}': {why} But bidding closes on {d['end']} and institutions bid mostly on the last day, so check "
               "again that evening before deciding.")
        call = "Too early to call"
    if d.get("ofs_share") is not None and d["ofs_share"] >= OFS_HEAVY:
        flags.append(f"{d['ofs_share']:.0%} of the money goes to the owners selling their shares (Offer for Sale), not into the company.")
    if sme:
        flags.append("SME IPO: smaller companies, bigger lots, thinner trading, and the history here is from mainboard IPOs only.")
    if call.startswith("Apply") and flags and (sme or (d.get("ofs_share") or 0) >= OFS_HEAVY):
        call = "Optional: a small application at most"
    listing_plan = []
    if final and t and not d.get("listing_date"):       # bidding is over: what to do on listing day if you were allotted shares
        o, oc = t["open"], t["open_to_close"]
        if o.get("n", 0) >= MIN_SAMPLE:
            listing_plan.append(f"Expected open: past IPOs like this opened a median {o['median']:+.0%} from the issue price "
                                f"(1 in 10 below {o['p10']:+.0%}, 1 in 10 above {o['p90']:+.0%}).")
        if oc.get("n", 0) >= MIN_SAMPLE:
            if oc["median"] < 0:
                listing_plan.append(f"Sell at the open rather than wait: from the opening price to the close, IPOs like this fell a median "
                                    f"{-oc['median']:.1%} on listing day (rose only {oc['up_share']:.0%} of the time).")
            else:
                listing_plan.append(f"No rush at the open: from the opening price to the close, IPOs like this rose a median {oc['median']:+.1%} "
                                    f"on listing day ({oc['up_share']:.0%} of the time). Selling by the close has done at least as well.")
        ob1 = ev.get("opened_below", {}).get("1m", {})
        listing_plan.append("If it opens below the issue price: sell if it closes 10% under the issue price; otherwise give it a month"
                            + (f" (past IPOs that opened below were up a month later {ob1['up_share']:.0%} of the time, median {ob1['median']:+.0%})."
                               if ob1.get("n", 0) >= MIN_SAMPLE else "."))
    # hold plan from what followed listing for IPOs in the same tier
    plan, after = [], {}
    if t:
        after = {k: t[f"{k}_vs_nifty"] for k in HORIZONS}
        y = after["1y"]
        if y.get("n", 0) >= MIN_SAMPLE and y["median"] < 0:
            plan.append(f"Sell on the listing day: after listing, IPOs like this trailed Nifty by a median {-y['median']:.0%} over the next year "
                        f"(beat it only {y['up_share']:.0%} of the time).")
        elif y.get("n", 0) >= MIN_SAMPLE:
            plan.append(f"Holding has paid for IPOs like this: a median {y['median']:+.0%} against Nifty in the year after listing. Keep it only if its "
                        "share card later says the business and price are good.")
    ob = ev.get("opened_below", {})
    if ob.get("1m", {}).get("n", 0) >= MIN_SAMPLE and not listing_plan:      # already said in the listing-day plan when there is one
        plan.append(f"If it opens below the issue price: past IPOs that did were up from the listing close after 1 month "
                    f"{ob['1m']['up_share']:.0%} of the time (median {ob['1m']['median']:+.0%}). Set a stop: sell if it closes 10% under the issue price.")
    if call == "Skip":                                  # no hold plan for an IPO the call says to skip
        plan = ["Skipped: if you still like the business, look at its share card after its first month of trading, when the "
                "listing-day swings and the first lock-in are behind it."]
    dates = []
    if allotment_date(d):
        base = date.fromisoformat(allotment_date(d))
        for days in ANCHOR_DAYS:
            dates.append({"date": (base + timedelta(days=days)).isoformat(), "what": f"Anchor investors' lock-in ends ({'half' if days == 30 else 'the rest'} of their shares): selling often weighs on the price around this date."})
        dates.append({"date": (base + timedelta(days=548)).isoformat(), "what": "The promoters' minimum lock-in (18 months) ends for most of their shares."})
    return {"listing_plan": listing_plan, "call": call, "why": why, "tier": tier, "who": who, "demand": demand, "listing": lst, "after": after, "flags": flags, "plan": plan,
            "dates": dates, "final": final, "evidence_n": ev.get("n", 0), "rank_corr": ev.get("rank_corr")}


def ipo_lines(d: dict, v: dict) -> list[str]:
    """The IPO and its call as fact lines for the chat model."""
    s = d["sub"]
    sub = ", ".join(f"{k.upper() if k == 'qib' else k} {s[k]:.1f}x" for k in ("qib", "nii", "retail", "total") if s.get(k) is not None)
    out = [f"IPO: {d.get('company')} ({d['symbol']}), {d.get('start')} to {d.get('end')}, price band ₹{d.get('low'):,.0f}-₹{d.get('high'):,.0f}, lot "
           f"{d.get('lot') or 'n/a'} shares" + (f" (₹{d['lot'] * d['high']:,.0f} at the top of the band)" if d.get("lot") and d.get("high") else "") + ".",
           f"Subscription so far: {sub or 'not yet shown'}." + ("" if v["final"] else " Not final: most institutional bids come on the last day."),
           f"Call (Python rules on {v['evidence_n']} past mainboard IPOs): {v['call']}. {v['why']}"]
    if d.get("ofs_share") is not None:
        out.append(f"Of the money raised, {1 - d['ofs_share']:.0%} is fresh money for the company and {d['ofs_share']:.0%} goes to owners selling (OFS).")
    lst = v["listing"]
    if lst.get("n", 0) >= MIN_SAMPLE:
        out.append(f"Listing day for past IPOs with this demand: median {lst['median']:+.0%}; 1 in 10 did worse than {lst['p10']:+.0%}, 1 in 10 better than {lst['p90']:+.0%}.")
    out += [f"Listing day: {p}" for p in v.get("listing_plan", [])]
    out += [f"Hold plan: {p}" for p in v["plan"]] + [f"Watch out: {f}" for f in v["flags"]]
    out += [f"Date to watch, {x['date']}: {x['what']}" for x in v["dates"]]
    return out


if __name__ == "__main__":
    import sys
    n = build_history(progress=lambda done, total, sym: print(f"\r{done}/{total} {sym:<15}", end="", flush=True))
    print(f"\nAdded or refreshed {n} IPOs.")
    ev = evidence()
    print(f"{ev['n']} IPOs with listing prices; rank correlation of institutional demand with the listing gain: {ev.get('rank_corr')}")
    for name, t in ev["tiers"].items():
        l, y = t["listing"], t["1y_vs_nifty"]
        if l.get("n"):
            print(f"{name:<12} n={l['n']:<4} listing median {l['median']:+.1%} up {l['up_share']:.0%} | 1y vs Nifty median {y.get('median', float('nan')):+.1%} (n={y.get('n', 0)})")
    sys.exit(0)
