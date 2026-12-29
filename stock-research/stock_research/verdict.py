"""One verdict per share: invest or not, and for how long, from the business and the price. The chart only sets the timing.

Why the chart cannot decide: replaying the app's own chart rules on past prices shows they are weak beyond a month (on IOC, 1-year
buy calls were followed by a rise 50% of the time against 69% on any day). Business quality and price against worth carry the call.

  business : health score 65+ strong, 45-64 average, under 45 weak; 2+ warning signs count as weak
  price    : worth at least 20% above the price = cheap; valuation.is_fair = fair; else expensive. Worth over twice the price is
             treated as fair (usually a data effect). No worth worked out = judged on the business alone, said so.
  verdict  : weak -> Don't invest | strong + cheap/fair -> Invest (5+ years if return on equity is 15%+ and 80%+ of profit turns into
             cash, else 3-5 years) | strong + expensive -> Wait | average + cheap -> Invest small, until it reaches its worth |
             average + fair -> Wait | average + expensive -> Don't invest
  timing   : for Invest calls only: in a downtrend, buy in 3 parts over 3 months; else buy now
"""

import re
from typing import TypedDict


class Decision(TypedDict, total=False):
    """The one shape every call in this module returns (shares, funds, schemes, ETFs, REITs; bonds use the same keys).
    call: the word shown big (Invest, Invest small, Wait, Don't invest, Not enough data); colour: its colour;
    hold: how long ('5+ years', '' when not investing); reasons: plain sentences; the rest depend on the type."""
    call: str
    colour: str
    hold: str
    reasons: list[str]
    timing: str | None
    business: str | None
    price: str | None
    type: str                         # ETFs: broad, gold, silver, debt, international, sector
    exit: str                         # 6-month call: when to review it
    rank: float | None                # 6-month call: share of Nifty 200 it beat


from stock_research import valuation

KINDS = ("stock", "bank")
STRONG, AVERAGE = 65, 45
CHEAP, TOO_GOOD = 0.20, 1.0
LONG_GROWTH, LONG_ROE = 0.15, 0.15
INVESTOR_ADJUST = True          # Buffett and Coffee Can move the long-run call one step when they agree (investor_backtest checks it)
OWNER_KEEPS_ON = True           # your choice (29 Dec 2026): keep the adjustment on even though the past test found no edge (3 of 6)
CYCLICAL = re.compile(r"metal|mining|steel|alumin|copper|zinc|oil|gas|petro|energy|power|cement|chemical|commodit|basic materials", re.I)
COLOUR = {"Invest": "green", "Invest small": "green", "Wait": "gray", "Don't invest": "red", "Not enough data": "gray"}


def _rs(x: float) -> str:
    return f"₹{x:,.0f}"


def _lender(card: dict) -> bool:
    """A bank or NBFC: labelled so, or valued on book value and return on equity."""
    return card.get("kind") == "bank" or (card.get("value") or {}).get("method") == "pb"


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
        return None, [f"Worth about {_rs(base)}, {base / price:.1f} times the price of {_rs(price)}: too good to trust (usually the data), "
                      "so the price is left out and this is judged on the business alone."]
    if m >= CHEAP and v["cases"]["bear"] >= price:
        return "cheap", [f"Worth about {_rs(base)} against a price of {_rs(price)}: {m:.0%} above it, and even the bad case "
                         f"({_rs(v['cases']['bear'])}) is above the price."]
    if m >= CHEAP:
        return "fair", [f"Worth about {_rs(base)}, {m:.0%} above the price of {_rs(price)}, but the bad case ({_rs(v['cases']['bear'])}) is "
                        "below it: the gap is within what the estimate can be off by, so it counts as fair, not cheap."]
    if valuation.is_fair(v):
        if m >= valuation.DEAR or not known:
            return "fair", [f"Price {_rs(price)} is close to its worth of about {_rs(base)} ({m:+.0%})."]
        return "fair", [f"Price {_rs(price)} is above its worth of about {_rs(base)}, but you pay for about {implied:.0%} {what}; "
                        f"it {'earns' if pb else 'has grown'} {actual:.0%}: a fair price for this business."]
    gap = f"Price {_rs(price)} is {price / base - 1:.0%} above its worth of about {_rs(base)}"
    if known:
        gap += f" and assumes {implied:.0%} {what}; it {'earns' if pb else 'has shown'} {actual:.0%}"
    return "expensive", [gap + f": it becomes fair below {_rs(base)}."]


