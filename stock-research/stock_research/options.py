"""Buying Nifty options, paper only: an up signal buys the at-the-money call, a down signal the put, one lot, sold the same
day. First an estimated test (Black-Scholes with India VIX), then live paper trading with NSE's real option prices. Never
sells (writes) options; never places orders. Not advice."""

import math
from datetime import date, timedelta

SETTINGS = {
    "LOT": 65,                  # NSE circular FAOP70616 (3 Oct 2025): Nifty lot 75 -> 65 from 30 Dec 2025
    "EXPIRY_WEEKDAY": 1,        # Tuesday (NSE weekly Nifty expiry since Sep 2025)
    "STRIKE_STEP": 50,
    "MIN_DAYS_LEFT": 2,         # trading days after today up to expiry: last-days options decay too fast
    "RATE": 0.065,
    "BID_ASK": 0.01,            # estimated test: 1% of the premium lost on each side
    "ACCOUNT": 100_000.0,
    "MAX_PREMIUM": 15_000.0,    # per lot: the most one trade can lose
    "MAX_TRADES": 2,            # per day
    "BROKERAGE": 20.0,          # per order
    "STT_SELL": 0.001,          # 0.1% of the premium, on the sale (from 1 Oct 2024)
    "EXCHANGE": 0.0003503,      # NSE option transaction charge on premium (from 1 Oct 2024)
    "SEBI": 0.000001,
    "STAMP_BUY": 0.00003,       # 0.003% on the buy
    "GST": 0.18,                # on brokerage, exchange and SEBI charges
}


def atm_strike(level: float) -> int:
    step = SETTINGS["STRIKE_STEP"]
    return int(round(level / step) * step)


def _trading_days_after(d: date, until: date) -> int:
    n, x = 0, d
    while x < until:
        x += timedelta(days=1)
        n += x.weekday() < 5
    return n


def expiry_for(day: date) -> date:
    """The nearest weekly expiry with at least MIN_DAYS_LEFT trading days after `day` (holidays are not known here)."""
    e = day + timedelta(days=(SETTINGS["EXPIRY_WEEKDAY"] - day.weekday()) % 7)
    while _trading_days_after(day, e) < SETTINGS["MIN_DAYS_LEFT"]:
        e += timedelta(days=7)
    return e


def _cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_price(spot: float, strike: float, years: float, vol: float, kind: str, rate: float | None = None) -> float:
    """Black-Scholes price of a European call or put (Nifty options are European)."""
    rate = SETTINGS["RATE"] if rate is None else rate
    if years <= 0 or vol <= 0:
        return max(0.0, spot - strike) if kind == "call" else max(0.0, strike - spot)
    d1 = (math.log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * math.sqrt(years))
    d2 = d1 - vol * math.sqrt(years)
    if kind == "call":
        return spot * _cdf(d1) - strike * math.exp(-rate * years) * _cdf(d2)
    return strike * math.exp(-rate * years) * _cdf(-d2) - spot * _cdf(-d1)


def charges(buy_value: float, sell_value: float) -> float:
    """Rupees of charges on buying and selling an option (premium values); 0 for a side not traded."""
    out = 0.0
    for v, sell in ((buy_value, False), (sell_value, True)):
        if v <= 0:
            continue
        fees = SETTINGS["BROKERAGE"] + v * (SETTINGS["EXCHANGE"] + SETTINGS["SEBI"])
        out += fees * (1 + SETTINGS["GST"]) + (v * SETTINGS["STT_SELL"] if sell else v * SETTINGS["STAMP_BUY"])
    return out


# ---------------------------------------------------------------- the estimated test (not real option prices)

import json
from contextlib import closing

import pandas as pd

_MIN_DAY = 375                                # trading minutes in a session (9:15-15:30)
_SCHEMA = "CREATE TABLE IF NOT EXISTS options_stats (key TEXT PRIMARY KEY, at TEXT, stats TEXT)"
SKIP_PLANS = {"vwap", "vwap_s"}               # the index has no traded volume to build VWAP from


def _years(day: date, hhmm: str, expiry: date) -> float:
    h, m = map(int, hhmm.split(":"))
    left_today = max(0, (15 * 60 + 30) - (h * 60 + m))
    return (left_today + _trading_days_after(day, expiry) * _MIN_DAY) / (252 * _MIN_DAY)


def estimate_trade(kind: str, day: date, vix: float, spot_in: float, spot_out: float, t_in: str, t_out: str) -> dict:
    """One lot bought at the at-the-money strike at t_in and sold at t_out, priced with Black-Scholes at India VIX, 1% of the
    premium lost to the bid-ask spread on each side, option charges. {'skipped': why} if the lot costs over MAX_PREMIUM."""
    lot, k, exp, vol = SETTINGS["LOT"], atm_strike(spot_in), expiry_for(day), vix / 100
    p_in = bs_price(spot_in, k, _years(day, t_in, exp), vol, kind) * (1 + SETTINGS["BID_ASK"])
    if p_in * lot > SETTINGS["MAX_PREMIUM"]:
        return {"skipped": f"one lot costs ₹{p_in * lot:,.0f}, over ₹{SETTINGS['MAX_PREMIUM']:,.0f}"}
    p_out = bs_price(spot_out, k, _years(day, t_out, exp), vol, kind) * (1 - SETTINGS["BID_ASK"])
    cost = charges(p_in * lot, p_out * lot)
    pnl = (p_out - p_in) * lot - cost
    return {"kind": kind, "strike": k, "expiry": exp.isoformat(), "premium_in": p_in, "premium_out": p_out, "lots": 1,
            "cost": cost, "pnl": pnl, "r": pnl / (p_in * lot)}


