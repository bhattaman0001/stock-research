"""Portfolio: position sizing, and the decision panel for one share (when to buy or sell, how many shares,
intraday first, then a few days to 1 month, about 3 months and 1 year or more).
"""

import math
import re
from dataclasses import dataclass

import pandas as pd

from stock_research import config, market_data, technicals


# ====================================================================================================
# risk
# Position sizing, stop-loss and worst-case loss (pure arithmetic, no model). The decision panel below sizes every horizon with it,
# from the money and risk level you enter on screen (defaults: config.MODEL_CAPITAL at config.MODEL_RISK_TOLERANCE).
# ====================================================================================================

# ---------------------------------------------------------------- the model portfolio's risk limits

# risk_tolerance picks the defaults; any field set explicitly on a Profile wins.
# The money you type is the money for THIS share (not your whole savings), so all of it may go into the share. The risk level says
# how much of that money you are ready to lose if the price falls to the stop-loss: that decides how many shares, up to all it buys.
RISK_WORD = {"conservative": "Low", "moderate": "Medium", "aggressive": "High"}
TOLERANCE = {
    "conservative": {"risk_per_trade_pct": 5.0, "max_stock_pct": 100},
    "moderate":     {"risk_per_trade_pct": 10.0, "max_stock_pct": 100},
    "aggressive":   {"risk_per_trade_pct": 20.0, "max_stock_pct": 100},
}
# Horizon logic: a short-term trader needs a tight stop (noise matters less than capital); a long-term holder
# must survive normal swings, so the stop is wider and the position correspondingly smaller.
ATR_MULTIPLE = {"short": 1.5, "medium": 2.5, "long": 3.5}


@dataclass
class Profile:
    capital: float = config.MODEL_CAPITAL
    risk_tolerance: str = config.MODEL_RISK_TOLERANCE
    horizon: str = config.MODEL_HORIZON
    risk_per_trade_pct: float | None = None
    max_stock_pct: float | None = None
    min_reward_risk: float = 1.5

    def resolved(self) -> dict:
        base = TOLERANCE[self.risk_tolerance]
        return {k: (getattr(self, k) if getattr(self, k) is not None else v) for k, v in base.items()}


# ---------------------------------------------------------------- position sizing

SUPPORT_BUFFER_ATR = 0.5       # put the stop this far below a support zone, so a wick through it does not stop you out
MIN_STOP_ATR = 1.0             # never closer than 1 ATR: that is just noise
MIN_TOUCHES = 3               # a zone touched once or twice is not yet support
HIGH_VOLATILITY_PCT = 4.0


def choose_stop(entry: float, atr: float, k: float, supports: list[dict]) -> tuple[float, str]:
    """Walk down the support zones below the price (only zones with at least 3 touches), nearest first, and use the first whose stop is a sensible distance
    away (1 ATR .. 1.5 x the ATR stop distance). A zone that is too close is noise, so skip it and try the next one down.
    If none fits, use the plain ATR stop."""
    for zone in sorted((s for s in supports if s["level"] < entry and s["touches"] >= MIN_TOUCHES), key=lambda s: s["level"], reverse=True):
        stop = zone["level"] - SUPPORT_BUFFER_ATR * atr
        if MIN_STOP_ATR * atr <= entry - stop <= 1.5 * k * atr:
            return stop, f"below the support zone at ₹{zone['level']:.2f} ({zone['touches']} touches) with a {SUPPORT_BUFFER_ATR} ATR buffer"
    return entry - k * atr, f"{k} x ATR below entry"


FEE_SHARE_WARN = 0.25      # warn when charges use at least this share of the risk budget


def round_trip_loss(qty: int, entry: float, exit_price: float, intraday: bool = False) -> float:
    """Rupee loss if you buy at `entry` and sell at `exit_price`, including Groww charges and slippage."""
    if qty <= 0:
        return 0.0                                  # no shares, no trade, no cost (and side_costs divides by the order value)
    buy, sell = qty * entry, qty * exit_price
    extra = {"intraday": True} if intraday else {}
    return (buy - sell) + technicals.side_costs("buy", buy, **extra) * buy + technicals.side_costs("sell", sell, **extra) * sell


