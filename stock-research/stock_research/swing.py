"""Swing setups (holding days to a few weeks): exact rules on daily prices and NSE delivery %, each tested on the past before
it is shown. Pure functions on a DataFrame indexed by trading day with open, high, low, close, volume and (optionally)
deliv_pct. A rule on day t uses only rows up to t; a trade enters at t+1's open. Research only; never places orders.
"""

from datetime import date, datetime, time

import numpy as np
import pandas as pd

ATR_N = RSI_N = 14
YEAR = 252                     # trading days in 52 weeks
MARKET_CLOSE = time(15, 30)


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    """The price frame with atr, rsi, sma20/50/200, high252 (highest close of the last year, today included) and deliv_avg20
    (the average delivery % of the 20 days BEFORE today, so today's surge is compared with what came before)."""
    out = df.copy()
    prev = out["close"].shift(1)
    tr = pd.concat([out["high"] - out["low"], (out["high"] - prev).abs(), (out["low"] - prev).abs()], axis=1).max(axis=1)
    out["atr"] = _wilder(tr, ATR_N)
    change = out["close"].diff()
    gain, loss = _wilder(change.clip(lower=0), RSI_N), _wilder(-change.clip(upper=0), RSI_N)
    out["rsi"] = np.where(loss == 0, np.where(gain > 0, 100.0, 50.0), 100 - 100 / (1 + gain / loss.replace(0, np.nan)))
    out.loc[gain.isna(), "rsi"] = np.nan
    for n in (20, 50, 200):
        out[f"sma{n}"] = out["close"].rolling(n, min_periods=n).mean()
    out["high252"] = out["close"].rolling(YEAR, min_periods=YEAR).max()
    out["deliv_avg20"] = out["deliv_pct"].shift(1).rolling(20, min_periods=15).mean() if "deliv_pct" in out else np.nan
    if "deliv_pct" not in out:
        out["deliv_pct"] = np.nan
    return out


def _breakout(df, results_days=frozenset()):
    return (df["close"] >= df["high252"]) & (df["deliv_pct"] > df["deliv_avg20"])


def _pullback(df, results_days=frozenset()):
    return (df["close"] > df["sma200"]) & ((df["low"] <= df["sma20"]) | (df["low"] <= df["sma50"])) & (df["rsi"] < 40)


def _delivery_surge(df, results_days=frozenset()):
    return (df["deliv_pct"] > 1.5 * df["deliv_avg20"]) & (df["close"] > df["close"].shift(1))


def _results_drift(df, results_days=frozenset()):
    on = pd.Series([d.date() in results_days for d in df.index], index=df.index)
    rng = (df["high"] - df["low"]).replace(0, np.nan)
    return on & (df["close"] >= 1.03 * df["close"].shift(1)) & ((df["close"] - df["low"]) / rng >= 2 / 3)


# name -> rule(df with indicators, results_days) -> bool Series; NaN comparisons are False, so missing data never signals
SETUPS = {"breakout": _breakout, "pullback": _pullback, "delivery_surge": _delivery_surge, "results_drift": _results_drift}
NAMES = {"breakout": "Breakout", "pullback": "Pullback in an uptrend", "delivery_surge": "Delivery surge", "results_drift": "Results drift"}
RULES = {"breakout": "Close at a 52-week high, with delivery % above its 20-day average.",
         "pullback": "Above the 200-day average, dipped to the 20- or 50-day average, RSI(14) below 40.",
         "delivery_surge": "Delivery % above 1.5 times its 20-day average on an up day.",
         "results_drift": "Results day close 3% or more up, in the top third of the day's range."}


def public_days(filed: list[datetime], trading_days) -> set[date]:
    """The trading days on which each results filing was first public to trade on: filed during market hours -> that day; after
    the close (or on a holiday) -> the next trading day. A filing after the last day given is left out."""
    days = sorted(pd.Timestamp(d).date() for d in trading_days)
    out = set()
    for f in filed:
        day = f.date()
        if f.time() >= MARKET_CLOSE or day not in days:
            day = next((d for d in days if d > f.date()), None)
        if day:
            out.add(day)
    return out
