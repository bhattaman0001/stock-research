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
    out["vol_avg20"] = out["volume"].shift(1).rolling(20, min_periods=15).mean()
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
MIN_RR = 2.0                  # reward-to-risk below 2:1 is skipped (support and pivot plans)
HOLDS = (2, 10)
PLANS = {"support": "Support and resistance", "pivot": "Pivot points (R1)", "pivot_r2": "Pivot points (R2)"}
SPLIT_YEAR = 2022             # rules fixed on 2016-2022; 2023 onward is the check they never saw


def simulate(df: pd.DataFrame, signals: pd.Series, plan: str = "atr", hold: int | None = None, lv: pd.DataFrame | None = None) -> list[dict]:
    """The trades the signals would have made, one at a time per share: enter at the next day's open; leave at the first of
    the target, the stop or the close of the `hold`-th day. Plans: "atr" (Plan 7: +3/-2 ATR from the entry), "support" and
    "pivot" (levels from the signal day, see levels(); trades under MIN_RR reward-to-risk, or whose next open is already at or
    beyond a level, are skipped). Daily bars do not say which came first, so a day touching both counts as the stop; a day
    opening beyond a level leaves at that open. Returns after costs; a trade still open when the data ends is left out."""
    hold = hold or HOLD_DAYS
    o, h, lo, c, atr = (df[k].to_numpy() for k in ("open", "high", "low", "close", "atr"))
    if plan != "atr" and lv is None:
        lv = levels(df, plan)                          # pass lv to reuse it across many calls
    if plan == "atr":
        lv = None
    days = [d.date() for d in df.index]
    sig = signals.reindex(df.index, fill_value=False).to_numpy()
    out, free_from = [], 0
    for i in np.flatnonzero(sig):
        if i < free_from or i + 1 >= len(df) or not np.isfinite(atr[i]) or atr[i] <= 0:
            continue
        last = i + hold
        if last >= len(df):
            continue                                   # would still be open at the end of the data
        entry = o[i + 1]
        if lv is None:
            target, stop = entry + TARGET_ATR * atr[i], entry - STOP_ATR * atr[i]
        else:
            stop, target, rr = (float(lv[k].iat[i]) for k in ("stop", "target", "rr"))
            if not np.isfinite(rr) or rr < MIN_RR or not stop < entry < target:
                continue
        exit_, reason, k = None, None, None
        for k in range(i + 1, last + 1):
            if lo[k] <= stop:
                exit_, reason = min(o[k], stop), "stop"
                break
            if h[k] >= target:
                exit_, reason = max(o[k], target), "target"
                break
        if exit_ is None:
            exit_, reason, k = c[last], "time", last
        out.append({"signal_date": days[i], "entry_date": days[i + 1], "entry": float(entry), "exit_date": days[k], "exit": float(exit_),
                    "reason": reason, "days": int(k - i), "ret": float(exit_ / entry - 1 - COST)})
        free_from = k + 1
    return out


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


# ---------------------------------------------------------------- Plan 8: filters and trade plans

FILTERS = ("mkt_trend", "vix_ok", "sector_ok", "trend_ok", "volume_ok")
FILTER_NAMES = {"mkt_trend": "Nifty in an uptrend", "vix_ok": "India VIX below 20", "sector_ok": "Sector stronger than Nifty",
                "trend_ok": "Share above its 50- and 200-day averages", "volume_ok": "Volume and delivery above average",
                "results_ok": "No results in the next 2 days"}


def add_filters(ind: pd.DataFrame, market: pd.DataFrame, sector_ok: pd.Series) -> pd.DataFrame:
    """The share's frame with the five tested filters (F1-F5) and all_filters. Missing data is False, never True."""
    out = ind.copy()
    m = market.reindex(out.index)
    out["mkt_trend"] = m["mkt_trend"].fillna(False).astype(bool)
    out["vix_ok"] = m["vix_ok"].fillna(False).astype(bool)
    out["sector_ok"] = sector_ok.reindex(out.index).fillna(False).astype(bool)
    out["trend_ok"] = ((out["close"] > out["sma50"]) & (out["close"] > out["sma200"])).astype(bool)
    first = out["deliv_pct"].first_valid_index()
    before = pd.Series(out.index < first if first is not None else True, index=out.index)
    deliv_up = (out["deliv_pct"] > out["deliv_avg20"]) | before          # before this share's delivery data starts: volume alone
    out["volume_ok"] = ((out["volume"] > out["vol_avg20"]) & deliv_up).astype(bool)
    add_filters_all(out)
    return out


def add_filters_all(df: pd.DataFrame) -> pd.Series:
    """Sets and returns df['all_filters']: every tested filter true."""
    df["all_filters"] = df[list(FILTERS)].all(axis=1)
    return df["all_filters"]


def pivots(ind: pd.DataFrame) -> pd.DataFrame:
    """Classic floor pivots from each row's own high, low and close (the levels for the NEXT day)."""
    pp = (ind["high"] + ind["low"] + ind["close"]) / 3
    rng = ind["high"] - ind["low"]
    return pd.DataFrame({"pp": pp, "r1": 2 * pp - ind["low"], "s1": 2 * pp - ind["high"], "r2": pp + rng, "s2": pp - rng}, index=ind.index)


def levels(ind: pd.DataFrame, plan: str) -> pd.DataFrame:
    """Stop, target and reward-to-risk at each row's close. support: stop at the 20-day low, kept 1.5-3 ATR below the close;
    target the 60-day high, or close + 3 ATR when the close is at or above it. pivot: stop S1, target R1; pivot_r2: stop S1,
    target R2 (further away, so 2:1 is reachable)."""
    c = ind["close"]
    if plan in ("pivot", "pivot_r2"):
        p = pivots(ind)
        stop, target = p["s1"], p["r1"] if plan == "pivot" else p["r2"]
    else:
        dist = (c - ind["low"].rolling(20, min_periods=20).min()).clip(lower=1.5 * ind["atr"], upper=3 * ind["atr"])
        stop = c - dist
        high60 = ind["high"].rolling(60, min_periods=60).max()
        target = high60.where(high60 > c, c + 3 * ind["atr"])
    risk = (c - stop).where(c > stop)
    return pd.DataFrame({"stop": stop, "target": target, "rr": (target - c) / risk}, index=ind.index)