def inr(v: float) -> str:
    """Rupees in Indian style: ₹5,111 · ₹1.5 lakh · ₹1.02 crore."""
    if v >= 1e7:
        return f"₹{v / 1e7:,.2f} crore"
    if v >= 1e5:
        return f"₹{v / 1e5:,.2f} lakh"
    return f"₹{v:,.0f}" if v >= 100 else f"₹{v:,.2f}"


def too_small(capital: float, tolerance: str, entry: float, stop: float, lim: dict, binding: str) -> str:
    """Why 0 shares fit, in plain words: one share costs more than the money, or one share's loss at the stop-loss is more than the
    part of the money the risk level is ready to lose."""
    loss1 = round_trip_loss(1, entry, stop)                               # one share hitting the stop-loss, with charges
    tolerance = RISK_WORD.get(tolerance, tolerance)
    if entry > capital:
        return f"1 share costs {inr(entry)}, more than the {inr(capital)} you put in."
    return (f"If the price falls to the stop-loss ({inr(stop)}), 1 share loses about {inr(loss1)} with charges. At {tolerance} risk you are "
            f"ready to lose {lim['risk_per_trade_pct']:g}% of {inr(capital)}, which is {inr(capital * lim['risk_per_trade_pct'] / 100)}: less than one share's "
            f"loss. A higher risk level would allow it.")


def size_position(profile: Profile, entry: float, atr: float, supports: list[dict], resistances: list[dict],
                  symbol: str, horizon: str | None = None) -> dict:
    """Shares = risk budget / (entry - stop), trimmed so the worst case INCLUDING costs fits the budget, then capped by the
    per-stock limit. Returns the whole plan as a dict."""
    horizon = horizon or profile.horizon
    lim = profile.resolved()
    k = ATR_MULTIPLE[horizon]
    stop, method = choose_stop(entry, atr, k, supports)
    risk_per_share = entry - stop
    budget = profile.capital * lim["risk_per_trade_pct"] / 100

    qty_risk = math.floor(budget / risk_per_share) if risk_per_share > 0 else 0
    while qty_risk > 0 and round_trip_loss(qty_risk, entry, stop) > budget:      # costs must fit inside the budget too
        qty_risk -= 1

    caps = {"risk budget": qty_risk, "per-stock limit": math.floor(profile.capital * lim["max_stock_pct"] / 100 / entry)}
    binding = min(caps, key=caps.get)
    qty = caps[binding]

    nearest_res = min((r for r in resistances if r["level"] > entry), key=lambda r: r["level"], default=None)
    rr = (nearest_res["level"] - entry) / risk_per_share if nearest_res and risk_per_share > 0 else None
    loss = round_trip_loss(qty, entry, stop)
    gap_loss = round_trip_loss(qty, entry, stop - atr)           # exit fills one ATR below the stop (gap or fast move)
    atr_pct = atr / entry * 100

    warnings = []
    if qty == 0:
        warnings.append(too_small(profile.capital, profile.risk_tolerance, entry, stop, lim, binding))
    fees = loss - qty * risk_per_share                           # the part of the worst case that is Groww charges and slippage
    if qty > 0 and budget > 0 and fees / budget >= FEE_SHARE_WARN:
        warnings.append(f"Fixed costs take about ₹{fees:,.0f} ({fees / budget:.0%}) of your ₹{budget:,.0f} risk budget. Charges such as the sell-side "
                        "depository fee and GST are flat per trade, so they weigh most on small orders. A larger capital spreads them thinner.")
    if rr is not None and rr < profile.min_reward_risk:
        warnings.append(f"Not much room to rise: the price where it turned down before is close, so the possible gain is only {rr:.1f} times the possible loss.")
    if rr is None:
        warnings.append("It is at a new high, so there is no earlier turning point above to aim for.")
    if atr_pct > HIGH_VOLATILITY_PCT:
        warnings.append(f"It swings a lot (about {atr_pct:.1f}% in a normal day), so the exit price is set further away.")

    return {"symbol": symbol, "capital": profile.capital, "horizon": horizon, "entry": round(entry, 2), "stop": round(stop, 2),
            "stop_method": method, "stop_distance_pct": round((entry - stop) / entry * 100, 2), "atr": round(atr, 2),
            "risk_per_share": round(risk_per_share, 2), "risk_budget": round(budget, 2), "qty": qty,
            "position_value": round(qty * entry, 2), "pct_of_capital": round(qty * entry / profile.capital * 100, 2),
            "limited_by": binding, "caps": caps, "worst_case_loss": round(loss, 2),
            "worst_case_pct_of_capital": round(loss / profile.capital * 100, 2), "gap_loss": round(gap_loss, 2),
            "target_2r": round(entry + 2 * risk_per_share, 2), "nearest_resistance": nearest_res["level"] if nearest_res else None,
            "reward_risk": round(rr, 2) if rr is not None else None, "limits": lim, "warnings": warnings}


