"""One verdict per share: invest or not, and for how long, from the business and the price. The chart only sets the timing.

Why the chart cannot decide: replaying the app's own chart rules on past prices shows they are weak beyond a month (on IOC, 1-year
buy calls were followed by a rise 50% of the time against 69% on any day). Business quality and price against worth carry the call.

  business : health score 65+ strong, 45-64 average, under 45 weak; 2+ warning signs count as weak
  price    : worth at least 20% above the price = cheap; valuation.is_fair = fair; else expensive. Worth over twice the price is
             treated as fair (usually a data effect). No worth worked out = judged on the business alone, said so.
  verdict  : weak -> Don't invest | strong + cheap/fair -> Invest (5+ years if profit growth and return on equity are both 15%+,
             else 3-5 years) | strong + expensive -> Wait | average + cheap -> Invest small, until it reaches its worth |
             average + fair -> Wait | average + expensive -> Don't invest
  timing   : for Invest calls only: in a downtrend, buy in 3 parts over 3 months; else buy now
"""

from stock_research import valuation

KINDS = ("stock", "bank")
STRONG, AVERAGE = 65, 45
CHEAP, TOO_GOOD = 0.20, 1.0
LONG_GROWTH, LONG_ROE = 0.15, 0.15
COLOUR = {"Invest": "green", "Invest small": "green", "Wait": "gray", "Don't invest": "red", "Not enough data": "gray"}


def _rs(x: float) -> str:
    return f"₹{x:,.0f}"


def _price(v: dict | None) -> tuple[str | None, list[str]]:
    """('cheap' | 'fair' | 'expensive' | None, reasons). Banks and lenders are valued on book value and return on equity (method 'pb')."""
    if not v or not v.get("ok") or v.get("margin") is None or not v.get("price"):
        return None, ["The fair price could not be worked out for it, so this is judged on the business alone."]
    base, price, m = v["cases"]["base"], v["price"], v["margin"]
    pb = v.get("method") == "pb"
    if pb:
        implied, actual, what = v.get("implied_roe"), (v.get("inputs") or {}).get("roe"), "return on equity"
    else:
        implied, actual, what = v.get("implied_growth"), (v.get("inputs") or {}).get("growth_seen"), "growth a year"
    known = implied is not None and actual is not None
    if m > TOO_GOOD:
        return "fair", [f"Worth about {_rs(base)}, {base / price:.1f} times the price of {_rs(price)}: too good to be true (usually the data), "
                        "so it is treated as only fairly priced."]
    if m >= CHEAP:
        return "cheap", [f"Worth about {_rs(base)} against a price of {_rs(price)}: {m:.0%} above it."]
    if valuation.is_fair(v):
        if m >= valuation.DEAR or not known:
            return "fair", [f"Price {_rs(price)} is close to its worth of about {_rs(base)} ({m:+.0%})."]
        return "fair", [f"Price {_rs(price)} is above its worth of about {_rs(base)}, but you pay for about {implied:.0%} {what}; "
                        f"it {'earns' if pb else 'has grown'} {actual:.0%}: a fair price for this business."]
    gap = f"Price {_rs(price)} is {price / base - 1:.0%} above its worth of about {_rs(base)}"
    if known:
        gap += f" and assumes {implied:.0%} {what}; it {'earns' if pb else 'has shown'} {actual:.0%}"
    return "expensive", [gap + f": it becomes fair below {_rs(base)}."]


def decide(card: dict) -> dict | None:
    """{'call', 'colour', 'hold', 'timing', 'reasons', 'business', 'price'} for a company share, None for funds and trusts."""
    if card.get("kind") not in KINDS:
        return None
    score, flags, m = (card.get("quality") or {}).get("score"), card.get("flags") or [], card.get("metrics") or {}
    if score is None:
        return {"call": "Not enough data", "colour": COLOUR["Not enough data"], "hold": "", "timing": None, "business": None, "price": None,
                "reasons": ["Its financial statements could not be read, so the business cannot be judged."]}
    business = "weak" if score < AVERAGE or len(flags) >= 2 else "strong" if score >= STRONG else "average"
    reasons = [f"Business health {score:.0f}/100 ({business})" + (f", {len(flags)} warning sign{'s' if len(flags) > 1 else ''}: {'; '.join(flags[:2])}"
                                                                  if flags else "") + "."]
    growth, roe = m.get("profit_cagr_all"), m.get("roe")
    if growth is not None or roe is not None:
        reasons.append("Profit grew " + (f"{growth:.0%} a year" if growth is not None else "at an unknown rate")
                       + (f"; return on equity {roe:.0%}" if roe is not None else "") + ".")
    price, why = _price(card.get("value"))
    reasons += why
    v = card.get("value") or {}
    hold = ""
    if business == "weak":
        call = "Don't invest"
    elif business == "strong" and price in ("cheap", "fair", None):
        call = "Invest"
        hold = "5+ years" if (growth or 0) >= LONG_GROWTH and (roe or 0) >= LONG_ROE else "3-5 years"
    elif business == "strong":
        call = "Wait"
    elif price == "cheap":
        call, hold = "Invest small", f"until it reaches about {_rs(v['cases']['base'])} (about 1-2 years)"
    elif price in ("fair", None):
        call = "Wait"
        reasons.append(f"An average business (under {STRONG}/100) at no discount: no edge to invest on.")
    else:
        call = "Don't invest"
    timing = None
    if call in ("Invest", "Invest small"):
        timing = "Buy in 3 parts over 3 months" if (card.get("snap") or {}).get("trend") == "downtrend" else "Buy now"
    return {"call": call, "colour": COLOUR[call], "hold": hold, "timing": timing, "reasons": reasons, "business": business, "price": price}