def decide(card: dict) -> Decision | None:
    """{'call', 'colour', 'hold', 'timing', 'reasons', 'business', 'price'} for a company share, None for funds and trusts."""
    if card.get("kind") not in KINDS:
        return None
    score, flags, m = (card.get("quality") or {}).get("score"), card.get("flags") or [], card.get("metrics") or {}
    if score is None:
        return {"call": "Not enough data", "colour": COLOUR["Not enough data"], "hold": "", "timing": None, "business": None, "price": None,
                "reasons": ["Its financial statements could not be read, so the business cannot be judged."]}
    why_no_value = (card.get("value") or {}).get("why") or ""
    if why_no_value.startswith("Insurers"):
        return {"call": "Not enough data", "colour": COLOUR["Not enough data"], "hold": "", "timing": None, "business": None, "price": None,
                "reasons": ["An insurer: its worth depends on embedded value (what its policies will earn), which free data does not publish."]}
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
    hold, capped = "", False
    if business == "weak":
        call = "Don't invest"
    elif business == "strong" and price in ("cheap", "fair", None):
        call = "Invest"
        cash = m.get("fcf_conversion")                  # high returns that turn into cash (growth is already in the worth)
        hold = "5+ years" if (roe or 0) >= LONG_ROE and (cash is None and _lender(card) or (cash or 0) >= 0.8) else "3-5 years"
    elif business == "strong":
        call = "Wait"
    elif price == "cheap":
        call, hold = "Invest small", f"until it reaches about {_rs(v['cases']['base'])} (about 1-2 years)"
    elif price in ("fair", None):
        call = "Wait"
        reasons.append(f"An average business (under {STRONG}/100) at no discount: no edge to invest on.")
    else:
        call = "Don't invest"
    if call == "Invest" and CYCLICAL.search(" ".join(x for x in (card.get("sector"), card.get("industry")) if x)):
        call, capped = "Invest small", True
        reasons.append("A cyclical business (metals, oil, power, cement, chemicals): its profits peak and fall with prices, and it looks "
                       "cheapest at the top of the cycle, so at most a small part of your money.")
    if call == "Invest" and _lender(card) and not {"gross_npa", "capital_adequacy"} <= set(m):
        call, capped = "Invest small", True
        reasons.append("A lender without its bad-loan (NPA) and capital figures entered: those are 25 of its 100 health points, "
                       "so at most a small part until they are added (data/manual csv).")
    if (card.get("value") or {}).get("warning"):
        reasons.append(card["value"]["warning"])
    if call == "Invest small" and not hold:
        hold = "3-5 years"
    call, hold, why = _investor_step(call, hold, price, capped, card.get("checklists"))
    if why:
        reasons.append(why)
    timing = None
    if call in ("Invest", "Invest small"):
        timing = "Buy in 3 parts over 3 months" if (card.get("snap") or {}).get("trend") == "downtrend" else "Buy now"
    return {"call": call, "colour": COLOUR[call], "hold": hold, "timing": timing, "reasons": reasons, "business": business, "price": price}