# ---------------------------------------------------------------- the decision panel for one share
# Python decides everything below from fixed, visible rules: a score per holding period, the price zones, when not to buy or sell, how
# many shares fit your risk budget, and how many of your holding the rules would sell. It is a rule-based reading of the data, not advice.

PATTERN_MEANING = {   # name: (direction, plain meaning)
    "hammer": (1, "a long lower wick after a fall: sellers pushed the price down but buyers pulled it back up. Often an early sign a fall is ending."),
    "bullish_engulfing": (1, "a rising candle whose body swallows the previous falling one: buyers took control that day."),
    "morning_star": (1, "a big fall, a small pause, then a strong rise: a three-day turn from falling to rising."),
    "bearish_engulfing": (-1, "a falling candle whose body swallows the previous rising one: sellers took control that day."),
    "evening_star": (-1, "a big rise, a small pause, then a strong fall: a three-day turn from rising to falling."),
    "doji": (0, "open and close almost equal: buyers and sellers were balanced. It means indecision; the next candles matter more."),
}
PATTERN_LOOKBACK = 60          # trading days of candles shown and scanned for patterns
HORIZONS = {"short": "A few days to 1 month", "medium": "About 3 months", "long": "1 year or more"}
DECISION = {2: "Good time to buy", 1: "Okay to buy", 0: "Wait and watch", -1: "Better not to buy yet", -2: "Don't buy now"}
HOLD_DECISION = {2: "Keep holding", 1: "Keep holding", 0: "Keep, but watch the exit price", -1: "Think about selling a little", -2: "Sell some"}
SELL_SHARE = {-2: 0.5, -1: 0.25}          # share of a holding the rules would sell at each score. Your own stop depends on your buy price,
                                          # which the app does not know: if the price closes below it, that rule is yours to apply.


def profile_min_rr(p: Profile) -> float:
    return p.min_reward_risk


def _clip(x: float) -> int:
    return int(max(-2, min(2, round(x))))


def pattern_events(df: pd.DataFrame, lookback: int = PATTERN_LOOKBACK) -> list[dict]:
    """Every candle pattern in the last `lookback` days: date, name, direction (+1 rising, -1 falling, 0 indecision), the candle, its meaning."""
    tail = df.tail(lookback)
    hits = technicals.detect_all(df).tail(lookback)
    out = []
    for day, row in hits.iterrows():
        for name, on in row.items():
            if on:
                c = tail.loc[day]
                out.append({"date": str(pd.Timestamp(day).date()), "name": name.replace("_", " "), "dir": PATTERN_MEANING[name][0],
                            "meaning": PATTERN_MEANING[name][1], "high": float(c["high"]), "low": float(c["low"])})
    return out


