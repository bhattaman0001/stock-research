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
        return "fair", [f"Price {_rs(price)} is above its {'book-based' if pb else 'cash-flow'} worth of about {_rs(base)}, but only assumes about "
                        f"{implied:.0%} {what}, close to the {actual:.0%} it {'earns' if pb else 'has shown'}: a fair price for this business."]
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