def _investor_step(call: str, hold: str, price: str | None, capped: bool, ck: dict | None) -> tuple[str, str, str | None]:
    """Buffett and Coffee Can both pass: one step up (Invest small -> Invest, and Invest held 5+ years); both fail: one step down
    (Invest -> Invest small -> Wait). Anything else, a missing or too-new check, the switch off, an expensive price, or a call
    kept small on purpose (cyclical, lender without bad-loan figures): no change. Wait and Don't invest are never raised."""
    if not INVESTOR_ADJUST or not ck:
        return call, hold, None
    b, c = ck.get("buffett") or {}, ck.get("coffee_can") or {}
    if b.get("pass") is None or c.get("pass") is None or b["pass"] != c["pass"]:
        return call, hold, None
    from stock_research import investor_backtest
    try:
        past = investor_backtest.load()
    except Exception:
        past = None
    if past and past.get("kept") is False and not OWNER_KEEPS_ON:     # no edge in the past test: the checks stay on the card only
        return call, hold, None
    named = f"Buffett ({b.get('score')}/100) and Coffee Can ({c.get('label')})"
    if b["pass"]:
        if call == "Invest small" and not capped and price != "expensive":
            return "Invest", "5+ years", f"Raised to Invest: passes {named}."
        if call == "Invest" and hold != "5+ years":
            return "Invest", "5+ years", f"Held 5+ years: passes {named}."
        return call, hold, None
    if call == "Invest":
        return "Invest small", "3-5 years", f"Lowered to Invest small: fails {named}."
    if call == "Invest small":
        return "Wait", "", f"Lowered to Wait: fails {named}."
    return call, hold, None


# ---------------------------------------------------------------- up to 6 months
# Re-tested 25 Dec 2026 on the index members as they really were on each date (Nifty 100 + Midcap 150 from the
# marketcalls/india-index-pit-universe repo, MIT), every half-year 2016-2025, next 126 trading days: the top fifth beat the average
# member by 2.2% (1.8% after 0.5% costs and 20% short-term tax), ahead in 13 of 20 half-years; worst -8.2%, best +12.4%.
# The earlier test on today's members (+4.3%, 8 of 9 years) was flattered by leaving out shares that dropped out of the index.
# So it adds return, not safety. The chart rules, closeness to the 52-week high, bounces and calm shares did not hold up.

DAYS_6M = 126
TOP, NEAR = 0.80, 0.60
MIN_RANKED = 50
SHORT_COLOUR = {"Invest": "green", "Wait": "gray", "Don't invest": "red", "Not enough data": "gray"}


def short_decide(card: dict, universe: list[float], asof: str | None = None, today=None) -> Decision | None:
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
        reasons.append("Rising faster than 80% of large companies, but this is a smaller company (not in Nifty 200). The 6-month rule was "
                       "only tested on the largest 250 companies, so the edge is not proven for it: Wait.")
    elif rank >= TOP:
        call, hold = "Invest", "6 months"
        from datetime import date as _date, timedelta
        exit_ = (f"Review on {(today or _date.today()) + timedelta(days=182):%d %b %Y}. Don't sell on dips before then: since 2017 that "
                 "did not help (top-fifth shares already below their 50-day average did +19% over 6 months, the rest +17%).")
        reasons.append("From 2016 to 2025, shares in the top fifth like this did about 2% better than the average large or mid-sized share "
                       "over the next 6 months (under 2% after costs and tax), ahead in 13 of 20 half-years. A small, noisy edge: in a bad "
                       "half-year they trailed by up to 8%.")
    elif rank >= NEAR:
        call = "Wait"
        reasons.append(f"Strong, but not in the top fifth (needs to beat {TOP:.0%} of them): no proven edge for 6 months yet.")
    else:
        call = "Don't invest"
        reasons.append(f"Below the top {1 - NEAR:.0%}: shares lagging like this did no better than average over the next 6 months.")
    return {"call": call, "colour": SHORT_COLOUR[call], "hold": hold, "exit": exit_, "reasons": reasons, "rank": rank}


_universe: dict = {}
ASOF: dict = {}                 # index -> the newest price date its returns were worked out to
LAST_ERROR: dict = {}           # index -> why the comparison group could not be built, so the card can say so