YOUNG_NOTE = ("Only {n} trading day{s} of price history (listed recently): the buy-and-hold decision needs at least a month, because its "
              "signals use 14 to 200 days of prices. Intraday works from today's 5-minute bars, so it is shown.")


def _young_setup(card: dict, capital: float, tolerance: str, df: pd.DataFrame | None, quote: dict | None) -> dict | None:
    """A share with too little history for the full panel (e.g. a new listing): intraday only, with the day's normal move taken as the
    average high-low range of the days there are (today's range if none)."""
    if not quote or quote.get("bars") is None or not len(quote["bars"]):
        return None
    df = df if df is not None else market_data.load_prices(card["symbol"])
    n = len(df) if df is not None else 0
    rng = float((df["high"] - df["low"]).mean()) if n else 0.0
    atr = rng if rng > 0 else float(quote["high"] - quote["low"]) or quote["price"] * 0.02
    avg_vol = float(df["volume"].mean()) if n and "volume" in df else None
    intra = intraday_setup(quote, atr, None, capital, tolerance, avg_vol)
    if intra:
        intra["notes"].append(f"New listing: the normal day's move is taken from only {max(n, 1)} day{'s' if n != 1 else ''} of prices, so treat sizes with extra care.")
    return {"symbol": card["symbol"], "price": quote["price"], "as_of": str(quote["date"]), "atr": atr, "capital": capital, "tolerance": tolerance,
            "held": 0, "intraday": intra, "quote_time": quote["time"], "horizons": {}, "zones": {"buy_low": None, "no_chase": None},
            "no_buy": [], "no_sell": [], "patterns": [], "support": None, "resistance": None,
            "young": YOUNG_NOTE.format(n=n, s="" if n == 1 else "s")}


