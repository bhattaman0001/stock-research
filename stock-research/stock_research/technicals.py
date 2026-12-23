"""Technicals: indicators, candlestick patterns, support/resistance zones, the per-stock snapshot, and Groww transaction costs."""

import numpy as np
import pandas as pd


# ====================================================================================================
# technicals
# Indicators, candlestick patterns, support/resistance zones and the per-stock technical snapshot.
#
# python -m stock_research.technicals RELIANCE
# ====================================================================================================

# ---------------------------------------------------------------- indicators

def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def macd(s: pd.Series, fast=12, slow=26, signal=9) -> pd.DataFrame:
    line = ema(s, fast) - ema(s, slow)
    sig = ema(line, signal)
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    """Wilder's RSI."""
    d = s.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    out = 100 - 100 / (1 + gain / loss.replace(0, np.nan))
    return out.mask((loss == 0) & (gain > 0), 100.0)    # no down-moves at all -> RSI is 100


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def bollinger(s: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid, sd = sma(s, n), s.rolling(n).std()
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd})


def obv(df: pd.DataFrame) -> pd.Series:
    direction = df["close"].diff().gt(0).astype(int) - df["close"].diff().lt(0).astype(int)
    return (direction * df["volume"]).cumsum()


def volume_spike(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """Today's volume / trailing n-day average volume (>2 = spike)."""
    return df["volume"] / df["volume"].rolling(n).mean().shift()


def add_all(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for n in (20, 50, 200):
        out[f"sma{n}"] = sma(out["close"], n)
    out["ema20"] = ema(out["close"], 20)
    out = out.join(macd(out["close"]))
    out["rsi14"] = rsi(out["close"])
    out["atr14"] = atr(out)
    out = out.join(bollinger(out["close"]).add_prefix("bb_"))
    out["obv"] = obv(out)
    out["vol_spike"] = volume_spike(out)
    return out


# ---------------------------------------------------------------- candlestick patterns

def _body(df): return (df["close"] - df["open"]).abs()
def _range(df): return (df["high"] - df["low"]).replace(0, float("nan"))
def _bull(df): return df["close"] > df["open"]
def _bear(df): return df["close"] < df["open"]


def doji(df: pd.DataFrame, ratio: float = 0.1) -> pd.Series:
    return _body(df) <= ratio * _range(df)


def hammer(df: pd.DataFrame) -> pd.Series:
    """Small body at top, long lower shadow (>=2x body), after a down-move."""
    lower = df[["open", "close"]].min(axis=1) - df["low"]
    upper = df["high"] - df[["open", "close"]].max(axis=1)
    return (lower >= 2 * _body(df)) & (upper <= _body(df)) & (df["close"].shift(3) > df["close"])


def bullish_engulfing(df: pd.DataFrame) -> pd.Series:
    return _bear(df.shift()) & _bull(df) & (df["open"] <= df["close"].shift()) & (df["close"] >= df["open"].shift())


def bearish_engulfing(df: pd.DataFrame) -> pd.Series:
    return _bull(df.shift()) & _bear(df) & (df["open"] >= df["close"].shift()) & (df["close"] <= df["open"].shift())


def morning_star(df: pd.DataFrame) -> pd.Series:
    big_bear = _bear(df.shift(2)) & (_body(df.shift(2)) > 0.6 * _range(df.shift(2)))
    small = _body(df.shift()) < 0.3 * _body(df.shift(2))
    mid = (df["open"].shift(2) + df["close"].shift(2)) / 2
    return big_bear & small & _bull(df) & (df["close"] > mid)


def evening_star(df: pd.DataFrame) -> pd.Series:
    big_bull = _bull(df.shift(2)) & (_body(df.shift(2)) > 0.6 * _range(df.shift(2)))
    small = _body(df.shift()) < 0.3 * _body(df.shift(2))
    mid = (df["open"].shift(2) + df["close"].shift(2)) / 2
    return big_bull & small & _bear(df) & (df["close"] < mid)


ALL = {"doji": doji, "hammer": hammer, "bullish_engulfing": bullish_engulfing,
       "bearish_engulfing": bearish_engulfing, "morning_star": morning_star, "evening_star": evening_star}


def detect_all(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({name: pd.Series(fn(df), index=df.index).fillna(False).astype(bool)
                         for name, fn in ALL.items()})


# ---------------------------------------------------------------- support and resistance

def swing_points(df: pd.DataFrame, window: int = 5) -> tuple[pd.Series, pd.Series]:
    """A swing high = highest high within +/-window bars (same for lows). Needs `window` bars after
    it to confirm, so the latest `window` bars never produce swings (no look-ahead)."""
    span = 2 * window + 1
    hi = df["high"].where(df["high"] == df["high"].rolling(span, center=True).max()).dropna()
    lo = df["low"].where(df["low"] == df["low"].rolling(span, center=True).min()).dropna()
    return hi, lo


def cluster(levels: pd.Series, tol: float = 0.015) -> list[dict]:
    """Group levels into zones. A zone is anchored at its FIRST (lowest) level and only accepts
    levels within tol (1.5%) of that anchor, so a continuous run of swings cannot chain into
    one giant zone. strength = number of touches."""
    zones: list[list[float]] = []
    for v in sorted(levels.values):
        if zones and v <= zones[-1][0] * (1 + tol):
            zones[-1].append(v)
        else:
            zones.append([v])
    return [{"level": round(sum(z) / len(z), 2), "touches": len(z)} for z in zones]


def support_resistance(df: pd.DataFrame, window: int = 5, lookback: int = 500) -> dict:
    d = df.tail(lookback)
    hi, lo = swing_points(d, window)
    zones = cluster(pd.concat([hi, lo]))
    price = float(df["close"].iloc[-1])
    below = [z for z in zones if z["level"] < price]
    above = [z for z in zones if z["level"] >= price]
    return {"support": below[-3:], "resistance": above[:3]}   # nearest three each side


# ---------------------------------------------------------------- per-stock snapshot

RECENT_BARS = 5


def _f(x, nd=2):
    return None if pd.isna(x) else round(float(x), nd)


def snapshot(df: pd.DataFrame) -> dict:
    d = add_all(df)
    last = d.iloc[-1]
    close = last["close"]

    if close > last["sma50"] > last["sma200"]:
        trend = "uptrend"
    elif close < last["sma50"] < last["sma200"]:
        trend = "downtrend"
    else:
        trend = "sideways/mixed"

    pts = 0     # strength: +1 per bullish vote, -1 per bearish (transparent, no magic)
    pts += 1 if last["macd"] > last["signal"] else -1
    pts += 1 if last["rsi14"] > 50 else -1
    pts += 1 if close > last["sma20"] else -1
    strength = "strong" if abs(pts) == 3 else "moderate" if abs(pts) == 1 else "weak"

    recent = detect_all(df).tail(RECENT_BARS)
    days = pd.DatetimeIndex(recent.index).strftime("%Y-%m-%d")
    return {
        "as_of": str(pd.Timestamp(d.index[-1]).date()),
        "close": _f(close),
        "trend": trend,
        "momentum_bias": "bullish" if pts > 0 else "bearish",
        "strength": strength,
        "rsi14": _f(last["rsi14"]),
        "macd_hist": _f(last["hist"], 3),
        "sma": {n: _f(last[f"sma{n}"]) for n in (20, 50, 200)},
        "atr14": _f(last["atr14"]),
        "volatility_pct": _f(last["atr14"] / close * 100),
        "bollinger_pctB": _f((close - last["bb_lower"]) / (last["bb_upper"] - last["bb_lower"]), 2),
        "volume_spike": _f(last["vol_spike"]),
        "recent_patterns": [f"{c} ({days[k]})" for k in range(len(recent)) for c in recent.columns if recent.iloc[k][c]],
        "levels": support_resistance(df),
    }


# ====================================================================================================
# costs
# Groww delivery charges per order side, used for the worst-case loss of a position and the cost of selling.
# ====================================================================================================

# ---------------------------------------------------------------- transaction costs

ORDER_VALUE = 50_000.0          # ASSUMED: rupees per order
SLIPPAGE = 0.0005               # ASSUMED: 0.05% per side, large-cap NSE stocks. Use more for thin ones (e.g. NXST).

# Groww equity brokerage: "Rs 20 / 0.1% per executed order, whichever is lower, minimum Rs 5"
BROKERAGE_PCT, BROKERAGE_MAX, BROKERAGE_MIN = 0.001, 20.0, 5.0
STT = 0.001                     # 0.1% on BOTH buy and sell for delivery
STAMP_DUTY_BUY = 0.00015        # 0.015%, buy side only
EXCHANGE_TXN = 0.0000307        # NSE: 0.00307%
SEBI_FEE = 0.000001             # 0.0001%
IPFT = 0.000001                 # NSE investor protection fund: 0.0001%
GST = 0.18                      # on brokerage, DP, exchange, SEBI and IPFT charges (not STT or stamp duty)
STT_INTRADAY_SELL = 0.00025     # intraday: 0.025%, sell side only
STAMP_DUTY_INTRADAY = 0.00003   # intraday: 0.003%, buy side only
DP_SELL = 20.0                  # delivery sell: depository Rs 3.5 + Groww Rs 16.5, before GST


def side_costs(side: str, order_value: float = ORDER_VALUE, intraday: bool = False) -> float:
    """Fraction of trade value lost on one 'buy' or 'sell' (0.001 = 0.1%). Intraday: lower STT and stamp duty, no DP charge."""
    if side not in ("buy", "sell"):
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    brokerage = min(max(order_value * BROKERAGE_PCT, BROKERAGE_MIN), BROKERAGE_MAX)
    exchange_fees = order_value * (EXCHANGE_TXN + SEBI_FEE + IPFT)
    dp = DP_SELL if side == "sell" and not intraday else 0.0
    gst = GST * (brokerage + exchange_fees + dp)
    if intraday:
        taxes = order_value * (STT_INTRADAY_SELL if side == "sell" else STAMP_DUTY_INTRADAY)
    else:
        taxes = order_value * STT + (order_value * STAMP_DUTY_BUY if side == "buy" else 0.0)
    return (brokerage + exchange_fees + dp + gst + taxes) / order_value + SLIPPAGE
