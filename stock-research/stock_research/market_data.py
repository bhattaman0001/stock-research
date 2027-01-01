"""Market data: market hours and holidays, price storage and download, and finding anything listed on NSE/BSE.

Parts (each section below keeps its own notes):
  market: NSE market hours in Indian time: is the market open, and how long until it opens or closes.
  ddsearch: Yahoo search helpers and sector naming used by the NSE/BSE search.
  price_data: Daily prices: SQLite storage, Yahoo download, data-quality checks.
  instruments: Find anything listed on NSE or BSE from a name, a ticker or a BSE scrip code, and say what kind of instrument it is.
"""

import logging
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from stock_research import sources
from stock_research import config


# ====================================================================================================
# market
# NSE market hours in Indian time: is the market open, and how long until it opens or closes.
#
# Pre-open 09:00-09:15, regular session 09:15-15:30, Monday to Friday. Exchange holidays are NOT known here: add their dates
# (as "YYYY-MM-DD") to config.MARKET_HOLIDAYS and they will show as closed.
# ====================================================================================================

IST = ZoneInfo("Asia/Kolkata")
PRE_OPEN, OPEN, CLOSE = time(9, 0), time(9, 15), time(15, 30)


def _is_trading_day(d) -> bool:
    return d.weekday() < 5 and d.isoformat() not in config.MARKET_HOLIDAYS


