"""Portfolio: position sizing, and the decision panel for one share (when to buy or sell, how many shares,
for a few days to 1 month, about 3 months and 1 year or more).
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


def round_trip_loss(qty: int, entry: float, exit_price: float) -> float:
    """Rupee loss if you buy at `entry` and sell at `exit_price`, including Groww charges and slippage."""
    if qty <= 0:
        return 0.0                                  # no shares, no trade, no cost (and side_costs divides by the order value)
    buy, sell = qty * entry, qty * exit_price
    return (buy - sell) + technicals.side_costs("buy", buy) * buy + technicals.side_costs("sell", sell) * sell


def indian(v: float) -> str:
    """Whole rupees with Indian digit grouping (the last three digits, then pairs): ₹1,07,186 · ₹15,91,766 · -₹2,495."""
    n = round(abs(v))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return ("-" if v < 0 and n else "") + "₹" + s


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
# many shares fit your risk budget, and how many of your holding the rules would sell.

RULES = {          # the decision panel's tunable numbers; tune.py tests other values on past prices before any is changed
    "rsi_hot": 80,     # RSI above this: overheated (counts against buying). Tuned 2026-12-23 from 70 (tune.py: shares above 70 often kept rising)
    "rsi_cold": 30,    # RSI below this: oversold (counts for buying)
    "near_atr": 0.5,   # within this many days' normal swing (ATR) of a support or resistance level counts as 'at' it. Tuned from 1.0
    "momentum": 0.5,   # weight of strong momentum, as a share of the chart's weight
    "oversold": 0.5,   # weight of being oversold, as a share of the chart's weight
}
VALUE_CHEAP = 0.20         # base fair value at least this far above the price: a margin of safety (long holds)
VALUE_STRETCH = 0.10       # the price assumes this much more yearly growth than the business has shown: stretched (long holds)
HORIZONS = {"short": "A few days to 1 month", "medium": "About 3 months", "long": "1 year or more"}
DECISION = {2: "Good time to buy", 1: "Okay to buy", 0: "Wait and watch", -1: "Better not to buy yet", -2: "Don't buy now"}
HOLD_DECISION = {2: "Keep holding", 1: "Keep holding", 0: "Keep, but watch the exit price", -1: "Think about selling a little", -2: "Sell some"}
SELL_SHARE = {-2: 0.5, -1: 0.25}          # share of a holding the rules would sell at each score. Your own stop depends on your buy price,
                                          # which the app does not know: if the price closes below it, that rule is yours to apply.


def profile_min_rr(p: Profile) -> float:
    return p.min_reward_risk


def _clip(x: float) -> int:
    return int(max(-2, min(2, round(x))))


YOUNG_NOTE = ("Only {n} trading day{s} of price history (listed recently): the buy-and-hold decision needs at least a month, because its "
              "signals use 14 to 200 days of prices.")


def _young_setup(card: dict, capital: float, tolerance: str, df: pd.DataFrame | None, quote: dict | None) -> dict | None:
    """A share with too little history for the full panel (e.g. a new listing): no horizons, only the note saying why."""
    df = df if df is not None else market_data.load_prices(card["symbol"])
    n = len(df) if df is not None else 0
    if quote:
        price, as_of = quote["price"], str(quote["date"])
    elif n:
        price, as_of = float(df["close"].iloc[-1]), str(pd.Timestamp(df.index[-1]).date())
    else:
        return None
    return {"symbol": card["symbol"], "price": price, "as_of": as_of, "atr": None, "capital": capital, "tolerance": tolerance,
            "held": 0, "horizons": {}, "zones": {"buy_low": None, "no_chase": None},
            "no_buy": [], "no_sell": [], "support": None, "resistance": None,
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
    score, flags = (card.get("quality") or {}).get("score"), card.get("flags") or []
    trend, strength, pos = snap.get("trend"), snap.get("strength"), facts.get("pos52")
    near_sup = s1 is not None and price - s1["level"] <= RULES["near_atr"] * atr
    near_res = r1 is not None and r1["level"] - price <= RULES["near_atr"] * atr
    up, down = trend == "uptrend", trend == "downtrend"

    # conditions, each a plain sentence: what argues against buying now, and against selling now
    no_buy, no_sell = [], []
    if rsi > RULES["rsi_hot"]:
        no_buy.append("It rose very fast lately: buying right after a sprint often means buying just before a pause.")
    if near_res:
        no_buy.append(f"The price is within one day's swing of a ceiling at ₹{r1['level']:,.2f} where it turned down {r1['touches']} times before.")
    if down:
        no_buy.append("The price is in a downtrend (below its 50- and 200-day averages): wait for it to stop falling.")
    if pos is not None and pos >= 0.95:
        no_buy.append("It is at its 1-year high: there is no recent price history above to lean on.")
    if len(flags) >= 2:
        no_buy.append(f"The business has {len(flags)} warnings in its numbers.")
    if near_sup and s1["touches"] >= 3:
        no_sell.append(f"The price is at a floor (₹{s1['level']:,.2f}, held {s1['touches']} times): selling at a floor often means selling the low.")
    if up:
        no_sell.append("The uptrend is intact (above its 50- and 200-day averages).")
    if rsi < RULES["rsi_cold"]:
        no_sell.append("It fell very fast lately: falls that fast often bounce back.")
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
            v += RULES["momentum"] * tech; why.append("strong momentum")
        if rsi > RULES["rsi_hot"]:
            v -= tech; why.append(f"overheated (RSI {rsi:.0f})")
        if rsi < RULES["rsi_cold"]:
            v += RULES["oversold"] * tech; why.append(f"oversold (RSI {rsi:.0f})")
        if near_sup:
            v += tech; why.append(f"at support ₹{s1['level']:,.0f}")
        if near_res:
            v -= tech; why.append(f"under resistance ₹{r1['level']:,.0f}")
        if score is not None and fund:
            if score >= 65:
                v += fund; why.append(f"healthy business ({score:.0f}/100)")
            elif score < 45:
                v -= fund; why.append(f"weak business ({score:.0f}/100)")
        if flags and fund:
            v -= min(2, len(flags)) * 0.5 * fund; why.append(f"{len(flags)} warning(s)")
        val = card.get("value") or {}
        if h == "long" and val.get("ok"):                             # fair value counts for long holds only
            from stock_research import valuation
            if val["margin"] >= VALUE_CHEAP:
                v += 0.5 * fund; why.append(f"below fair value (₹{val['cases']['base']:,.0f})")
            elif valuation.is_stretched(val):
                pb = val.get("method") == "pb"
                implied = val["implied_roe"] if pb else val["implied_growth"]
                actual = val["inputs"]["roe"] if pb else val["inputs"]["growth_seen"]
                v -= 0.5 * fund; why.append(f"price assumes {implied:.0%} {'return on equity' if pb else 'growth'}, has shown {actual:.0%}")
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
    return {"symbol": card["symbol"], "price": price, "as_of": snap["as_of"], "atr": atr, "capital": capital, "tolerance": tolerance, "held": held,
            "horizons": horizons, "zones": zones, "no_buy": no_buy, "no_sell": no_sell, "support": s1, "resistance": r1}


PLAIN_REASON = [   # (pattern in the rule's reason, good or bad for buying, plain words)
    (r"^uptrend", 1, "the price has been going up for months"),
    (r"^downtrend", -1, "the price has been going down for months"),
    (r"^strong momentum", 1, "it is rising quickly right now"),
    (r"^overheated", -1, "it rose too fast lately and often pauses after that"),
    (r"^oversold", 1, "it fell a lot lately and often bounces after that"),
    (r"^at support ₹([\d,]+)", 1, "it is near ₹{0}, a price it bounced up from before"),
    (r"^under resistance ₹([\d,]+)", -1, "it is just under ₹{0}, a price it turned down from before"),
    (r"^healthy business \((\d+)/100\)", 1, "the company itself is strong ({0} out of 100)"),
    (r"^weak business \((\d+)/100\)", -1, "the company itself looks weak ({0} out of 100)"),
    (r"^(\d+) warning", -1, "{0} warning sign(s) in the company's numbers"),
    (r"^below fair value \((₹[\d,]+)\)", 1, "its cash flows are worth about {0} a share, well above the price"),
    (r"^price assumes (\d+%) growth, has shown (-?\d+%)", -1, "the price assumes {0} growth a year; the business has grown {1}"),
    (r"^price assumes (\d+%) return on equity, has shown (-?\d+%)", -1, "the price assumes a {0} return on equity; it earns {1}"),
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
    out = [f"Decision rules (Python, fixed) for a capital of ₹{st_['capital']:,.0f} at {st_['tolerance']} risk; price ₹{st_['price']:,.2f} on {st_['as_of']}."]
    if z["buy_low"]:
        out.append(f"Good price to buy: ₹{z['buy_low']:,.2f} to ₹{z['buy_high']:,.2f} (just above a price it bounced up from before).")
    if z["no_chase"]:
        out.append(f"Too high to buy above ₹{z['no_chase']:,.2f}: just under ₹{z['sell_high']:,.2f}, where it turned down before. Good price to take profit for holders: ₹{z['sell_low']:,.2f} to ₹{z['sell_high']:,.2f}.")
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
    return out
