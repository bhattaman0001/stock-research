"""Market mood: how calm or risky the Indian market is right now, and how fast to put a plan's equity money in because of it.

Three readings of the Nifty 50 and India VIX (the market's 'fear gauge': the swing options traders expect over the next month):
  - Trend: Nifty above its 50-day average and that above its 200-day average is an uptrend; both below is a downtrend.
  - Heavy selling: days in the last 25 sessions when Nifty fell 1% or more. (The usual test also needs higher volume, but Yahoo
    publishes no reliable volume for the index, so falls alone are counted.)
  - Fear: India VIX at 17 or more is nervous, 22 or more is fearful.
Points: downtrend 2 (mixed 1); 5+ heavy-selling days 2 (3-4: 1); VIX 22+ 2 (17+: 1). 0-1 calm, 2-3 nervous, 4+ fearful.

The mood changes how FAST the equity part goes in, not how much. Replayed on 2017-2026, the next 3 months were BEST after fearful
readings (Nifty higher 81% of the time, +7% on average) and weakest after calm ones (59%, +1%; the 2020 crash began from calm).
So the pace leans in when others are afraid: fearful 60% now and the rest over 3 months; nervous 40% now and the rest over 6 months;
calm 30% now and the rest over 6 months. A lump sum still beats spreading about two times in three (markets rise more often than
they fall): spreading limits the damage of a bad start. track_record() recomputes the replay every time, so the screen shows today's.
"""

import numpy as np
import pandas as pd

from stock_research import market_data

NIFTY, VIX = "^NSEI", "^INDIAVIX"
BIG_FALL, WINDOW = -0.01, 25
VIX_NERVOUS, VIX_FEAR = 17.0, 22.0
LEVELS = {0: "calm", 1: "nervous", 2: "fearful"}
PACE = {"calm": (0.3, 6), "nervous": (0.4, 6), "fearful": (0.6, 3)}       # share to put in now, months to spread the rest over
AHEAD = 63                                                                 # trading days in the 'next 3 months' check


def _load(symbol: str, prices_fn=None) -> pd.DataFrame:
    if prices_fn is None:
        try:
            market_data.update_prices(symbol)
        except Exception:
            pass
    return (prices_fn or market_data.load_prices)(symbol)


def readings(nifty: pd.Series, vix: pd.Series) -> pd.DataFrame:
    """Day by day: trend points, heavy-selling days, VIX, total points and mood level (0 calm, 1 cautious, 2 risky)."""
    sma50, sma200 = nifty.rolling(50).mean(), nifty.rolling(200).mean()
    trend = np.where((nifty > sma50) & (sma50 > sma200), 0, np.where((nifty < sma50) & (sma50 < sma200), 2, 1))
    falls = (nifty.pct_change() <= BIG_FALL).astype(int).rolling(WINDOW).sum()
    v = vix.reindex(nifty.index).ffill()
    df = pd.DataFrame({"close": nifty, "trend_pts": trend, "falls": falls, "vix": v}, index=nifty.index)
    df["fall_pts"] = np.where(df["falls"] >= 5, 2, np.where(df["falls"] >= 3, 1, 0))
    df["vix_pts"] = np.where(df["vix"] >= VIX_FEAR, 2, np.where(df["vix"] >= VIX_NERVOUS, 1, 0))
    df["points"] = df["trend_pts"] + df["fall_pts"] + df["vix_pts"]
    df["level"] = np.where(df["points"] >= 4, 2, np.where(df["points"] >= 2, 1, 0))
    return df.dropna(subset=["falls"]).iloc[199:]


def track_record(df: pd.DataFrame) -> dict:
    """For each mood, over the history given: how often Nifty was higher 3 months later, and its average 3-month return."""
    fwd = df["close"].shift(-AHEAD) / df["close"] - 1
    out = {}
    for lv, name in LEVELS.items():
        r = fwd[(df["level"] == lv) & fwd.notna()]
        out[name] = {"days": int(len(r)), "up_share": float((r > 0).mean()) if len(r) else None, "avg": float(r.mean()) if len(r) else None,
                     "worst": float(r.min()) if len(r) else None}
    return out


def mood(prices_fn=None) -> dict | None:
    """The market's mood today with its reasons, the pace to put equity money in, and the 10-year record of the same rule."""
    n, v = _load(NIFTY, prices_fn), _load(VIX, prices_fn)
    if len(n) < 260 or v.empty:
        return None
    df = readings(n["close"], v["close"])
    last = df.iloc[-1]
    name = LEVELS[int(last["level"])]
    now_share, months = PACE[name]
    high = n["close"].tail(252).max()
    trend = {0: "uptrend (above its 50- and 200-day averages)", 1: "mixed (between its 50- and 200-day averages)",
             2: "downtrend (below its 50- and 200-day averages)"}[int(last["trend_pts"])]
    return {"mood": name, "points": int(last["points"]), "as_of": str(df.index[-1].date()), "nifty": float(last["close"]),
            "trend": trend, "falls": int(last["falls"]), "vix": float(last["vix"]), "from_high": float(last["close"] / high - 1),
            "now_share": now_share, "months": months, "record": track_record(df.tail(252 * 10)),
            "since": str(df.tail(252 * 10).index[0].date())}


def mood_lines(m: dict | None) -> list[str]:
    """The mood as fact lines for the chat model."""
    if not m:
        return []
    r = m["record"]
    rec = "; ".join(f"after {k} readings Nifty was higher 3 months later {x['up_share']:.0%} of the time (average {x['avg']:+.1%}, worst {x['worst']:+.1%})"
                    for k, x in r.items() if x["days"] >= 20)
    return [f"Market mood on {m['as_of']} (Python, fixed rules): {m['mood']} ({m['points']} points). Nifty {m['nifty']:,.0f}, {m['from_high']:+.1%} from its "
            f"1-year high; trend: {m['trend']}; {m['falls']} days of 1%+ falls in the last 25 sessions; India VIX {m['vix']:.1f}.",
            f"Pace for the equity part because of the mood: put {m['now_share']:.0%} in now and the rest in equal monthly parts over {m['months']} months "
            "(fearful markets were followed by the best 3 months in the record below; a lump sum beats spreading about two times in three; "
            "spreading limits the damage of a bad start).",
            f"Record of this mood rule since {m['since']}: {rec}."]