def share_setup(card: dict, capital: float = config.MODEL_CAPITAL, tolerance: str = config.MODEL_RISK_TOLERANCE, held: int = 0,
                df: pd.DataFrame | None = None, quote: dict | None = None) -> dict | None:
    """The decision panel: per horizon a buy-side and a holder-side score with reasons, the price zones, the conditions that say
    'not now', and quantities. None when there is not enough price history for the technical snapshot."""
    snap, facts = card.get("snap") or {}, card.get("facts") or {}
    if not snap or not snap.get("atr14"):
        return _young_setup(card, capital, tolerance, df, quote)
    df = df if df is not None else market_data.load_prices(card["symbol"])
    price, atr, rsi = snap["close"], snap["atr14"], snap.get("rsi14") or 50
    sup = [z for z in snap["levels"]["support"] if z["level"] < price]
    res = [z for z in snap["levels"]["resistance"] if z["level"] > price]
    s1 = max(sup, key=lambda z: z["level"]) if sup else None
    r1 = min(res, key=lambda z: z["level"]) if res else None
    events = pattern_events(df)
    recent = [e for e in events if e["date"] >= str((pd.Timestamp(snap["as_of"]) - pd.Timedelta(days=10)).date())]
    bull_recent, bear_recent = any(e["dir"] > 0 for e in recent), any(e["dir"] < 0 for e in recent)
    score, flags = (card.get("quality") or {}).get("score"), card.get("flags") or []
    trend, strength, pos = snap.get("trend"), snap.get("strength"), facts.get("pos52")
    near_sup = s1 is not None and price - s1["level"] <= 1.0 * atr
    near_res = r1 is not None and r1["level"] - price <= 1.0 * atr
    up, down = trend == "uptrend", trend == "downtrend"

    # conditions, each a plain sentence: what argues against buying now, and against selling now
    no_buy, no_sell = [], []
    if rsi > 70:
        no_buy.append("It rose very fast lately: buying right after a sprint often means buying just before a pause.")
    if near_res:
        no_buy.append(f"The price is within one day's swing of a ceiling at ₹{r1['level']:,.2f} where it turned down {r1['touches']} times before.")
    if down:
        no_buy.append("The price is in a downtrend (below its 50- and 200-day averages): wait for it to stop falling.")
    if bear_recent:
        no_buy.append("A falling candle pattern appeared in the last two weeks (see the chart).")
    if pos is not None and pos >= 0.95:
        no_buy.append("It is at its 1-year high: there is no recent price history above to lean on.")
    if len(flags) >= 2:
        no_buy.append(f"The business has {len(flags)} warnings in its numbers.")
    if near_sup and s1["touches"] >= 3:
        no_sell.append(f"The price is at a floor (₹{s1['level']:,.2f}, held {s1['touches']} times): selling at a floor often means selling the low.")
    if up:
        no_sell.append("The uptrend is intact (above its 50- and 200-day averages).")
    if rsi < 30:
        no_sell.append("It fell very fast lately: falls that fast often bounce back.")
    if bull_recent:
        no_sell.append("A rising candle pattern appeared in the last two weeks (see the chart).")
    if score is not None and score >= 65 and not flags:
        no_sell.append(f"The business is healthy (score {score:.0f}/100, no warnings): a dip alone is weak reason to sell a long-term holding.")

    def votes(h: str) -> tuple[float, list[str]]:
        """Buy-side score for one horizon and the reasons, in the order they count."""
        v, why = 0.0, []
        tech = {"short": 1.0, "medium": 0.7, "long": 0.3}[h]          # how much the chart counts for this holding period
        fund = {"short": 0.0, "medium": 0.7, "long": 1.5}[h]          # how much the business counts
        if up:
            v += tech; why.append("uptrend")
        if down:
            v -= tech; why.append("downtrend")
        if strength == "strong" and snap.get("momentum_bias") == "bullish":
            v += 0.5 * tech; why.append("strong momentum")
        if rsi > 70:
            v -= tech; why.append(f"overheated (RSI {rsi:.0f})")
        if rsi < 30:
            v += 0.5 * tech; why.append(f"oversold (RSI {rsi:.0f})")
        if near_sup:
            v += tech; why.append(f"at support ₹{s1['level']:,.0f}")
        if near_res:
            v -= tech; why.append(f"under resistance ₹{r1['level']:,.0f}")
        if bull_recent:
            v += 0.5 * tech; why.append("rising candle pattern")
        if bear_recent:
            v -= 0.5 * tech; why.append("falling candle pattern")
        if score is not None and fund:
            if score >= 65:
                v += fund; why.append(f"healthy business ({score:.0f}/100)")
            elif score < 45:
                v -= fund; why.append(f"weak business ({score:.0f}/100)")
        if flags and fund:
            v -= min(2, len(flags)) * 0.5 * fund; why.append(f"{len(flags)} warning(s)")
        return v, why

    buy_profile = Profile(capital=capital, risk_tolerance=tolerance)
    horizons = {}
    for h in HORIZONS:
        v, why = votes(h)
        size = size_position(buy_profile, price, atr, snap["levels"]["support"], snap["levels"]["resistance"], card["symbol"], h)
        rr = size["reward_risk"]
        if h == "short" and rr is not None and rr < profile_min_rr(buy_profile):
            v -= 1; why.append(f"little room to the next ceiling (reward/risk {rr:.1f})")
        level = _clip(v)
        entry = price if level >= 1 or not s1 else min(price, s1["level"] + 0.25 * atr)
        if entry != price:
            size = size_position(buy_profile, entry, atr, snap["levels"]["support"], snap["levels"]["resistance"], card["symbol"], h)
        stop = size["stop"]
        target = (size["nearest_resistance"] or size["target_2r"]) if h == "short" else max(size["nearest_resistance"] or 0, size["target_2r"])
        sell_qty = math.floor(held * SELL_SHARE.get(level, 0))                # half on a sell signal, a quarter when it leans, else none
        horizons[h] = {"label": HORIZONS[h], "score": round(v, 2), "level": level, "decision": DECISION[level], "why": why,
                       "hold_level": level, "hold_decision": HOLD_DECISION[level],
                       "entry": round(entry, 2), "buy_now": level >= 1, "qty": size["qty"] if level >= 1 else 0, "planned_qty": size["qty"],
                       "stop": stop, "target": round(target, 2), "target_2r": size["target_2r"],
                       "worst_loss": size["worst_case_loss"], "reward_risk": size["reward_risk"], "sell_qty": sell_qty, "warnings": size["warnings"]}
    zones = {"buy_low": round(s1["level"], 2) if s1 else None, "buy_high": round(s1["level"] + 0.5 * atr, 2) if s1 else None,
             "no_chase": round(r1["level"] - 0.5 * atr, 2) if r1 else None, "sell_low": round(r1["level"] - 0.5 * atr, 2) if r1 else None,
             "sell_high": round(r1["level"], 2) if r1 else None, "low52": facts.get("low52"), "high52": facts.get("high52")}
    intra = None
    if quote:
        avg_vol = float(df["volume"].tail(20).mean()) if "volume" in df and len(df) else None
        intra = intraday_setup(quote, atr, trend, capital, tolerance, avg_vol)
    return {"symbol": card["symbol"], "price": price, "as_of": snap["as_of"], "atr": atr, "capital": capital, "tolerance": tolerance, "held": held,
            "intraday": intra, "quote_time": quote["time"] if quote else None, "horizons": horizons, "zones": zones, "no_buy": no_buy, "no_sell": no_sell, "patterns": events,
            "support": s1, "resistance": r1}