def _signals(day: date, bars: pd.DataFrame, prior: pd.DataFrame) -> list[dict]:
    """The day's index trades in time order (calls on up signals in an uptrend, puts on down signals in a downtrend)."""
    from stock_research import intraday
    tr = intraday.trend(prior, prior["close"])
    if tr == "mixed":
        return []
    out = []
    for p in intraday.plans("^NSEI", prior, SETTINGS["ACCOUNT"], shorts=True):
        if p["strategy"] in SKIP_PLANS or p.get("no_setup") or (p["side"] == "long") != (tr == "up"):
            continue
        res = intraday.replay(p, bars, p["prev_close"])
        if res["status"] in ("target", "stop", "time") and res.get("entry_time"):
            out.append({"strategy": p["strategy"], "kind": "call" if p["side"] == "long" else "put", "t_in": res["entry_time"],
                        "t_out": res["exit_time"], "spot_in": res["entry"], "spot_out": res["exit"]})
    return sorted(out, key=lambda s: s["t_in"])[:SETTINGS["MAX_TRADES"]]


def estimated_test(bars: pd.DataFrame | None = None, daily: pd.DataFrame | None = None, vix: pd.Series | None = None) -> dict:
    """Every saved 5-minute Nifty day: the signals' option trades with estimated prices, judged in two halves (at least 30
    trades, average R above zero in both). Saved; read back with estimated_record()."""
    from datetime import datetime
    from stock_research import intraday, market_data, practice, storage
    if bars is None:
        bars = intraday.history_5m("^NSEI")
    if daily is None:
        d = market_data.load_prices("^NSEI")
        daily = d.set_axis(pd.to_datetime(d.index))
    if vix is None:
        v = market_data.load_prices("^INDIAVIX")
        vix = v.set_axis(pd.to_datetime(v.index))["close"]
    rows, skipped, per_day, sample, days = [], [], {}, [], []
    for day, b in bars.groupby(bars.index.date):
        prior = daily[daily.index.date < day]
        v = vix[vix.index.date < day]
        if len(prior) < 60 or v.empty:
            continue
        days.append(day)
        for s in _signals(day, b, prior):
            t = estimate_trade(s["kind"], day, float(v.iat[-1]), s["spot_in"], s["spot_out"], s["t_in"], s["t_out"])
            if "skipped" in t:
                skipped.append({"day": day.isoformat(), **t})
                continue
            rows.append((day, t["r"]))
            per_day[day.isoformat()] = per_day.get(day.isoformat(), 0) + 1
            if len(sample) < 20:
                sample.append({"day": day.isoformat(), **s, **t})
    split = days[len(days) // 2] if days else None
    st = practice._stats(rows, split)
    out = st | {"verdict": practice._judge(st, None), "days": len(days), "split_day": split.isoformat() if split else None,
                "skipped": len(skipped), "per_day": per_day, "sample": sample}
    with closing(storage.connect(_SCHEMA)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO options_stats VALUES ('estimated', ?, ?)",
                     (datetime.now().isoformat(timespec="seconds"), json.dumps(out, default=str)))
    return out


def estimated_record() -> dict:
    from stock_research import storage
    with closing(storage.connect(_SCHEMA)) as conn:
        row = conn.execute("SELECT at, stats FROM options_stats WHERE key = 'estimated'").fetchone()
    return json.loads(row[1]) | {"at": row[0]} if row else {}


# ---------------------------------------------------------------- live prices from NSE's public option chain (saved)

_PRICES = "CREATE TABLE IF NOT EXISTS option_prices (time TEXT, expiry TEXT, strike INTEGER, kind TEXT, price REAL)"
_NSE = "https://www.nseindia.com"


def fetch_chain(expiry: date) -> dict:
    """NSE's option chain for NIFTY, read the way a browser does (the home page first, for its cookies). The newer address takes
    the expiry; the older one returns every expiry. Raises on failure."""
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Referer": f"{_NSE}/option-chain"})
    s.get(_NSE, timeout=10)
    for url in (f"{_NSE}/api/option-chain-v3?type=Indices&symbol=NIFTY&expiry={expiry.strftime('%d-%b-%Y')}",
                f"{_NSE}/api/option-chain-indices?symbol=NIFTY"):
        r = s.get(url, timeout=10)
        if r.ok and r.headers.get("content-type", "").startswith("application/json"):
            data = r.json()
            if (data.get("records") or {}).get("data"):
                return data
    raise ConnectionError("NSE option chain unavailable")


def live_price(expiry: date, strike: int, kind: str, get=None) -> float | None:
    """The option's last traded price now, saved; None on any failure or missing strike, never an estimate."""
    from datetime import datetime
    from stock_research import storage
    try:
        data = (get or fetch_chain)(expiry)
    except Exception:
        return None
    want = expiry.strftime("%d-%b-%Y")
    for row in (data.get("records") or {}).get("data") or []:
        if int(row.get("strikePrice", -1)) == strike and row.get("expiryDate") == want:
            leg = row.get("CE" if kind == "call" else "PE") or {}
            price = leg.get("lastPrice")
            if price:
                with closing(storage.connect(_PRICES)) as conn, conn:
                    conn.execute("INSERT INTO option_prices VALUES (?, ?, ?, ?, ?)",
                                 (datetime.now().isoformat(timespec="seconds"), expiry.isoformat(), strike, kind, float(price)))
                return float(price)
    return None


def saved_prices() -> list[tuple]:
    from stock_research import storage
    with closing(storage.connect(_PRICES)) as conn:
        return conn.execute("SELECT * FROM option_prices ORDER BY time").fetchall()
