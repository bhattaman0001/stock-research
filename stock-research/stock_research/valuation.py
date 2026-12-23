"""Valuation: what a share is worth from the cash its business makes (a discounted cash flow, DCF), and what growth today's price
already assumes (a reverse DCF). Pure arithmetic on the stored statements; no model.

How it works:
  - Starting cash: free cash flow (operating cash flow minus capital spending), averaged over the last 3 years so one odd year does
    not swing the answer. If that is not positive, 80% of average profit is used instead, and the result is marked as rougher.
  - Growth: the business's own past growth (free cash flow, else profit), kept between 0% and 20% a year, for 10 years, fading in a
    straight line to 5% a year (roughly India's long-run nominal growth) by year 10, and 5% a year after that.
  - Discount rate: 12% a year (a 6.5% government bond plus about 5.5% for owning shares instead), the return an investor should want.
  - Three cases: bear (half the growth, 13% discount), base, bull (1.3x the growth, 11% discount). Value per share = (value of the
    cash flows + cash - debt) / shares.
  - Reverse DCF: the steady growth for 10 years that makes the base case equal today's price.
Banks and REITs are not valued this way: a lender's "free cash flow" is not meaningful, and REITs are valued on their payouts.

yfinance gives about 4-5 years of statements, so treat the range as a rough guide, not a precise number.
"""

import re

from stock_research import fundamentals

YEARS = 10
TERMINAL_GROWTH = 0.05
DISCOUNT = 0.12
MAX_GROWTH, MIN_GROWTH = 0.20, 0.0
CASES = {"bear": (0.5, 0.13), "base": (1.0, DISCOUNT), "bull": (1.3, 0.11)}     # growth multiple, discount rate
LENDER_WORDS = re.compile(r"bank|credit services|capital markets|insurance|asset management|mortgage|financial", re.I)
CHEAP, DEAR = 0.20, -0.15          # base value this far above / below the price: a margin of safety / priced above value


def project(start: float, growth: float, discount: float, years: int = YEARS, terminal: float = TERMINAL_GROWTH) -> float:
    """Present value of `years` of cash flows starting at `start`, growth fading from `growth` to `terminal`, plus the value after."""
    value, cash = 0.0, start
    for y in range(1, years + 1):
        g = growth + (terminal - growth) * (y - 1) / max(years - 1, 1)
        cash *= 1 + g
        value += cash / (1 + discount) ** y
    after = cash * (1 + terminal) / (discount - terminal)
    return value + after / (1 + discount) ** years