# ---------------------------------------------------------------- intraday: is today a good day to trade this share within the day?
# Rules on today's 5-minute bars: the opening range (the first 15 minutes' high and low), VWAP (the average price paid today, weighted
# by volume), how much of a normal day's move is already done, and whether volume is normal. A long-only reading: buying and selling
# the same day. Charges are estimated with the delivery rates the rest of the app uses, which are higher than intraday charges.

OPENING_RANGE_BARS = 3                 # 3 x 5 minutes = 09:15 to 09:30
INTRADAY_LAST_ENTRY = "14:45"          # after this there is too little time before the broker's square-off (about 15:15-15:20)
INTRADAY_REWARD_RISK = 1.5
INTRADAY_DECISION = {2: "Good day to trade", 1: "Okay day to trade", 0: "Unclear day", -1: "Poor day to trade", -2: "Bad day to trade"}


def intraday_setup(quote: dict, daily_atr: float, trend: str | None, capital: float, tolerance: str = config.MODEL_RISK_TOLERANCE,
                   avg_volume: float | None = None) -> dict | None:
    """The intraday reading of today's (or the last session's) 5-minute bars. None without bars."""
    bars = quote.get("bars")
    if bars is None or len(bars) < 1:
        return None
    price = quote["price"]
    tp = (bars["high"] + bars["low"] + bars["close"]) / 3
    vwap = float((tp * bars["volume"]).cumsum().iloc[-1] / max(bars["volume"].cumsum().iloc[-1], 1))
    orng = bars.head(OPENING_RANGE_BARS)
    or_high, or_low = float(orng["high"].max()), float(orng["low"].min())
    day_range = quote["high"] - quote["low"]
    used = day_range / daily_atr if daily_atr else None
    last_time = quote["time"]
    v, why, notes = 0.0, [], []
    if price > vwap:
        v += 1; why.append(f"above today's average price (VWAP ₹{vwap:,.2f})")
    elif price < vwap:
        v -= 1; why.append(f"below today's average price (VWAP ₹{vwap:,.2f})")
    if price > or_high:
        v += 1; why.append(f"broke above the first 15 minutes' high (₹{or_high:,.2f})")
    elif price < or_low:
        v -= 1; why.append(f"broke below the first 15 minutes' low (₹{or_low:,.2f})")
    else:
        why.append(f"still inside the first 15 minutes' range (₹{or_low:,.2f}–{or_high:,.2f})")
    if trend == "uptrend" and v > 0:
        v += 0.5; why.append("the daily trend is up too")
    if trend == "downtrend" and v < 0:
        v -= 0.5; why.append("the daily trend is down too")
    if used is not None and used >= 1.2:
        v -= 1 if v > 0 else 0; notes.append(f"Today's range is already {used:.1f}x a normal day's move: most of the day's move may be done.")
    if avg_volume and quote["session"] == "live":
        elapsed = max(1, len(bars)) / 75                                  # 75 five-minute bars in a full session
        pace = quote["volume"] / (avg_volume * elapsed) if avg_volume else None
        if pace is not None and pace < 0.5:
            v -= 0.5; notes.append(f"Volume is thin today (about {pace:.0%} of the usual pace): prices can jump between trades.")
    level = int(max(-2, min(2, round(v))))
    if quote["session"] == "live" and len(bars) < OPENING_RANGE_BARS:
        level, notes = 0, notes + ["The first 15 minutes are not over: wait for the opening range to form before reading the day."]
    if quote["session"] == "live" and last_time >= INTRADAY_LAST_ENTRY:
        level = min(level, 0)
        notes.append("It is after 14:45: too little time for a new intraday trade before the square-off.")
    if quote["session"] != "live":
        notes.append(f"The market is closed: this is a reading of the last session ({quote['date']:%a %d %b}), for information. "
                     "An intraday decision needs the market open.")
    stop = round(max(or_low, vwap - 0.3 * daily_atr) if price > vwap else or_low, 2)
    risk = price - stop
    target = round(price + INTRADAY_REWARD_RISK * risk, 2) if risk > 0 else None
    budget = capital * TOLERANCE[tolerance]["risk_per_trade_pct"] / 100
    qty = math.floor(min(budget / risk, capital / price)) if risk > 0 else 0
    while qty > 0 and round_trip_loss(qty, price, stop, intraday=True) > budget:    # charges must fit inside the loss allowance too
        qty -= 1
    worst = round_trip_loss(qty, price, stop, intraday=True) if risk > 0 else None
    if risk > 0 and qty == 0:
        loss1 = round_trip_loss(1, price, stop, intraday=True)
        notes.append(f"Not even 1 share fits: one share could lose about ₹{loss1:,.2f} with charges, more than the ₹{budget:,.0f} this risk level "
                     f"allows. You would need about {inr(loss1 / (TOLERANCE[tolerance]['risk_per_trade_pct'] / 100))} for 1 share, or a higher risk level.")
    elif worst and qty * risk < worst * 0.75:
        notes.append(f"Charges and slippage are {1 - qty * risk / worst:.0%} of the worst case here: the stop is so tight that costs matter.")
    ok = level >= 1 and quote["session"] == "live" and risk > 0
    return {"level": level, "decision": INTRADAY_DECISION[level], "why": why, "notes": notes, "price": price, "vwap": round(vwap, 2),
            "or_high": round(or_high, 2), "or_low": round(or_low, 2), "day_range_vs_normal": round(used, 2) if used else None,
            "entry": round(price, 2), "stop": stop if risk > 0 else None, "target": target, "qty": qty if ok else 0, "planned_qty": qty,
            "worst_loss": round(worst, 2) if worst is not None else None, "session": quote["session"], "time": last_time, "date": quote["date"]}