# ---------------------------------------------------------------- up to 6 months
# Tested on Nifty 200 members every month since 2017 (next 126 trading days): the top fifth by their last 6 months' return did 4.3%
# better than the average share over the next 6 months, ahead in 8 of 9 years, and rose 64% of the time against 62% for any share.
# So it adds return, not safety. The chart rules, closeness to the 52-week high, bounces and calm shares did not hold up.

DAYS_6M = 126
TOP, NEAR = 0.80, 0.60
MIN_RANKED = 50
SHORT_COLOUR = {"Invest": "green", "Wait": "gray", "Don't invest": "red", "Not enough data": "gray"}


def short_decide(card: dict, universe: list[float], asof: str | None = None, today=None) -> dict | None:
    """{'call', 'colour', 'hold', 'exit', 'reasons', 'rank'} for holding at most 6 months, None for funds and trusts."""
    if card.get("kind") not in KINDS:
        return None
    ret = card.get("return_6m")
    if ret is None or len(universe) < MIN_RANKED:
        why = "It has less than 6 months of prices." if ret is None else f"Only {len(universe)} shares had recent prices to compare it with."
        return {"call": "Not enough data", "colour": SHORT_COLOUR["Not enough data"], "hold": "", "exit": "", "reasons": [why], "rank": None}
    rank = sum(r < ret for r in universe) / len(universe)
    long_run = decide(card) or {}
    reasons = [f"{'Up' if ret >= 0 else 'Down'} {abs(ret):.0%} in the last 6 months: better than {rank:.0%} of {len(universe)} Nifty 200 shares"
               + (f" (prices to {asof})" if asof else "") + "."]
    hold = exit_ = ""
    if long_run.get("business") == "weak":
        call = "Don't invest"
        reasons.append(long_run["reasons"][0] + " A weak business can fall hard, whatever its recent run.")
    elif rank >= TOP and card.get("in_universe") is False:
        call = "Wait"
        reasons.append("In the top fifth, but this share is not in Nifty 200: the 10-year test only covered Nifty 200 shares, so the edge is "
                       "not proven for it.")
    elif rank >= TOP:
        call, hold = "Invest", "6 months"
        from datetime import date as _date, timedelta
        exit_ = (f"Review on {(today or _date.today()) + timedelta(days=182):%d %b %Y}. Don't sell on dips before then: since 2017 that "
                 "did not help (top-fifth shares already below their 50-day average did +19% over 6 months, the rest +17%).")
        reasons.append("Since 2017, shares in the top fifth like this did 4.3% better than the average share over the next 6 months, "
                       "in 8 of 9 years. They still rose only 64% of the time, so expect about 1 in 3 to fall.")
    elif rank >= NEAR:
        call = "Wait"
        reasons.append(f"Strong, but not in the top fifth (needs to beat {TOP:.0%} of them): no proven edge for 6 months yet.")
    else:
        call = "Don't invest"
        reasons.append(f"Below the top {1 - NEAR:.0%}: shares lagging like this did no better than average over the next 6 months.")
    return {"call": call, "colour": SHORT_COLOUR[call], "hold": hold, "exit": exit_, "reasons": reasons, "rank": rank}


_universe: dict = {}
ASOF: dict = {}                 # index -> the newest price date its returns were worked out to


def universe_returns(key: str = "nifty200", today: str | None = None) -> list[float]:
    """The last-6-month return of every share in the index with fresh stored prices. Kept for the day only when there are enough to
    rank against; [] when the stored prices are older than 10 days or the member list cannot be read (the call is then Not enough data)."""
    import sqlite3
    from contextlib import closing
    from datetime import date
    from stock_research import config, scanner
    today = today or date.today().isoformat()
    if (key, today) in _universe:
        return _universe[(key, today)]
    try:
        syms = [m["symbol"] for m in scanner.members(key)]
        out = []
        with closing(sqlite3.connect(config.DB_PATH)) as conn:
            newest = (conn.execute("SELECT MAX(date) FROM prices").fetchone()[0] or "")[:10]
            if not newest or newest < _days_before(today, 10):
                return []
            for s in syms:
                rows = conn.execute("SELECT date, close FROM prices WHERE symbol=? ORDER BY date DESC LIMIT ?", (s, DAYS_6M + 1)).fetchall()
                if len(rows) == DAYS_6M + 1 and rows[0][0][:10] >= _days_before(newest, 10) and rows[-1][1]:
                    out.append(rows[0][1] / rows[-1][1] - 1)
    except Exception:
        return []
    if len(out) >= MIN_RANKED:
        _universe[(key, today)] = out
        ASOF[key] = newest
    return out


def _days_before(day: str, n: int) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(day[:10]) - timedelta(days=n)).isoformat() if day else ""
