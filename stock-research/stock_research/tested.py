"""Tested strategies: two published rule sets copied exactly, with no tuning, and tested once on our prices with Indian costs.

RSI(2) pullback (Connors & Alvarez, Short Term Trading Strategies That Work, 2008): buy at the close when the close is above its
200-day average and the 2-day RSI is below 5; sell at the first close above the 5-day average. No stop, no target.

Momentum (NSE Nifty200 Momentum 30 method; Jegadeesh & Titman 1993): the 30 Nifty 200 shares with the best 6- and 12-month
returns per unit of yearly volatility, rebalanced on the first trading day of June and December. Equal weight here (NSE uses
free-float weights). No stop, no target. Research only; never places orders.
"""

import numpy as np
import pandas as pd

from stock_research import paper, technicals

RSI2_ENTRY = 5
RSI2_SHARE = 0.10              # each trade: 10% of the account
RSI2_MIN_DAYS = 200


def rsi2(close: pd.Series) -> pd.Series:
    return technicals.rsi(close, 2)


def rsi2_signals(df: pd.DataFrame) -> pd.Series:
    """True on a day whose close is above its 200-day average with RSI(2) below 5."""
    c = df["close"]
    sma200 = c.rolling(RSI2_MIN_DAYS, min_periods=RSI2_MIN_DAYS).mean()
    return ((c > sma200) & (rsi2(c) < RSI2_ENTRY)).fillna(False).astype(bool)


def rsi2_trades(df: pd.DataFrame, capital: float = 100_000.0) -> list[dict]:
    """Every trade the rules made, one at a time: bought at the signal close, sold at the first later close above the 5-day
    average, slippage in both prices and delivery charges on 10% of `capital`. Rows in swing.stats's shape plus `worst` (the
    lowest close while held against the price paid). A trade still open when the data ends is left out."""
    c = df["close"].astype(float)
    above = (c > c.rolling(5, min_periods=5).mean()).to_numpy()
    days, closes = list(df.index), c.to_numpy()
    out, free_from = [], 0
    for i in np.flatnonzero(rsi2_signals(df).to_numpy()):
        if i < free_from:
            continue
        fill = closes[i] * (1 + paper.SLIPPAGE)
        qty = int(capital * RSI2_SHARE // fill)
        if qty <= 0:
            continue                                   # dearer than 10% of the account: no trade
        later = np.flatnonzero(above[i + 1:])
        if not len(later):
            break                                      # still open when the data ends
        k = i + 1 + int(later[0])
        exit_ = closes[k] * (1 - paper.SLIPPAGE)
        costs = technicals.charges_rupees(qty * fill, qty * exit_)
        out.append({"signal_date": days[i].date(), "entry_date": days[i].date(), "exit_date": days[k].date(), "entry": fill,
                    "exit": float(exit_), "days": int(k - i), "worst": float(closes[i:k + 1].min() / fill - 1),
                    "ret": float((exit_ - fill) / fill - costs / (qty * fill))})
        free_from = k + 1
    return out