PLAIN_REASON = [   # (pattern in the rule's reason, good or bad for buying, plain words)
    (r"^uptrend", 1, "the price has been going up for months"),
    (r"^downtrend", -1, "the price has been going down for months"),
    (r"^strong momentum", 1, "it is rising quickly right now"),
    (r"^overheated", -1, "it rose too fast lately and often pauses after that"),
    (r"^oversold", 1, "it fell a lot lately and often bounces after that"),
    (r"^at support ₹([\d,]+)", 1, "it is near ₹{0}, a price it bounced up from before"),
    (r"^under resistance ₹([\d,]+)", -1, "it is just under ₹{0}, a price it turned down from before"),
    (r"^rising candle pattern", 1, "the last few days' candles hint at buyers taking over"),
    (r"^falling candle pattern", -1, "the last few days' candles hint at sellers taking over"),
    (r"^healthy business \((\d+)/100\)", 1, "the company itself is strong ({0} out of 100)"),
    (r"^weak business \((\d+)/100\)", -1, "the company itself looks weak ({0} out of 100)"),
    (r"^(\d+) warning", -1, "{0} warning sign(s) in the company's numbers"),
    (r"^little room to the next ceiling", -1, "not much room to rise before the price usually turns down"),
]


def plain_reasons(why: list[str]) -> tuple[list[str], list[str]]:
    """The rules' short reasons ('uptrend', 'under resistance ₹1,109') turned into plain words, split into good and bad for buying."""
    good, bad = [], []
    for w in why:
        for pat, sign, text in PLAIN_REASON:
            if m := re.match(pat, w):
                (good if sign > 0 else bad).append(text.format(*m.groups()))
                break
        else:
            bad.append(w)
    return good, bad


