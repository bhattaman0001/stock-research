"""The market side of the swing filters: Nifty's trend and India VIX (F1, F2), and each Nifty 500 industry's equal-weight line
for the sector filter (F3). Every value on day t uses closes up to t only."""

import numpy as np
import pandas as pd

VIX_MAX = 20.0
SECTOR_WINDOW = 60
MIN_PEERS = 3


def market_frame(nifty: pd.DataFrame, vix: pd.Series) -> pd.DataFrame:
    """Per Nifty day: mkt_trend (close above its 50- and 200-day averages) and vix_ok (India VIX below 20; unknown = False)."""
    c = nifty["close"]
    s50, s200 = c.rolling(50, min_periods=50).mean(), c.rolling(200, min_periods=200).mean()
    v = vix.reindex(c.index)
    return pd.DataFrame({"mkt_trend": (c > s50) & (c > s200), "vix_ok": (v < VIX_MAX).fillna(False) & v.notna()}, index=c.index)


def industry_lines(prices: dict, industry: dict) -> dict:
    """Industry -> DataFrame of each day's summed daily return of its members and how many had one, so any one member's
    own return can be taken out of its peers' average."""
    by = {}
    for sym, df in prices.items():
        ind = industry.get(sym)
        if ind and df is not None and len(df):
            by.setdefault(ind, []).append(df["close"].pct_change())
    out = {}
    for ind, rets in by.items():
        frame = pd.concat(rets, axis=1)
        out[ind] = pd.DataFrame({"sum": frame.sum(axis=1, min_count=1).fillna(0.0), "count": frame.notna().sum(axis=1)})
    return out


def sector_strength(symbol: str, industry: str, lines: dict, share: pd.DataFrame, nifty_close: pd.Series,
                    window: int = SECTOR_WINDOW) -> pd.Series:
    """On each of the share's days: did its industry peers (equal weight, the share itself left out, at least 3) rise more
    than Nifty over the last `window` days?"""
    idx = share.index
    line = lines.get(industry)
    if line is None:
        return pd.Series(False, index=idx)
    own = share["close"].pct_change().reindex(line.index)
    has_own = own.notna()
    peers_n = line["count"] - has_own.astype(int)
    peer_ret = (line["sum"] - own.fillna(0.0)) / peers_n.where(peers_n >= MIN_PEERS)
    peer_move = np.expm1(np.log1p(peer_ret).rolling(window, min_periods=window).sum())
    enough = (peers_n >= MIN_PEERS).astype(float).rolling(window, min_periods=window).min() == 1
    nifty_move = (nifty_close / nifty_close.shift(window) - 1).reindex(line.index)
    ok = (peer_move > nifty_move) & enough
    return ok.reindex(idx).fillna(False).astype(bool)