def universe_returns(key: str = "nifty200", today: str | None = None) -> list[float]:
    """The last-6-month return of every share in the index with fresh stored prices. Kept for the day only when there are enough to
    rank against; [] when the stored prices are older than 10 days or the member list cannot be read (the call is then Not enough data)."""
    import sqlite3
    from contextlib import closing
    from datetime import date
    from stock_research import config, scanner
    today = today or date.today().isoformat()
    try:
        with closing(sqlite3.connect(config.DB_PATH)) as conn:       # kept per newest price date: new prices mean a new ranking
            newest = (conn.execute("SELECT MAX(date) FROM prices").fetchone()[0] or "")[:10]
        if (key, newest) in _universe:
            return _universe[(key, newest)]
        syms = [m["symbol"] for m in scanner.members(key)]
        out = []
        with closing(sqlite3.connect(config.DB_PATH)) as conn:
            if not newest or newest < _days_before(today, 10):
                return []
            for s in syms:
                rows = conn.execute("SELECT date, close FROM prices WHERE symbol=? ORDER BY date DESC LIMIT ?", (s, DAYS_6M + 1)).fetchall()
                if len(rows) == DAYS_6M + 1 and rows[0][0][:10] >= _days_before(newest, 10) and rows[-1][1]:
                    out.append(rows[0][1] / rows[-1][1] - 1)
    except Exception as exc:
        LAST_ERROR[key] = f"{type(exc).__name__}: {str(exc)[:80]}"
        return []
    LAST_ERROR.pop(key, None)
    if len(out) >= MIN_RANKED:
        _universe[(key, newest)] = out
        ASOF[key] = newest
    return out


def _days_before(day: str, n: int) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(day[:10]) - timedelta(days=n)).isoformat() if day else ""


# ---------------------------------------------------------------- one action, the scorecard, the ruler

ACTION_COLOUR = {"Buy now": "green", "Buy in parts over 3 months": "green", "Buy a little now": "green", "Buy a little, in parts": "green",
                 "Short-term buy only (up to 6 months)": "orange", "Wait": "gray", "Avoid": "red", "Not enough data": "gray"}


def three_decide(short: dict | None) -> Decision | None:
    """The 3-month call: the 6-month ranking held for 3 months. Not a signal of its own: ranking on the last 3 months showed no edge."""
    if not short:
        return None
    call = short["call"]
    reasons = ["Follows the 6-month ranking, held for 3 months. Tested 2016 to 2026 on the index members of the day: the top fifth did "
               "about 1% better than the average share over 3 months, ahead in 25 of 41 quarters, weaker than the 6-month call. "
               "Ranking on the last 3 months alone showed no edge, so this call never differs from the 6-month one."]
    return {"call": call, "colour": SHORT_COLOUR[call], "hold": "3 months" if call == "Invest" else "", "reasons": reasons,
            "rank": short.get("rank"), "exit": ""}


def action(short_call: str | None, long_call: str | None) -> dict:
    """One thing to do, from the calls: the long run decides whether, the 6 months (and the 3 months, which follows it) how fast.
    'says' puts all three in one plain sentence."""
    short_in = short_call == "Invest"
    if long_call == "Not enough data" or long_call is None:
        act = "Short-term buy only (up to 6 months)" if short_in else "Not enough data"
    elif long_call == "Don't invest":
        act = "Avoid"
    elif long_call == "Invest":
        act = "Buy now" if short_in else "Buy in parts over 3 months"
    elif long_call == "Invest small":
        act = "Buy a little now" if short_in else "Buy a little, in parts"
    else:
        act = "Short-term buy only (up to 6 months)" if short_in else "Wait"
    return {"action": act, "colour": ACTION_COLOUR[act], "says": _says(short_in, long_call)}


