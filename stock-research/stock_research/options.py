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
