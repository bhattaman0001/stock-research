"""Swing setups (holding days to a few weeks): exact rules on daily prices and NSE delivery %, each tested on the past before
it is shown. Pure functions on a DataFrame indexed by trading day with open, high, low, close, volume and (optionally)
deliv_pct. A rule on day t uses only rows up to t; a trade enters at t+1's open. Research only; never places orders.
"""

from datetime import date, time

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
    out["vol_avg20"] = out["volume"].shift(1).rolling(20, min_periods=15).mean()
    out["deliv_avg20"] = out["deliv_pct"].shift(1).rolling(20, min_periods=15).mean() if "deliv_pct" in out else np.nan
    if "deliv_pct" not in out:
        out["deliv_pct"] = np.nan
    return out


# ---------------------------------------------------------------- trades and their record

MIN_TRADES = 30
SPLIT_YEAR = 2022             # rules fixed on 2016-2022; 2023 onward is the check they never saw


def _nifty_move(nifty: pd.Series, start: date, end: date) -> float | None:
    if nifty.empty:
        return None
    a, b = nifty.asof(pd.Timestamp(start)), nifty.asof(pd.Timestamp(end))
    return float(b / a - 1) if pd.notna(a) and pd.notna(b) and a else None


def stats(trades: list[dict], nifty: pd.Series) -> dict:
    """{'periods': {'2016–2022': {...}, '2023–today': {...}}, 'edge', 'shown'}. Each period: n, win (share of trades that made
    money after costs), median, mean, p10, p90, days, and nifty_median / nifty_mean (Nifty 50 over the same days). Shown only with
    MIN_TRADES in both periods; an edge only if the recent average trade beats Nifty's average over the same days."""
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
                         "nifty_median": float(np.median(nm)) if nm else None,
                         "mean": float(r.mean()) if len(r) else None, "nifty_mean": float(np.mean(nm)) if nm else None}
    recent = periods["2023–today"]
    shown = all(p["n"] >= MIN_TRADES for p in periods.values())
    # the average trade, not the median: a fixed 2:1 target can win under half the time and still make money
    edge = shown and None not in (recent["mean"], recent["nifty_mean"]) and recent["mean"] > recent["nifty_mean"]
    return {"periods": periods, "edge": bool(edge), "shown": bool(shown)}