def _says(short_in: bool, long_call: str | None) -> str:
    if long_call == "Invest":
        return ("Good for 3 months, 6 months and the long run" if short_in else
                "Good for the long run; no edge for the next 3 or 6 months, so spread the buying")
    if long_call == "Invest small":
        return ("Good for 3 and 6 months; only a small part for the long run" if short_in else
                "A small part for the long run; no edge for the next 3 or 6 months")
    if long_call == "Don't invest":
        return "Avoid: rising now, but the long run says don't invest" if short_in else "Avoid: not for 3 months, 6 months or the long run"
    if long_call in (None, "Not enough data"):
        return ("Only a short trade: rising now (3 to 6 months); not enough data for the long run" if short_in else
                "Not enough data for the long run; no edge for the next 3 or 6 months")
    return ("Only a short trade: rising now (3 to 6 months), but no case for the long run" if short_in else
            "Nothing to do now: no edge for 3 months, 6 months or the long run")


def _pct(x):
    return f"{x:.0%}"


def _growth_note(implied: float, seen: float) -> str:
    """What the price needs against how fast the company grew, and when the worth counts less than that."""
    from stock_research.valuation import MAX_GROWTH
    note = f"the price needs {_pct(implied)} growth a year for 10 years; it grew {'only ' if seen < implied else ''}{_pct(seen)} a year"
    if seen > MAX_GROWTH:
        note += f", but the worth counts at most {_pct(MAX_GROWTH)} because growth that fast rarely lasts"
    return note


def scorecard(card: dict) -> list[dict]:
    """The reasons as rows: what was measured, its value, a mark (✅ good · ⚠️ watch · ❌ bad) and what good looks like."""
    m, rows = card.get("metrics") or {}, []
    add = lambda label, value, mark, note: rows.append({"label": label, "value": value, "mark": mark, "note": note})
    score = (card.get("quality") or {}).get("score")
    if score is not None:
        add("Business health", f"{score:.0f}/100", "✅" if score >= STRONG else "⚠️" if score >= AVERAGE else "❌", "65+ is strong, under 45 weak")
    if (g := m.get("profit_cagr_all")) is not None:
        add("Profit growth", f"{_pct(g)} a year", "✅" if g >= 0.12 else "⚠️" if g >= 0 else "❌", "12%+ a year is good")
    if (roe := m.get("roe")) is not None:
        add("Return on equity", _pct(roe), "✅" if roe >= 0.15 else "⚠️" if roe >= 0.10 else "❌", "15%+ is good")
    if (de := m.get("debt_equity")) is not None and not _lender(card):
        add("Debt", f"{de:.1f}× its equity", "✅" if de < 0.5 else "⚠️" if de < 1 else "❌", "under 1× is safe")
    v = card.get("value") or {}
    if v.get("ok") and v.get("margin") is not None:
        price, base = v["price"], v["cases"]["base"]
        price_call = _price(v)[0]                        # the same reading the decision uses
        mark = {"cheap": "✅", "fair": "⚠️", "expensive": "❌"}.get(price_call, "⚠️")
        seen, implied = (v.get("inputs") or {}).get("growth_seen"), v.get("implied_growth")
        note = ("too good to trust: left out of the decision" if price_call is None else
                _growth_note(implied, seen) if implied is not None and seen is not None else "worth 20%+ above price is cheap")
        add("Price vs worth", f"{_rs(price)} vs {_rs(base)}", mark, note)
    if (r6 := card.get("return_6m")) is not None:
        rank = (card.get("short") or {}).get("rank")
        add("Last 6 months", f"{'Up' if r6 >= 0 else 'Down'} {abs(r6):.0%}",
            "✅" if rank is not None and rank >= TOP else "❌" if rank is not None and rank < 0.3 else "⚠️",
            f"better than {rank:.0%} of Nifty 200" if rank is not None else "not ranked")
    return rows


