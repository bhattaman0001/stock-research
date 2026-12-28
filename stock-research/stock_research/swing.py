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


# ---------------------------------------------------------------- trades and their record

TARGET_ATR, STOP_ATR, HOLD_DAYS = 3.0, 2.0, 10
COST = 0.0025                 # per round trip: STT, exchange and broker charges, stamp duty, GST (about 0.25%)
MIN_TRADES = 30
SPLIT_YEAR = 2022             # rules fixed on 2016-2022; 2023 onward is the check they never saw


def simulate(df: pd.DataFrame, signals: pd.Series) -> list[dict]:
    """The trades the signals would have made, one at a time per share: enter at the next day's open; leave at the first of
    the target (+3 ATR), the stop (-2 ATR) or the 10th day's close. Daily bars do not say which came first, so a day touching
    both counts as the stop; a day opening beyond a level leaves at that open. Returns after costs; a trade still open when
    the data ends is left out."""
    o, h, lo, c, atr = (df[k].to_numpy() for k in ("open", "high", "low", "close", "atr"))
    days = [d.date() for d in df.index]
    sig = signals.reindex(df.index, fill_value=False).to_numpy()
    out, free_from = [], 0
    for i in np.flatnonzero(sig):
        if i < free_from or i + 1 >= len(df) or not np.isfinite(atr[i]) or atr[i] <= 0:
            continue
        entry = o[i + 1]
        target, stop = entry + TARGET_ATR * atr[i], entry - STOP_ATR * atr[i]
        last = i + HOLD_DAYS
        if last >= len(df):
            continue                                   # would still be open at the end of the data
        exit_, reason, k = None, None, None
        for k in range(i + 1, last + 1):
            if lo[k] <= stop:
                exit_, reason = min(o[k], stop) if k > i + 1 else stop, "stop"
                break
            if h[k] >= target:
                exit_, reason = max(o[k], target) if k > i + 1 else target, "target"
                break
        if exit_ is None:
            exit_, reason, k = c[last], "time", last
        out.append({"signal_date": days[i], "entry_date": days[i + 1], "entry": float(entry), "exit_date": days[k], "exit": float(exit_),
                    "reason": reason, "days": k - i, "ret": float(exit_ / entry - 1 - COST)})
        free_from = k + 1
    return out


def _nifty_move(nifty: pd.Series, start: date, end: date) -> float | None:
    if nifty.empty:
        return None
    a, b = nifty.asof(pd.Timestamp(start)), nifty.asof(pd.Timestamp(end))
    return float(b / a - 1) if pd.notna(a) and pd.notna(b) and a else None


def stats(trades: list[dict], nifty: pd.Series) -> dict:
    """{'periods': {'2016–2022': {...}, '2023–today': {...}}, 'edge', 'shown'}. Each period: n, win (share of trades that made
    money after costs), median, p10, p90, days, and nifty_median (Nifty 50 over the same days). Shown only with MIN_TRADES in
    both periods; an edge only if the recent median beats Nifty's."""
    nifty = nifty.sort_index()
    periods = {}
    for name, keep in (("2016–2022", lambda t: t["entry_date"].year <= SPLIT_YEAR), ("2023–today", lambda t: t["entry_date"].year > SPLIT_YEAR)):
        ts = [t for t in trades if keep(t)]
        r = np.array([t["ret"] for t in ts])
        nm = [m for m in (_nifty_move(nifty, t["signal_date"], t["exit_date"]) for t in ts) if m is not None]
        periods[name] = {"n": len(ts), "win": float((r > 0).mean()) if len(r) else None,
                         "median": float(np.median(r)) if len(r) else None,
                         "p10": float(np.percentile(r, 10)) if len(r) else None, "p90": float(np.percentile(r, 90)) if len(r) else None,
                         "days": float(np.median([t["days"] for t in ts])) if ts else None,
                         "nifty_median": float(np.median(nm)) if nm else None}
    recent = periods["2023–today"]
    shown = all(p["n"] >= MIN_TRADES for p in periods.values())
    edge = shown and None not in (recent["median"], recent["nifty_median"]) and recent["median"] > recent["nifty_median"]
    return {"periods": periods, "edge": bool(edge), "shown": bool(shown)}