def setup_lines(st_: dict) -> list[str]:
    """The decision panel as fact lines for the model."""
    z = st_["zones"]
    out = [f"Decision rules (Python, fixed; a rule-based reading, not advice) for a capital of ₹{st_['capital']:,.0f} at {st_['tolerance']} risk; price ₹{st_['price']:,.2f} on {st_['as_of']}."]
    if z["buy_low"]:
        out.append(f"Good price to buy: ₹{z['buy_low']:,.2f} to ₹{z['buy_high']:,.2f} (just above a price it bounced up from before).")
    if z["no_chase"]:
        out.append(f"Too high to buy above ₹{z['no_chase']:,.2f}: just under ₹{z['sell_high']:,.2f}, where it turned down before. Good price to take profit for holders: ₹{z['sell_low']:,.2f} to ₹{z['sell_high']:,.2f}.")
    if i := st_.get("intraday"):
        qty = f"about {i['qty']} shares at ₹{i['entry']:,.2f}" if i["qty"] else "0 shares now"
        out.append(f"Intraday ({'live, ' + i['time'] if i['session'] == 'live' else 'last session ' + str(i['date'])}): {i['decision']} "
                   f"({', '.join(i['why'])}); {qty}" + (f"; stop-loss ₹{i['stop']:,.2f}; target ₹{i['target']:,.2f}; square off the same day" if i["stop"] else "") + ".")
        out += [f"Intraday note: {n}" for n in i["notes"]]
    for h in st_["horizons"].values():
        qty = (f"buy about {h['qty']} shares at ₹{h['entry']:,.2f}" if h["qty"] else
               f"0 shares now; if the signal turns to buy near ₹{h['entry']:,.2f}, about {h['planned_qty']} shares")
        good, bad = plain_reasons(h["why"])
        out.append(f"{h['label']}: {h['decision']} ({'; '.join(good + bad) or 'no clear sign either way'}); {qty}; stop-loss ₹{h['stop']:,.2f}; target ₹{h['target']:,.2f}; "
                   f"worst case about ₹{h['worst_loss']:,.0f} if the stop is hit.")
        if st_["held"]:
            out.append(f"{h['label']}, for your {st_['held']} shares: {h['hold_decision']}; the rules would sell {h['sell_qty']} of them.")
    if st_.get("young"):
        out.append(st_["young"])
    out += [f"Reason not to buy now: {x}" for x in st_["no_buy"]] + [f"Reason not to sell now: {x}" for x in st_["no_sell"]]
    out += [f"Candle pattern on {e['date']}: {e['name']}, {e['meaning']}" for e in st_["patterns"][-4:]]
    return out
