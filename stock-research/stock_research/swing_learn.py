"""Strategy explanations for the Swing page: what each setup means in plain words, why traders use it, when it goes wrong, and a
real chart example (candles, the 20- and 50-day averages, the setup day, entry, stop, target and the outcome). The text is
written once, here, so it is the same every time; the chart and numbers come from the saved data."""

import json
from contextlib import closing

import pandas as pd

EXPLAIN = {
    "high52": {
        "what": "The share closes higher than on any day in the past year, and on much more trading than usual (at least 1.5 times "
                "its 50-day average volume).",
        "why": "A new 1-year high means everyone who bought in the past year is in profit, so few want to sell. Heavy volume shows "
               "big buyers are behind the move, not a handful of small trades.",
        "wrong": "Many breakouts fail and fall back into the old range within days, especially when the whole market is weak or the "
                 "share has already run up a lot. A breakout on a news spike can reverse just as fast."},
    "vcp": {
        "what": "Volatility contraction pattern: over 30 days the price swings get smaller and smaller (each 10-day range tighter "
                "than the one before), then the share closes above the top of that quiet base.",
        "why": "Shrinking swings suggest sellers are running out: each dip is bought sooner. When supply dries up, a small push can "
               "move the price out of the base quickly. Mark Minervini made this pattern famous.",
        "wrong": "A tight base can also break downward. The pattern is easy to see after the fact but rarer than it looks, and a "
                 "close just above the base can slip straight back."},
    "pocket_pivot": {
        "what": "An up day whose volume is bigger than the biggest volume on any down day in the past 10 days, with the close above "
                "the 10-day average.",
        "why": "It hints that buyers are stepping in more strongly than sellers have been, early, before a clear breakout. Gil "
               "Morales and Chris Kacher described it.",
        "wrong": "One strong volume day is a small sample: it can come from a single large order, index rebalancing or news, and "
                 "the next days may give it all back. It fires often, so many of its signals are noise."},
    "pullback20": {
        "what": "A share in a strong uptrend dips during the day down to its 20-day average, then closes back above it.",
        "why": "In a healthy uptrend, buyers often wait for a small dip to the short-term average to add shares. Buying that bounce "
               "gives a close stop (just below the dip) for the trend's next leg.",
        "wrong": "If the trend is ending, the 20-day average does not hold and the dip becomes a fall. In choppy markets the price "
                 "can touch the average again and again without going up."},
    "nr7": {
        "what": "The day with the narrowest high-to-low range of the last 7 days, or a day that stays inside the previous day's range "
                "(an inside day).",
        "why": "Very quiet days often come before bigger moves: like a coiled spring, the calm tends to end with a sharp move. "
               "Toby Crabel studied narrow-range days.",
        "wrong": "The quiet day says a move may come, not which way. In this app it is used only on leaders (shares already in an "
                 "uptrend), but the move can still be down, and quiet days also happen before holidays for no reason."},
    "delivery_surge": {
        "what": "On an up day, the share of trades where buyers actually took delivery (kept the shares rather than selling the same "
                "day) is at least 1.5 times its usual level. This uses NSE's delivery % data.",
        "why": "High delivery means investors bought to hold, not traders flipping intraday: a sign of real demand that may carry on.",
        "wrong": "Delivery % also jumps on block deals, index changes or a single large holder moving shares between accounts. "
                 "It is an Indian-market signal with little published testing."},
}

TITLE_PLAN = ("Entry is the next day's opening price. The stop is the setup's own low (for VCP, the low of its base), kept between "
              "1 and 1.5 times the share's usual daily move (ATR) below the entry. The target is twice the risk above the entry, so "
              "a win is worth two losses. Quantity is chosen so that hitting the stop loses about 1% of the account.")


def examples() -> dict:
    """{strategy: the latest finished trade from the 10-year test, with symbol, day, entry, stop, target, exit_day, exit, reason}."""
    from stock_research import swing_jobs
    with closing(swing_jobs._connect()) as conn:
        rows = conn.execute("SELECT setup, stats FROM swing_stats WHERE setup LIKE 'example:%'").fetchall()
    return {k.split(":", 1)[1]: json.loads(v) for k, v in rows}


def chart(df: pd.DataFrame, ex: dict) -> dict:
    """An ECharts option: about 60 trading days before the setup to 5 after the exit, as candles with the 20- and 50-day
    averages, entry/stop/target lines, and the setup and exit days marked."""
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    df["sma20"], df["sma50"] = df["close"].rolling(20).mean(), df["close"].rolling(50).mean()
    day, end = pd.Timestamp(ex["day"]), pd.Timestamp(ex.get("exit_day") or ex["day"])
    pos = df.index.get_indexer([day], method="nearest")[0]
    last = df.index.get_indexer([end], method="nearest")[0]
    w = df.iloc[max(0, pos - 60): min(len(df), last + 6)]
    dates = [d.date().isoformat() for d in w.index]
    r = lambda x: None if pd.isna(x) else round(float(x), 2)
    marks = [{"name": "Setup", "coord": [ex["day"], r(w.loc[day, "low"]) if day in w.index else None], "value": "Setup",
              "symbol": "pin", "itemStyle": {"color": "#3B82F6"}}]
    if ex.get("exit_day") and pd.Timestamp(ex["exit_day"]) in w.index:
        marks.append({"name": "Exit", "coord": [ex["exit_day"], r(ex["exit"])], "value": str(ex.get("reason", "exit")).title(),
                      "symbol": "pin", "itemStyle": {"color": "#16A34A" if ex.get("reason") == "target" else "#DC2626"}})
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"data": ["Price", "20-day average", "50-day average"]},
        "grid": {"left": 60, "right": 70, "top": 40, "bottom": 40},
        "xAxis": {"type": "category", "data": dates, "boundaryGap": True},
        "yAxis": {"type": "value", "scale": True},
        "series": [
            {"name": "Price", "type": "candlestick",
             "data": [[r(o), r(c), r(lo), r(h)] for o, c, lo, h in zip(w["open"], w["close"], w["low"], w["high"])],
             "itemStyle": {"color": "#16A34A", "color0": "#DC2626", "borderColor": "#16A34A", "borderColor0": "#DC2626"},
             "markLine": {"symbol": "none", "label": {"formatter": "{b}: {c}"},
                          "data": [{"name": "Entry", "yAxis": r(ex["entry"]), "lineStyle": {"color": "#3B82F6"}},
                                   {"name": "Stop", "yAxis": r(ex["stop"]), "lineStyle": {"color": "#DC2626", "type": "dashed"}},
                                   {"name": "Target", "yAxis": r(ex["target"]), "lineStyle": {"color": "#16A34A", "type": "dashed"}}]},
             "markPoint": {"data": marks}},
            {"name": "20-day average", "type": "line", "data": [r(x) for x in w["sma20"]], "showSymbol": False,
             "lineStyle": {"width": 1.5}},
            {"name": "50-day average", "type": "line", "data": [r(x) for x in w["sma50"]], "showSymbol": False,
             "lineStyle": {"width": 1.5}},
        ],
    }