def ruler(v: dict | None, width: int = 17) -> str:
    """One text line placing the price in the worth range: bad case · likely · good case."""
    if not v or not v.get("ok") or v.get("price") is None:
        return ""
    lo, mid, hi, price = v["cases"]["bear"], v["cases"]["base"], v["cases"]["bull"], v["price"]
    bar = ["━"] * width
    bar[round((mid - lo) / (hi - lo) * (width - 1)) if hi > lo else width // 2] = "●"
    where = "▶ above the range" if price > hi else "◀ below the range" if price < lo else "inside the range"
    return f"worth {_rs(lo)} {''.join(bar)} {_rs(hi)}   price {_rs(price)} {where}   (bad case · likely ● {_rs(mid)} · good case)"


# ---------------------------------------------------------------- mutual funds and government schemes

RANK_PREDICTS = {"Short Duration Debt", "Corporate Bond"}     # only where the replayed ranking held up year after year
FUND_HOLD = {"Small Cap": "7+ years", "Aggressive Hybrid": "3-5 years", "Balanced Advantage": "3-5 years",
             "Short Duration Debt": "1-3 years", "Corporate Bond": "3+ years"}


def fund_decide(f: dict) -> Decision:
    """Invest or not in a mutual fund, from its place in its category (fund_rank: SIP return, Sortino, worst fall, consistency)."""
    def out(call, reasons, hold=""):
        return {"call": call, "colour": COLOUR[call], "hold": hold, "timing": None, "reasons": reasons, "business": None, "price": None}
    if not f.get("direct"):
        return out("Don't invest", ["This is the Regular plan: its yearly fee includes a distributor's commission (often 0.5-1% a year). "
                                    "Buy the same fund's Direct plan instead: same holdings, lower fee."])
    rk = f.get("rank")
    if not rk or not rk.get("rank"):
        return out("Not enough data", ["Its category is not one the app ranks (it ranks 11 main equity, hybrid and debt categories), "
                                       "so it cannot be compared with its peers."])
    if (f.get("returns") or {}).get("3 years") is None:
        return out("Wait", ["Less than 3 years of returns: too new to judge against its category."])
    share = rk["rank"] / rk["count"]
    place = f"Ranked {rk['rank']} of {rk['count']} {rk['category']} funds (score {rk['score']:.0f}/100: SIP return, steadiness, worst fall)."
    hold = FUND_HOLD.get(rk["category"], "5+ years")
    if rk["category"] == "Nifty 50 Index":
        return out("Invest", [place, "An index fund: the market's return at the lowest cost, with no manager to pick."], hold)
    if rk["category"] not in RANK_PREDICTS:              # equity and hybrid: tested, past rank did not predict the next year
        return out("Invest small", [place, "Past rank is shown but not used: replaying this ranking from 2019 to 2025, the top quarter beat "
                                           "the bottom half only 55% of the time the next year. A Nifty 50 index fund costs less and did as "
                                           "well on average, so an active fund gets a small part."], hold)
    if share <= 0.25:
        return out("Invest", [place, "In the top quarter of its category (for debt funds the ranking held up: the top quarter beat the "
                                     "bottom half in 6 of 7 years, by a small margin)."], hold)
    if share <= 0.50:
        return out("Invest small", [place, "In the second quarter: decent, but better funds exist in its category."], hold)
    return out("Don't invest", [place, f"In the bottom half: {rk['best']['name']} ranks first in the same category."])


def scheme_decide(s, slab: float, gsec: float | None) -> Decision:
    """Invest or wait in a government savings scheme: its return after your tax against the 10-year government bond's."""
    tax = slab / 100 * 1.04
    after = s.rate * (1 if s.tax_free else 1 - tax)
    reasons = [f"Pays {s.rate:g}% a year" + (", tax-free" if s.tax_free else f": {after:.2f}% after your {slab:g}% tax") + "."]
    if s.key == "scss":
        reasons.append("Only for those aged 60 or over (55 for some retired employees).")
    if s.key == "ssy":
        reasons.append("Only in the name of a daughter under 10.")
    hold = f"{s.years:g} years"
    if s.key == "posa":                                 # a place for cash you may need any day, not an investment
        reasons += ["No lock: you can take the money out any time.",
                    "A savings account for money you may need any day: for investing, the other schemes and a government bond pay more."]
        return {"call": "Wait", "colour": COLOUR["Wait"], "hold": "", "timing": None, "reasons": reasons, "business": None, "price": None}
    if gsec is None:
        call = "Invest"
        reasons.append("The government bond's yield could not be read, so it was not compared.")
    else:
        g_after = gsec * 100 * (1 - tax)
        call = "Invest" if after >= g_after else "Wait"
        reasons.append(f"The 10-year government bond pays {gsec * 100:.2f}% ({g_after:.2f}% after tax): this scheme pays "
                       + ("more, with the government's guarantee." if call == "Invest" else "less, so a government bond or a debt fund keeps more for you."))
    lock = s.years if getattr(s, "lock_years", None) is None else s.lock_years
    reasons.append(f"Money is locked for {lock:g} years" + (" (early exit allowed with a charge)" if s.key in ("scss", "mis", "td5", "ppf") else "") + "."
                   if lock else "No lock: you can take the money out any time.")
    return {"call": call, "colour": COLOUR[call], "hold": hold if call == "Invest" else "", "timing": None, "reasons": reasons,
            "business": None, "price": None}


# ---------------------------------------------------------------- ETFs and REITs / InvITs

MIN_TURNOVER = 1e7                     # ₹1 crore traded a day: below this there may be no fair price to buy or sell at
ETF_TYPES = [   # (type, pattern on the name), checked in this order: a sector ETF's name usually also says 'Nifty'
    ("gold", re.compile(r"\bgold", re.I)),
    ("silver", re.compile(r"\bsilver", re.I)),
    ("international", re.compile(r"nasdaq|s&p|hang ?seng|nyse|\bus\b|global|international|world|fang|china|japan", re.I)),
    ("debt", re.compile(r"\bgilt|bharat bond|liquid|g-?sec|sdl|bond|treasury|money market|overnight|1d rate", re.I)),
    ("sector", re.compile(r"\bit\b|bank|pharma|psu|infra|auto|fmcg|energy|consum|realty|metal|media|health|financial|cpse|bharat 22|"
                          r"momentum|quality|alpha|value|dividend|low vol|esg|digital|manufactur|defen[cs]e|tourism|capital market|"
                          r"commodit|services|innovation|ev\b|rail", re.I)),
    ("broad", re.compile(r"nifty|sensex|midcap|smallcap|next ?50|bees", re.I)),
]
ETF_RULES = {   # type: (call, hold, what the reason says)
    "broad": ("Invest", "5+ years", "A broad index fund: hundreds of companies at a very low fee, the simplest long-term core."),
    "gold": ("Invest", "3+ years", "Gold tends to hold up when shares fall: a diversifier, not a growth engine."),
    "silver": ("Invest small", "3+ years", "Silver swings much more than gold (falls of 30-40% happen): only a small part."),
    "debt": ("Invest", "to maturity, or 1-3 years", "A basket of government or top-rated bonds: steady, taxed like interest at your slab."),
    "international": ("Invest small", "5+ years", "Spreads money outside India, but adds currency swings, and overseas fund limits can "
                                                  "make these trade above their real value."),
}


def etf_type(name: str, kind: str) -> str:
    if kind == "bond_fund":
        return "debt"
    return next((t for t, rx in ETF_TYPES if rx.search(name or "")), "broad")


MAX_PREMIUM = 0.03                     # paying more than 3% above what an ETF holds is paying for nothing


def etf_decide(card: dict, universe: list[float]) -> Decision:
    """Invest or not in an ETF, from what it holds (its name and the index it tracks), whether it trades enough to buy and sell at a
    fair price, and whether its price is far above the value of what it holds."""
    nav = card.get("etf") or {}
    t = etf_type(f"{card.get('name', '')} {nav.get('underlying', '')}", card.get("kind", "etf"))
    def out(call, hold, reasons):
        return {"call": call, "colour": COLOUR[call], "hold": hold, "timing": None, "reasons": reasons, "business": None, "price": None,
                "type": t}
    turnover = card.get("turnover")
    if turnover is not None and turnover < MIN_TURNOVER:
        return out("Don't invest", "", [f"Only about ₹{turnover / 1e7:.1f} crore trades a day: you may not get a fair price when you buy "
                                        "or sell. A bigger ETF on the same index is better."])
    if nav.get("premium") is not None and nav["premium"] > MAX_PREMIUM:
        return out("Wait", "", [f"It trades at ₹{nav['price']:,.2f}, {nav['premium']:.0%} above the value of what it holds (₹{nav['nav']:,.2f} a "
                                "unit): you would pay for more than you get. Wait until the gap closes, or buy the matching index fund."])
    if t == "sector":
        ret = card.get("return_6m")
        if ret is not None and len(universe) >= MIN_RANKED and sum(r < ret for r in universe) / len(universe) >= TOP:
            rank = sum(r < ret for r in universe) / len(universe)
            return out("Invest small", "6 months", [f"A sector or theme ETF, up {ret:.0%} in 6 months: better than {rank:.0%} of Nifty 200 "
                                                    "shares (the top fifth: better than 80%), which did better over the next 6 months since 2017.",
                                                    "Sector bets swing hard: a small part, for 6 months."])
        return out("Wait", "", ["A sector or theme ETF: one bet on one part of the market. Only worth a short buy when its last 6 months "
                                "beat 80% of Nifty 200 shares" + (f"; it is {'up' if ret >= 0 else 'down'} {abs(ret):.0%}." if ret is not None else ".")])
    call, hold, why = ETF_RULES[t]
    return out(call, hold, [why] + ([f"About ₹{turnover / 1e7:,.0f} crore trades a day: easy to buy and sell."] if turnover else []))


def reit_decide(card: dict, gsec: float | None) -> Decision:
    """Invest or not in a REIT or InvIT: its payout against the government bond, whether its cash covers the payout, and its debt."""
    m, score = card.get("metrics") or {}, (card.get("quality") or {}).get("score")
    # payouts against operating cash, not cash after building new properties: REITs fund construction with loans
    y, paid, debt = m.get("distribution_yield"), m.get("distribution_payout_of_ocf"), m.get("net_debt_to_assets")
    def out(call, reasons, hold=""):
        return {"call": call, "colour": COLOUR[call], "hold": hold, "timing": None, "reasons": reasons, "business": None, "price": None,
                "type": "reit"}
    if y is None:
        return out("Not enough data", ["Its payouts could not be read, so its yield cannot be judged."])
    reasons = [f"Pays out about {y:.1%} of its price a year" + (f"; the government bond pays {gsec:.2%}." if gsec else ".")]
    if paid is not None and paid > 1:
        return out("Don't invest", reasons + [f"It pays out {paid:.0%} of the cash its properties bring in: more than it earns, so the "
                                              "payout is not sustainable."])
    if debt is not None and debt > 0.49:
        return out("Don't invest", reasons + [f"Debt is {debt:.0%} of its assets, above SEBI's 49% limit for REITs."])
    if paid is not None:
        reasons.append(f"It pays out {paid:.0%} of the cash its properties bring in: covered.")
    if gsec and y < gsec:
        return out("Wait", reasons + ["A government bond pays more, with less risk."])
    strong = score is not None and score >= STRONG and (gsec is None or y >= gsec + 0.01)
    reasons.append(f"Health {score:.0f}/100 for a property trust." if score is not None else "Its health score is not known.")
    return out("Invest" if strong else "Invest small", reasons + ([] if strong else ["Not strong enough on both health (65+) and yield "
                                                                                  "(1 point above the bond) for more than a small part."]),
               "5+ years")
