"""Swing Setups: leaders first, then famous swing setups, then a trade plan with quantity. Fixed rules on daily prices.

Ideas from open-source Indian screeners (no code copied): Screeni-py (MIT, pranjal-joshi) for leaders before setups and
quantity from risk per trade; india-swing-trader (MIT, niftytrader36) for testing each rule after costs.

  leaders  : Minervini's trend template (close > 50-day > 150-day > 200-day average, the 200-day rising for a month, within 25%
             of the 52-week high, at least 30% above the 52-week low) and relative strength (12-month return) in the top 30%.
  plan     : entry = next open (shown as the last close); stop = the setup's low, kept between 1 and 1.5 ATR below the entry;
             target = 2 x risk; quantity = 1% of capital / risk, at most the whole account in one trade.
"""

import math

import numpy as np
import pandas as pd

from stock_research import swing

RS_TOP, RISK, MAX_SHARE, RR, HOLD = 0.70, 0.01, 1.0, 2.0, 10      # paper money: a trade may use the whole account, not more
HOLDS = (10, 2)


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """swing.indicators plus what the setups need; every value on a day uses that day's close and earlier only."""
    out = swing.indicators(df)
    for n in (10, 150):
        out[f"sma{n}"] = out["close"].rolling(n, min_periods=n).mean()
    out["low252"] = out["close"].rolling(swing.YEAR, min_periods=swing.YEAR).min()
    out["ret252"] = out["close"] / out["close"].shift(swing.YEAR) - 1
    out["vol_avg50"] = out["volume"].shift(1).rolling(50, min_periods=40).mean()
    out["range"] = out["high"] - out["low"]
    out["low10"] = out["low"].rolling(10, min_periods=10).min()
    return out


def rs_ranks(prepared: dict[str, pd.DataFrame]) -> dict[str, pd.Series]:
    """Each share's 12-month return as a percentile among all shares that day (1.0 = strongest)."""
    rets = pd.DataFrame({s: d["ret252"] for s, d in prepared.items()})
    count = rets.notna().sum(axis=1)
    ranks = rets.rank(axis=1, pct=True).where(count >= count.max() / 2)   # a day only a few shares have is not ranked
    return {s: ranks[s].reindex(d.index) for s, d in prepared.items()}


def leaders(ind: pd.DataFrame, rs_rank: pd.Series) -> pd.Series:
    c = ind["close"]
    template = ((c > ind["sma50"]) & (ind["sma50"] > ind["sma150"]) & (ind["sma150"] > ind["sma200"])
                & (ind["sma200"] > ind["sma200"].shift(21)) & (c >= 0.75 * ind["high252"]) & (c >= 1.30 * ind["low252"]))
    return (template & (rs_rank >= RS_TOP)).fillna(False).astype(bool)


def _high52(d):
    return (d["close"] >= d["high252"]) & (d["volume"] >= 1.5 * d["vol_avg50"])


def _vcp(d):
    box = lambda end: d["high"].shift(end).rolling(10).max() - d["low"].shift(end).rolling(10).min()
    oldest, middle, latest = box(21), box(11), box(1)                  # the 30 days before today, as three 10-day blocks
    base_high = d["high"].shift(1).rolling(30).max()
    return (latest < middle) & (middle < oldest) & (d["close"] > base_high)


def _pocket_pivot(d):
    down_vol = d["volume"].where(d["close"] < d["close"].shift(1))
    biggest = down_vol.shift(1).rolling(10, min_periods=1).max()
    return (d["volume"] > biggest) & (d["close"] > d["sma10"]) & (d["close"] > d["close"].shift(1))


def _pullback20(d):
    return (d["low"] <= d["sma20"]) & (d["close"] > d["sma20"])


def _nr7(d):
    narrowest = d["range"] <= d["range"].rolling(7).min()
    inside = (d["high"] < d["high"].shift(1)) & (d["low"] > d["low"].shift(1))
    return narrowest | inside


def _delivery_surge(d):
    return (d["deliv_pct"] > 1.5 * d["deliv_avg20"]) & (d["close"] > d["close"].shift(1))


STRATEGIES = {"high52": _high52, "vcp": _vcp, "pocket_pivot": _pocket_pivot, "pullback20": _pullback20, "nr7": _nr7,
              "delivery_surge": _delivery_surge}
NAMES = {"high52": "52-week-high breakout", "vcp": "VCP / tight base", "pocket_pivot": "Pocket pivot",
         "pullback20": "Pullback to 20-day average", "nr7": "NR7 / inside day", "delivery_surge": "Delivery surge"}
RULES = {"high52": "Close at a new 52-week high on volume at least 1.5x its 50-day average.",
         "vcp": "Three 10-day ranges, each narrower than the one before, then a close above the 30-day base high.",
         "pocket_pivot": "An up day on volume above the biggest down-day volume of the last 10 days, closing above the 10-day average.",
         "pullback20": "The day's low touches the 20-day average and the close is back above it.",
         "nr7": "The narrowest day of the last 7, or a day inside the one before: a quiet day before a move.",
         "delivery_surge": "Delivery % at least 1.5x its 20-day average on an up day."}