def _span(delta: timedelta) -> str:
    mins = int(delta.total_seconds() // 60)
    days, rest = divmod(mins, 1440)
    hours, minutes = divmod(rest, 60)
    return " ".join(p for p in (f"{days}d" if days else "", f"{hours}h" if hours else "", f"{minutes}m" if minutes or not (days or hours) else "") if p)


def holiday_name(d) -> str | None:
    return config.HOLIDAY_NAMES.get(d.isoformat()) or ("Market holiday" if d.isoformat() in config.MARKET_HOLIDAYS else None)


def upcoming_holidays(today=None, limit: int = 5) -> list[tuple[str, str]]:
    """The next listed weekday holidays as [(date text, name)]."""
    today = today or datetime.now(IST).date()
    days = sorted(d for d in config.MARKET_HOLIDAYS if d >= today.isoformat())[:limit]
    return [(f"{datetime.fromisoformat(d):%a %d %b %Y}", holiday_name(datetime.fromisoformat(d).date()) or "") for d in days]


def status(now: datetime | None = None) -> dict:
    """{'state': 'open' | 'pre-open' | 'closed', 'now': aware datetime, 'text': plain-language line}."""
    now = (now or datetime.now(IST)).astimezone(IST)
    today, t = now.date(), now.time()
    at = lambda d, tm: datetime.combine(d, tm, IST)
    if _is_trading_day(today) and OPEN <= t < CLOSE:
        return {"state": "open", "now": now, "text": f"Market open. Closes at 15:30 IST, in {_span(at(today, CLOSE) - now)}."}
    if _is_trading_day(today) and PRE_OPEN <= t < OPEN:
        return {"state": "pre-open", "now": now, "text": f"Pre-open session. Trading starts at 09:15 IST, in {_span(at(today, OPEN) - now)}."}
    nxt = today if _is_trading_day(today) and t < PRE_OPEN else today + timedelta(days=1)
    while not _is_trading_day(nxt):
        nxt += timedelta(days=1)
    when = at(nxt, OPEN)
    if holiday_name(today) and today.weekday() < 5:
        return {"state": "closed", "now": now, "text": f"Market closed today for {holiday_name(today)}. Opens {when:%a %d %b} at 09:15 IST, in {_span(when - now)}."}
    return {"state": "closed", "now": now, "text": f"Market closed. Opens {when:%a %d %b} at 09:15 IST, in {_span(when - now)}."}


# ====================================================================================================
# ddsearch
# Yahoo search helpers and sector naming used by the NSE/BSE search.
# ====================================================================================================

def _yahoo_search(query: str) -> list[dict]:
    import yfinance as yf
    return yf.Search(query, max_results=15, news_count=0).quotes


def _query_variants(query: str) -> list[str]:
    """The query as typed, then with punctuation spaced out, then shorter prefixes, so abbreviations still find the company."""
    words = re.findall(r"[A-Za-z0-9&]+", query)
    variants = [query, " ".join(words)] + [" ".join(words[:n]) for n in range(len(words) - 1, 0, -1)]
    out: list[str] = []
    for v in variants:
        if len(v) >= 2 and v not in out:
            out.append(v)
    return out


UNIT_TRUST_WORDS = ("reit", "invit", "trust", "real estate investment", "infrastructure investment")


def classify_sector(info: dict) -> str:
    """Map Yahoo's profile to our sector names. 'Banking' and 'REIT' matter: they pick the bank / REIT scoring formula."""
    industry = info.get("industry") or ""
    name = (info.get("longName") or info.get("shortName") or "").lower()
    if "reit" in industry.lower() or (info.get("quoteType") == "MUTUALFUND" and any(w in name for w in UNIT_TRUST_WORDS)):
        return "REIT"                                                # REIT and InvIT units; Yahoo files them as funds
    if industry.startswith("Banks"):
        return "Banking"
    return info.get("sector") or "Unknown"


# ====================================================================================================
# price_data
# Daily prices: SQLite storage, Yahoo download, data-quality checks.
#
# python -m stock_research.price_data [fetch|check] [SYMBOL ...]
# ====================================================================================================

# ---------------------------------------------------------------- price storage (SQLite)

COLS = ["open", "high", "low", "close", "volume"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT NOT NULL, date TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (symbol, date)
)"""


def _connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute(_SCHEMA)
    return conn


def upsert_prices(symbol: str, df: pd.DataFrame) -> int:
    """df: DatetimeIndex + open/high/low/close/volume. Returns rows written."""
    if df.empty:
        return 0
    rows = [
        (symbol, pd.Timestamp(str(idx)).strftime("%Y-%m-%d"), *(None if pd.isna(r[c]) else float(r[c]) for c in COLS))
        for idx, r in df.iterrows()
    ]
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO prices VALUES (?,?,?,?,?,?,?)", rows)
    return len(rows)


# Breaks in Yahoo's history (checked 31 Dec 2026 against company and exchange filings): (break date, factor). Prices before the
# break are multiplied by the factor, volume divided by it, as an exchange's adjusted chart does. Splits and bonuses: Yahoo often
# applies the ratio from the wrong day (1 Jan of the year), so the break is set where Yahoo's prices jump, and the exact ratio is
# used. Demergers, which Yahoo never adjusts: the ex-day open over the previous close. Real falls are not listed (PB Fintech
# 24 Sep 2026, Yes Bank Mar 2020, Ruchi Soya/Patanjali Jan 2020). Unexplained and left alone: J&KBANK Feb 2017, IRBINVIT May 2022.
# ponytail: a hand-kept list; add a line when a new break is found (tests/test_market_data lists the scan).
GLITCH = 0.4                                       # a close 40% off the day before, then back: a bad bar
ADJUSTMENTS: dict[str, list[tuple[str, float]]] = {
    "MOTILALOFS": [("2024-01-01", 0.25)],          # 3:1 bonus (ex 10 Jun 2024)
    "CGCL": [("2024-01-01", 0.25)],                # 1:2 split + 1:1 bonus (ex 5 Mar 2024)
    "GPIL": [("2024-01-01", 0.2)],                 # 1:5 split (ex 4 Oct 2024)
    "PARAS": [("2025-01-01", 0.5)],                # 1:2 split (ex 4 Jul 2025)
    "BANSALWIRE": [("2026-10-06", 0.2)],           # 1:5 split
    "CDSL": [("2017-07-03", 0.5)],                 # listing-day row left out of Yahoo's 1:1 bonus adjustment (2024)
    "ABREL": [("2019-10-11", 0.4421)],             # Century Textiles: cement demerged into UltraTech
    "TMPV": [("2025-10-14", 0.6054)],              # Tata Motors: commercial vehicles demerged
    "QUESS": [("2025-04-15", 0.4695)],             # demerger of Digitide and Bluspring
    "SHANKARA": [("2025-09-24", 0.2574)],          # demerger of Shankara Buildpro
    "VEDL": [("2026-04-30", 0.3742)],              # demerger into five companies
    "HEGAM": [("2026-09-07", 0.357)],              # HEG: graphite business demerged
    "VERANDA": [("2026-10-06", 0.1335)],           # demerger of J.K. Shah Commerce Education
}


def _glitches(c) -> "np.ndarray":
    """Bad bars: a run of 1-3 closes more than 40% from the close before it, after which the price comes back within 10% of that
    close (GOLDBEES at a hundredth of its price in Dec 2019, Muhurat-session spikes). A real crash does not snap back, and the
    newest day has nothing after it, so both are kept."""
    import numpy as np
    bad = np.zeros(len(c), dtype=bool)
    i = 1
    while i < len(c):
        if c[i - 1] and abs(c[i] / c[i - 1] - 1) > GLITCH:
            for n in (1, 2, 3):
                if i + n < len(c) and abs(c[i + n] / c[i - 1] - 1) <= 0.10 and all(abs(c[k] / c[i - 1] - 1) > GLITCH for k in range(i, i + n)):
                    bad[i:i + n] = True
                    i += n
                    break
        i += 1
    return bad


def load_prices(symbol: str) -> pd.DataFrame:
    with closing(_connect()) as conn:
        df = pd.read_sql_query(
            "SELECT date, open, high, low, close, volume FROM prices WHERE symbol=? ORDER BY date",
            conn, params=(symbol,), parse_dates=["date"], index_col="date",
        )
    return _clean(symbol, df)


def _clean(symbol: str, df: pd.DataFrame) -> pd.DataFrame:
    """Glitch bars out, then the corporate actions Yahoo never adjusted: the same for one share or many."""
    df = df[~_glitches(df["close"].to_numpy())]
    for ex, factor in ADJUSTMENTS.get(symbol, []):
        before = df.index < pd.Timestamp(ex)
        df.loc[before, ["open", "high", "low", "close"]] *= factor
        df.loc[before, "volume"] /= factor
    return df


def load_prices_many(symbols) -> dict[str, pd.DataFrame]:
    """load_prices for many shares in one query, exactly the same frames; shares with no prices are left out."""
    symbols = list(symbols)
    if not symbols:
        return {}
    with closing(_connect()) as conn:
        df = pd.read_sql_query(
            f"SELECT symbol, date, open, high, low, close, volume FROM prices WHERE symbol IN ({','.join('?' * len(symbols))}) "
            "ORDER BY symbol, date", conn, params=symbols, parse_dates=["date"], index_col="date")
    return {sym: _clean(sym, g.drop(columns="symbol")) for sym, g in df.groupby("symbol", sort=False)}


def last_date(symbol: str) -> pd.Timestamp | None:
    with closing(_connect()) as conn:
        (d,) = conn.execute("SELECT MAX(date) FROM prices WHERE symbol=?", (symbol,)).fetchone()
    return pd.Timestamp(d) if d else None


# ---------------------------------------------------------------- price download (Yahoo)

log = logging.getLogger(__name__)


@sources.track("yahoo")
def _download(symbol: str, start: date) -> pd.DataFrame:
    # auto_adjust=True -> prices already adjusted for splits/bonus/dividends
    df = yf.download(config.yahoo_ticker(symbol), start=start.isoformat(), auto_adjust=True,
                     progress=False, threads=False)
    if df is None or df.empty:                      # yfinance's type hints allow None
        return pd.DataFrame(columns=COLS)
    if isinstance(df.columns, pd.MultiIndex):       # newer yfinance returns (field, ticker)
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns=str.lower)[COLS]
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df.dropna(subset=["close"])


def refresh_prices(symbol: str) -> int:
    """Download the full price history again and overwrite the saved days (Yahoo revises old prices for splits and dividends)."""
    return upsert_prices(symbol, _download(symbol, date.today() - timedelta(days=365 * config.YEARS_OF_HISTORY)))


OVERLAP_DAYS = 14          # calendar days re-read before the last stored day, to notice Yahoo revising old prices
REVISED = 0.02             # a stored close more than 2% from Yahoo's for the same day: history was adjusted (bonus, split)


def update_prices(symbol: str) -> int:
    """Fetch the candles from the last day we hold onward (that day again too, since one stored during market hours is only part
    of the day), with two weeks before it. If Yahoo's closes for those weeks no longer match the saved ones, Yahoo has adjusted
    its history for a bonus or split since we saved it: the whole history is downloaded again, so no old unadjusted price stays."""
    last = last_date(symbol)
    if last is None:
        return refresh_prices(symbol)
    if last.date() > date.today():
        return 0
    last_day = last.date()
    new = _download(symbol, last_day - timedelta(days=OVERLAP_DAYS))
    old = load_prices(symbol)["close"]
    both = pd.concat([old, new["close"].rename("new")], axis=1, join="inner").iloc[:-1] if len(new) else pd.DataFrame()
    both = both[both.index.date < last_day] if len(both) else both               # the last stored day may be partial
    if len(both) and ((both["new"] / both["close"] - 1).abs() > REVISED).any():
        full = _download(symbol, date.today() - timedelta(days=365 * config.YEARS_OF_HISTORY))
        if not full.empty:                             # replace only once the new history is in hand
            log.info("%s: Yahoo revised its history, reloading it", symbol)
            with closing(_connect()) as conn, conn:
                conn.execute("DELETE FROM prices WHERE symbol=?", (symbol,))
            return upsert_prices(symbol, full)
        return 0                                       # Yahoo failed: keep the old consistent history and try again next time
    return upsert_prices(symbol, new)


# ====================================================================================================
# instruments
# Find anything listed on NSE or BSE from a name, a ticker or a BSE scrip code, and say what kind of instrument it is.
#
# Kinds: stock, reit (REIT/InvIT units), bank, etf, bond_fund (gilt, bond, liquid, target-maturity ETFs and funds), index.
# ====================================================================================================

BOND_WORDS = ("gilt", "bond", "g-sec", "gsec", "liquid", "sdl", "treasury", "t-bill", "money market", "overnight", "target maturity",
              "10 yr", "10yr", "g sec", "debt")
TICKERISH = re.compile(r"^(\^?[A-Za-z0-9&]{1,12}(-[A-Za-z0-9]{1,6})?)(\.(NS|BO))?$")      # real tickers are short: a long phrase is a name, not a guess worth sending to Yahoo
logging.getLogger("yfinance").setLevel(logging.CRITICAL)           # probing a guessed ticker that does not exist is normal: keep the terminal quiet


def classify(info: dict, name: str = "", quote_type: str = "") -> str:
    """What sort of thing this is, from Yahoo's profile. Picks which numbers make sense (a bond fund has no P/E)."""
    qt = (quote_type or info.get("quoteType") or "").upper()
    label = (name or info.get("longName") or info.get("shortName") or "").lower()
    if qt == "INDEX":
        return "index"
    sector = classify_sector(info) if info else "Unknown"
    if sector == "REIT" or re.search(r"\breit\b|\binvit\b|investment trust", label):     # Yahoo files Indian REITs/InvITs as plain equity
        return "reit"
    if any(w in label for w in BOND_WORDS):
        return "bond_fund"
    if qt == "ETF" or "etf" in label or "bees" in label:
        return "etf"
    return "bank" if sector == "Banking" else "stock"


def _symbol_from(raw: str) -> tuple[str, str]:
    """Yahoo ticker -> (our symbol, exchange). NSE tickers lose '.NS'; BSE-only ones keep '.BO' so they stay distinct."""
    if raw.endswith(config.NSE_SUFFIX):
        return raw[:-3], "NSE"
    if raw.endswith(config.BSE_SUFFIX):
        return raw, "BSE"
    return raw, "Index" if raw.startswith("^") else "NSE"


def _has_prices(symbol: str) -> bool:
    from datetime import date

    import pandas as pd
    pass  # (import merged)
    return not _download(symbol, date.today() - pd.Timedelta(days=10)).empty


def suggest(text: str, limit: int = 3) -> list[str]:
    """Close spellings of a name that found nothing: symbols with stored prices and the names in the Nifty lists the scanner keeps."""
    import difflib
    from contextlib import closing as _closing
    from stock_research import storage
    with _closing(_connect()) as conn:
        names = {r[0]: r[0] for r in conn.execute("SELECT DISTINCT symbol FROM prices") if not r[0].startswith("^")}
    try:
        with _closing(storage.connect()) as conn:
            names.update({re.sub(r"\s+(ltd|limited)\.?$", "", n, flags=re.I).lower(): s for s, n in conn.execute("SELECT DISTINCT symbol, name FROM index_members")})
    except Exception:
        pass
    q = text.strip()
    keys = difflib.get_close_matches(q.upper(), list(names), n=limit * 2, cutoff=0.75)        # symbols: RELLIANCE -> RELIANCE
    keys += difflib.get_close_matches(q.lower(), list(names), n=limit * 2, cutoff=0.75)       # names: tata motor -> tata motors
    out = []
    for k in keys:
        if names[k] not in out:
            out.append(names[k])
    return out[:limit]


def search_listed(query: str, search_fn=None, exists=None, limit: int = 8) -> list[dict]:
    """Candidates for what the user typed: [{symbol, name, kind, exchange, quote_type}], best first.
    A ticker-like query is checked directly while Yahoo's name search runs at the same time."""
    query = query.strip()
    if len(query) < 2:
        return []
    exists = exists or _has_prices
    search_fn = search_fn or _yahoo_search

    def by_name() -> list[dict]:
        hits: list[dict] = []
        for attempt in _query_variants(query):       # Yahoo matches whole words, so fall back to shorter prefixes
            hits = list(search_fn(attempt))
            if any(h.get("quoteType") in ("EQUITY", "ETF", "INDEX", "MUTUALFUND") for h in hits):
                break
        return hits

    def direct() -> str | None:
        if not TICKERISH.match(query):
            return None
        raw = query.upper()
        if raw.startswith("^") or raw.endswith((".NS", ".BO")):
            guesses = [raw]
        else:
            guesses = [raw + ".BO"] if raw.isdigit() else [raw + ".NS", raw + ".BO"]          # a bare number is a BSE scrip code
        for g in guesses:
            sym = _symbol_from(g)[0]
            if exists(sym):
                return g
        return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_name, f_direct = pool.submit(by_name), pool.submit(direct)
        try:
            hits = f_name.result()
        except Exception:
            hits = []
        exact = f_direct.result()

    found: dict[str, dict] = {}
    if exact:
        sym, exch = _symbol_from(exact)
        found[sym] = {"symbol": sym, "name": sym, "exchange": exch, "quote_type": "INDEX" if sym.startswith("^") else "EQUITY", "exact": True}
    for q in hits:
        raw, qt = str(q.get("symbol", "")), q.get("quoteType")
        if qt not in ("EQUITY", "ETF", "INDEX", "MUTUALFUND"):
            continue
        if not (raw.startswith("^") or raw.endswith((".NS", ".BO"))):
            continue
        if qt == "MUTUALFUND" and not any(w in (q.get("longname") or q.get("shortname") or "").lower() for w in ("trust", "reit", "invit")):
            continue                                                # ordinary mutual funds have NAVs, not market prices
        sym, exch = _symbol_from(raw)
        if exch == "NSE" and "-" in sym:
            sym = sym.split("-")[0]                                 # share series (NXST-RR) map to the plain NSE ticker
        name = q.get("longname") or q.get("shortname") or sym
        row = found.setdefault(sym, {"symbol": sym, "name": name, "exchange": exch, "quote_type": qt})
        if row.get("exact") and row["name"] == sym:
            row.update(name=name, quote_type=qt)
        if row["name"].isupper() and not str(name).isupper():
            row["name"] = name
    rows = sorted(found.values(), key=lambda r: not r.get("exact"))          # stable: Yahoo's own relevance order otherwise
    out = []
    for r in rows:
        kind = classify({}, r["name"], r["quote_type"])
        out.append({"symbol": r["symbol"], "name": r["name"], "kind": kind, "exchange": r["exchange"], "quote_type": r["quote_type"]})
    # drop a BSE listing when the same company is already offered on NSE under its plain name
    seen_names = {o["name"].lower() for o in out if o["exchange"] == "NSE"}
    out = [o for o in out if not (o["exchange"] == "BSE" and o["name"].lower() in seen_names)]
    return out[:limit]


# ---------------------------------------------------------------- live quote and today's intraday bars (Yahoo)
# Yahoo's 1-minute bars for NSE shares run up to the current minute while the market is open (checked 22 Dec 2026: the 12:57 bar was
# there at 12:57). When the market is closed, the same request returns the LAST session, whatever day that was.

def _yahoo_history(symbol: str, period: str, interval: str) -> pd.DataFrame:
    import yfinance as yf
    return yf.Ticker(config.yahoo_ticker(symbol)).history(period=period, interval=interval, auto_adjust=False)


def live_quote(symbol: str, history=None, now: datetime | None = None) -> dict | None:
    """The latest price and today's (or the last session's) open, high, low and volume, with its 5-minute bars.
    session = 'live' when the bars are from today and the market is open, else 'last' (the most recent finished session)."""
    get = history or _yahoo_history
    bars = get(symbol, "1d", "1m")
    if bars is None or bars.empty:
        return None
    bars = bars.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
    idx = pd.DatetimeIndex(bars.index)
    bars.index = idx.tz_convert(IST) if idx.tz is not None else idx.tz_localize(IST)
    day = bars.index[-1].date()
    daily = get(symbol, "5d", "1d")
    daily = daily.rename(columns=str.lower) if daily is not None else pd.DataFrame()
    prev = None
    if not daily.empty:
        dates = [pd.Timestamp(i).date() for i in daily.index]
        earlier = [c for d, c in zip(dates, daily["close"]) if d < day]
        prev = float(earlier[-1]) if earlier else None
    m = status(now)
    live = m["state"] == "open" and day == m["now"].date()
    price = float(bars["close"].iloc[-1])
    five = bars.resample("5min", label="left", closed="left").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
    return {"symbol": symbol, "session": "live" if live else "last", "date": day, "time": bars.index[-1].strftime("%H:%M"),
            "price": price, "open": float(bars["open"].iloc[0]), "high": float(bars["high"].max()), "low": float(bars["low"].min()),
            "volume": float(bars["volume"].sum()), "prev_close": prev, "change_pct": (price / prev - 1) * 100 if prev else None,
            "bars": five}


# ---------------------------------------------------------------- ETF value (NSE)
# NSE's ETF list gives each ETF's last price and its NAV (the value of what it holds, per unit, as of the last evening) and the index
# it tracks. A price well above the NAV means paying for more than you get, common in overseas ETFs when fund limits are reached.

_etf_rows: dict = {}


def _nse_etf_rows() -> list[dict]:
    import time as _t
    if _etf_rows.get("at", 0) < _t.time() - 3600:
        from stock_research import ipo
        d = ipo._get("/api/etf")
        _etf_rows.update(at=_t.time(), rows=d.get("data", d) if isinstance(d, dict) else d)
    return _etf_rows["rows"]


def etf_nav(symbol: str, rows_fn=None) -> dict | None:
    """{'price', 'nav', 'premium', 'underlying'} for an NSE ETF, or None when NSE does not list it or gives no NAV."""
    try:
        row = next((r for r in (rows_fn or _nse_etf_rows)() if r.get("symbol") == symbol.upper()), None)
        price, nav = float(str(row["ltP"]).replace(",", "")), float(str(row["nav"]).replace(",", ""))
    except Exception:
        return None
    return {"price": price, "nav": nav, "premium": price / nav - 1 if nav else None, "underlying": row.get("assets") or ""}