def implied_growth(target: float, start: float, discount: float = DISCOUNT) -> float | None:
    """The steady yearly growth for 10 years (then 5%) that makes the cash flows worth `target`, by bisection; None if outside -20%..60%."""
    def worth(g):
        return _steady(start, g, discount)
    lo, hi = -0.20, 0.60
    if not (worth(lo) <= target <= worth(hi)):
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if worth(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _steady(start: float, g: float, discount: float) -> float:
    value, cash = 0.0, start
    for y in range(1, YEARS + 1):
        cash *= 1 + g
        value += cash / (1 + discount) ** y
    return value + cash * (1 + TERMINAL_GROWTH) / (discount - TERMINAL_GROWTH) / (1 + discount) ** YEARS


def _last(s, n=1):
    return [float(x) for x in s.tail(n)] if len(s) else []


def inputs(symbol: str) -> dict | None:
    """What the DCF starts from, read from the stored statements. None when the basics are missing."""
    cf, inc, bal = (fundamentals.load_statement(symbol, k) for k in ("cashflow", "income", "balance"))
    if cf.empty and inc.empty:
        return None
    fcf = fundamentals.series(cf, "Free Cash Flow")
    if fcf.empty:
        ocf, capex = fundamentals.series(cf, "Operating Cash Flow"), fundamentals.series(cf, "Capital Expenditure")
        fcf = (ocf + capex).dropna() if len(ocf) and len(capex) else fcf          # capital spending is stored as a negative number
    profit = fundamentals.series(inc, "Net Income Common Stockholders", "Net Income")
    info = fundamentals.load_info(symbol)
    shares = info.get("sharesOutstanding") or (_last(fundamentals.series(bal, "Ordinary Shares Number")) or [None])[0]
    debt = (_last(fundamentals.series(bal, "Total Debt")) or [0.0])[0]
    cash = (_last(fundamentals.series(bal, "Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")) or [0.0])[0]
    if not shares:
        return None
    avg_fcf = sum(_last(fcf, 3)) / len(_last(fcf, 3)) if len(fcf) else 0.0
    avg_profit = sum(_last(profit, 3)) / len(_last(profit, 3)) if len(profit) else 0.0
    basis, start = ("free cash flow", avg_fcf) if avg_fcf > 0 else ("80% of profit", 0.8 * avg_profit)
    if start <= 0:
        return {"ok": False, "why": "Its cash flow and profit over the last 3 years are not positive, so a cash-flow value cannot be worked out."}
    hist = fundamentals.cagr(profit) if len(profit) >= 3 else None          # profit growth: steadier than a few years of free cash flow
    if hist is None and len(fcf) >= 3:
        hist = fundamentals.cagr(fcf)
    growth_seen = hist
    growth = min(MAX_GROWTH, max(MIN_GROWTH, hist if hist is not None else 0.08))
    return {"ok": True, "basis": basis, "start": start, "growth_seen": growth_seen, "growth": growth, "shares": float(shares),
            "debt": float(debt or 0), "cash": float(cash or 0), "years_of_data": int(max(len(fcf), len(profit)))}


def _nse_industry(symbol: str) -> str:
    """NSE's own industry for a share (from the index lists the scanner keeps), used when Yahoo has no sector for it."""
    from contextlib import closing
    from stock_research import storage
    try:
        with closing(storage.connect()) as conn:
            row = conn.execute("SELECT industry FROM index_members WHERE symbol=? LIMIT 1", (symbol,)).fetchone()
        return row[0] if row else ""
    except Exception:                                   # no index list downloaded yet
        return ""


def fair_value(symbol: str, price: float, kind: str = "operating") -> dict | None:
    """{'cases': {bear, base, bull per share}, 'price', 'margin', 'verdict', 'implied_growth', 'inputs', 'notes'}, or None/'ok': False."""
    info = fundamentals.load_info(symbol)
    industry = " ".join(x for x in (info.get("sector"), info.get("industry"), _nse_industry(symbol)) if x)
    if kind == "stock" and LENDER_WORDS.search(industry):
        kind = "bank"                                     # NBFCs, insurers, brokers: their 'debt' is the business, so DCF misleads
    if kind in ("bank", "reit", "etf", "bond_fund", "index"):
        return {"ok": False, "why": {"bank": "Banks, NBFCs and other financial companies are not valued on free cash flow (their borrowing is their business): use price to book value instead.",
                                     "reit": "REITs and InvITs are valued on what they pay out: see the yield in the card."}.get(kind, "Not a company: no cash-flow value.")}
    x = inputs(symbol)
    if not x or not x.get("ok"):
        return x
    cases = {}
    for name, (mult, disc) in CASES.items():
        g = min(MAX_GROWTH * 1.3, x["growth"] * mult)
        equity = project(x["start"], g, disc) + x["cash"] - x["debt"]
        cases[name] = max(0.0, equity / x["shares"])
    if cases["base"] <= 0:
        return {"ok": False, "why": f"At its past growth, the value of the cash it makes is smaller than its debt (₹{x['debt'] / 1e7:,.0f} crore), "
                                    "so a cash-flow value per share is not meaningful.", "inputs": x}
    margin = cases["base"] / price - 1 if price else None
    verdict = ("below its fair value: a margin of safety" if margin is not None and margin >= CHEAP else
               "above its fair value: the price asks for more growth than it has shown" if margin is not None and margin <= DEAR else
               "around its fair value")
    target_ev = price * x["shares"] - x["cash"] + x["debt"]
    implied = implied_growth(target_ev, x["start"])
    return {"ok": True, "cases": cases, "price": price, "margin": margin, "verdict": verdict, "implied_growth": implied, "inputs": x}


def value_lines(v: dict | None, name: str = "") -> list[str]:
    """The valuation as fact lines for the chat model."""
    if not v:
        return []
    if not v.get("ok"):
        return [f"Fair value (cash-flow method): not worked out. {v.get('why', '')}"]
    x, c = v["inputs"], v["cases"]
    seen = f"{x['growth_seen']:.1%} a year in the data" if x["growth_seen"] is not None else "no clear history, 8% assumed"
    out = [f"Fair value per share (discounted cash flow, Python): bear ₹{c['bear']:,.0f}, base ₹{c['base']:,.0f}, bull ₹{c['bull']:,.0f}; "
           f"price ₹{v['price']:,.2f}, so the price is {v['verdict']} (base value {v['margin']:+.0%} from the price).",
           f"Fair value assumptions: starts from {x['basis']} averaged over 3 years (₹{x['start'] / 1e7:,.0f} crore a year); growth {x['growth']:.1%} "
           f"a year ({seen}, kept between 0% and 20%) fading to 5% over 10 years; 12% discount rate; cash ₹{x['cash'] / 1e7:,.0f} crore, debt "
           f"₹{x['debt'] / 1e7:,.0f} crore; {x['years_of_data']} years of statements, so it is a rough guide."]
    if v["implied_growth"] is not None:
        gap = (f", against {x['growth_seen']:.1%} a year so far" if x["growth_seen"] is not None else "")
        out.append(f"Reverse DCF: today's price assumes the cash it makes grows about {v['implied_growth']:.1%} a year for 10 years{gap}.")
    return out