SETUP_LOW = {"vcp": "low10"}                    # the base's low; other setups use the day's low


def plan(row: pd.Series, strategy: str, capital: float, hold: int = HOLD) -> dict:
    """Entry (the last close: the order fills at the next open), stop, target, reward-to-risk, quantity and money at risk."""
    e, atr = float(row["close"]), float(row["atr"])
    setup_low = float(row[SETUP_LOW.get(strategy, "low")])
    stop = round(min(max(setup_low, e - 1.5 * atr), e - atr), 2)
    risk = e - stop
    target = round(e + RR * risk, 2)
    qty = math.floor(RISK * capital / risk) if risk > 0 else 0
    qty = min(qty, math.floor(MAX_SHARE * capital / e))
    return {"entry_ref": e, "stop": stop, "target": target, "rr": round((target - e) / risk, 2) if risk > 0 else None,
            "quantity": qty, "at_risk": round(qty * risk, 2), "hold": hold}


def finished(frames: dict[str, pd.DataFrame], now=None) -> dict[str, pd.DataFrame]:
    """Only finished days (today's bar only after 3:30 pm) and only shares whose last finished day is the latest one: a share
    whose prices stopped, or a half-finished day, never becomes today's pick."""
    from datetime import datetime
    from stock_research import paper
    now = now or datetime.now()
    keep = {}
    for s, df in frames.items():
        d = df.index.date
        keep[s] = df[(d < now.date()) | ((d == now.date()) & (now.time() >= paper.CLOSE))]
    latest = max((df.index[-1] for df in keep.values() if len(df)), default=None)
    return {s: df for s, df in keep.items() if len(df) and df.index[-1] == latest}


def today(frames: dict[str, pd.DataFrame], capital: float, hold: int = HOLD, now=None) -> list[dict]:
    """One row per leader and setup matching on the latest finished day: symbol, day, strategy and the trade plan."""
    prepared = {s: prepare(df) for s, df in finished(frames, now).items() if len(df) > swing.YEAR}
    ranks = rs_ranks(prepared)
    out = []
    for sym, ind in prepared.items():
        last = ind.iloc[-1]
        if not leaders(ind, ranks[sym]).iloc[-1] or pd.isna(last["atr"]):
            continue
        if last["atr"] <= 0:
            continue
        for key, rule in STRATEGIES.items():
            if bool(rule(ind).fillna(False).iloc[-1]):
                p = plan(last, key, capital, hold)
                if p["quantity"] > 0:                   # the whole account cannot buy one share: no trade to show
                    out.append({"symbol": sym, "day": ind.index[-1].date().isoformat(), "strategy": key,
                                "rs": float(ranks[sym].iloc[-1]), **p})
    return out


def trades(ind: pd.DataFrame, signals: pd.Series, strategy: str, hold: int = HOLD, capital: float = 1_000_000.0) -> list[dict]:
    """The trades the signals would have made, one at a time, with exactly the paper-trading rules (paper._walk): the plan from
    the signal day, fill at the next open plus slippage, GAP_SKIP when the open is already past a level, stop first on a day
    touching both, and the app's delivery charges on the planned quantity (₹10 lakh of capital by default, so a share costing
    over ₹20,000 still counts). Rows in swing.stats's shape; a trade still open
    when the data ends is left out."""
    from stock_research import paper, technicals
    out, free_from = [], 0
    days = list(ind.index)
    for i in np.flatnonzero(signals.reindex(ind.index, fill_value=False).to_numpy()):
        if i < free_from or i + 1 >= len(ind) or pd.isna(ind["atr"].iat[i]):
            continue
        p = plan(ind.iloc[i], strategy, capital, hold)
        first = ind.iloc[i + 1]
        if p["quantity"] <= 0 or first["open"] <= p["stop"] or first["open"] >= p["target"]:
            continue                                   # GAP_SKIP: no trade, no cost
        fill = float(first["open"]) * (1 + paper.SLIPPAGE)
        ex = paper._walk(p, ind.iloc[i + 1:])
        if not ex:
            continue                                   # still open when the data ends
        k = days.index(pd.Timestamp(ex["exit_day"]))
        q = p["quantity"]
        costs = technicals.charges_rupees(q * fill, q * ex["exit_price"])
        out.append({"signal_date": days[i].date(), "entry_date": days[i + 1].date(), "entry": fill, "exit_date": days[k].date(),
                    "stop": p["stop"], "target": p["target"],
                    "exit": float(ex["exit_price"]), "reason": ex["reason"].lower(), "days": int(k - i),
                    "ret": float((ex["exit_price"] - fill) / fill - costs / (q * fill))})
        free_from = k + 1
    return out
