import pandas as pd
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
LENDER_WORDS = re.compile(r"bank|credit services|capital markets|insurance|asset management|mortgage|financial", re.I)   # any financial firm
LENDING = re.compile(r"bank|credit|mortgage|insurance|financ|housing|lending|leasing", re.I)      # balance-sheet businesses: valued on P/B
ASSET_LIGHT = re.compile(r"asset management|capital markets|exchange|financial data|depositor|registrar|broking|amc\b", re.I)

# ---- Lenders (banks, NBFCs, insurers): fair P/B = (ROE - growth) / (cost of equity - growth), the 'justified P/B' (a Gordon growth
# model on book value). Growth is long-run growth: the business's own profit growth, kept between 4% and 10% and below 60% of its ROE
# (a lender can only grow as fast as the profit it keeps). Reverse: the ROE today's price assumes = growth + P/B x (cost - growth).
BANK_COST = 0.13                       # yearly return an investor should want from an Indian lender (a bit above 12% for operating firms)
BANK_CASES = {"bear": (0.85, 0.14), "base": (1.0, BANK_COST), "bull": (1.10, 0.12)}       # ROE multiple, cost of equity
MIN_PB = 0.3
CYCLICAL_GROWTH = 0.08                 # a cyclical's past growth is mostly the cycle: at most this a year is carried forward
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


def inputs(symbol: str, cyclical: bool = False) -> dict | None:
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
    n = len(fcf) if cyclical else 3                     # a cyclical: every year it has (mid-cycle), so one peak year cannot set its worth
    avg_fcf = sum(_last(fcf, n)) / len(_last(fcf, n)) if len(fcf) else 0.0
    avg_profit = sum(_last(profit, max(n, 1))) / len(_last(profit, max(n, 1))) if len(profit) else 0.0
    span = f" averaged over all {len(fcf)} years (a cyclical business: mid-cycle, not its peak)" if cyclical else ""
    basis, start = (f"free cash flow{span}", avg_fcf) if avg_fcf > 0 else (f"80% of profit{span}", 0.8 * avg_profit)
    if start <= 0:
        return {"ok": False, "why": "Its cash flow and profit over the last 3 years are not positive, so a cash-flow value cannot be worked out."}
    hist = fundamentals.cagr(profit) if len(profit) >= 3 else None          # profit growth: steadier than a few years of free cash flow
    if hist is None and len(fcf) >= 3:
        hist = fundamentals.cagr(fcf)
    growth_seen = hist
    growth = min(MAX_GROWTH, max(MIN_GROWTH, hist if hist is not None else 0.08))
    if cyclical:
        growth = min(growth, CYCLICAL_GROWTH)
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


def _nse_name(symbol: str) -> str:
    from contextlib import closing
    from stock_research import storage
    try:
        with closing(storage.connect()) as conn:
            row = conn.execute("SELECT name FROM index_members WHERE symbol=? LIMIT 1", (symbol,)).fetchone()
        return row[0] if row else ""
    except Exception:
        return ""


def financial_kind(symbol: str, info: dict | None = None) -> str | None:
    """'lender' (banks, NBFCs, insurers: valued on P/B), 'asset_light' (exchanges, fund houses: little debt, valued on cash flow like
    any company), or None for a non-financial company. Yahoo's industry first; NSE's own name and industry when Yahoo has none."""
    info = info if info is not None else fundamentals.load_info(symbol)
    yahoo = " ".join(x for x in (info.get("sector"), info.get("industry")) if x)
    words = " ".join(x for x in (yahoo, _nse_industry(symbol), _nse_name(symbol)) if x)
    if not LENDER_WORDS.search(words):
        return None
    if ASSET_LIGHT.search(info.get("industry") or "") or (not info.get("industry") and ASSET_LIGHT.search(_nse_name(symbol))):
        return "asset_light"
    if LENDING.search(info.get("industry") or "") or LENDING.search(_nse_name(symbol)):
        return "lender"
    return "asset_light" if (fundamentals.load_info(symbol).get("debtToEquity") or 0) < 1 else "lender"


def lender_value(symbol: str, price: float) -> dict:
    """Fair value of a bank, NBFC or insurer from its ROE and book value (see BANK_* above)."""
    m = {r["metric"]: r["value"] for r in fundamentals.load_metrics(symbol)}
    info = fundamentals.load_info(symbol)
    pb = m.get("pb") or info.get("priceToBook")
    roes = [x for x in (m.get("roe"), info.get("returnOnEquity")) if x is not None]
    if not pb or not roes:
        return {"ok": False, "why": "Price to book or return on equity is missing, so a lender's fair value cannot be worked out."}
    roe, roe_basis, warning = sum(roes) / len(roes), "this year", None
    inc, bal = fundamentals.load_statement(symbol, "income"), fundamentals.load_statement(symbol, "balance")
    profit, equity = fundamentals.series(inc, "Net Income Common Stockholders", "Net Income"), fundamentals.series(bal, "Stockholders Equity", "Common Stock Equity")
    if len(profit) and len(equity):
        both = pd.concat([profit, equity], axis=1, join="inner").tail(5)      # each year's profit with that same year's equity
        yearly = [p / e for p, e in both.itertuples(index=False) if e and e > 0]
        if len(yearly) >= 3:                            # a lender's average return over up to 5 years: one good year cannot set its worth
            roe, roe_basis = sum(yearly) / len(yearly), f"average of the last {len(yearly)} years"
        eq = both.iloc[:, 1]
        if len(eq) >= 2 and (eq / eq.shift(1)).max() > 2:   # a merger or a data break: the free figures can misstate equity after it
            warning = ("Its equity more than doubled in one year (a merger, or a break in the free data), so the return on equity "
                       f"shown ({roe:.0%}) may be understated. Check it in the company's annual report and type it in if it differs.")
    typed = fundamentals.load_manual(fundamentals.MANUAL_CSV).get(symbol, {}).get("roe")
    if typed:                                           # a figure you typed in (with its source) wins over the free data
        roe, roe_basis, warning = typed[0], f"typed in: {typed[2]}, {typed[1]}", None
    seen = m.get("profit_cagr_all")
    g = min(max(seen if seen is not None else 0.08, 0.04), 0.10, 0.6 * roe)
    book = price / pb
    cases = {name: max(MIN_PB, (roe * mult - g) / (cost - g)) * book for name, (mult, cost) in BANK_CASES.items()}
    implied_roe = g + pb * (BANK_COST - g)
    margin = cases["base"] / price - 1
    verdict = ("below its fair value: a margin of safety" if margin >= CHEAP else
               "above its fair value: the price asks for a higher return on equity than it earns" if margin <= DEAR else "around its fair value")
    return {"ok": True, "method": "pb", "cases": cases, "price": price, "margin": margin, "verdict": verdict, "implied_growth": None,
            "implied_roe": implied_roe, "inputs": {"roe": roe, "roe_basis": roe_basis, "growth": g, "growth_seen": seen, "pb": pb, "book": book,
                                                   "years_of_data": int(m.get("history_years") or 0) + 1}} | ({"warning": warning} if warning else {})


def stretch(v: dict | None) -> tuple[float, str] | None:
    """How far the price runs ahead of the business, for either method: (gap, what) where gap is implied minus actual growth (cash-flow
    method) or implied minus actual ROE (lenders). None when it cannot be said."""
    if not v or not v.get("ok"):
        return None
    if v.get("method") == "pb":
        return v["implied_roe"] - v["inputs"]["roe"], "roe"
    seen, implied = v["inputs"].get("growth_seen"), v.get("implied_growth")
    return (implied - seen, "growth") if implied is not None and seen is not None else None


FAIR_GAP = {"growth": 0.05, "roe": 0.03}        # the price may assume this much more than shown and still count as fair
STRETCHED_GAP = {"growth": 0.10, "roe": 0.05}   # beyond this the price is stretched (a point against long holds)


def is_fair(v: dict | None, margin_floor: float = DEAR) -> bool | None:
    """The scanner's fair-price test: near or above fair value, or the price assumes little more than the business has shown."""
    if not v or not v.get("ok"):
        return None
    st_ = stretch(v)
    return v["margin"] >= margin_floor or (st_ is not None and st_[0] <= FAIR_GAP[st_[1]])


def is_stretched(v: dict | None) -> bool:
    st_ = stretch(v)
    return st_ is not None and st_[0] > STRETCHED_GAP[st_[1]]


GRID_DISCOUNTS = (0.11, DISCOUNT, 0.13)


def sensitivity(x: dict | None) -> dict | None:
    """What moves the worth: value per share at the bear, base and bull growth (rows) and 11%, 12%, 13% discount (columns)."""
    if not x or not x.get("ok"):
        return None
    growths = [round(min(MAX_GROWTH * 1.3, x["growth"] * m), 4) for m, _ in (CASES["bear"], CASES["base"], CASES["bull"])]
    values = [[max(0.0, (project(x["start"], g, d) + x["cash"] - x["debt"]) / x["shares"]) for d in GRID_DISCOUNTS] for g in growths]
    return {"growths": growths, "discounts": list(GRID_DISCOUNTS), "values": values}


def fair_value(symbol: str, price: float, kind: str = "operating", cyclical: bool = False) -> dict | None:
    """{'cases': {bear, base, bull per share}, 'price', 'margin', 'verdict', 'implied_growth', 'inputs', 'notes'}, or None/'ok': False."""
    fin = financial_kind(symbol) if kind in ("stock", "bank", "operating") else None
    info = fundamentals.load_info(symbol)
    if re.search(r"insurance", info.get("industry") or "", re.I) or re.search(r"\b(life|insurance|assurance)\b", _nse_name(symbol), re.I):
        return {"ok": False, "why": "Insurers are valued on embedded value (what the policies already sold will earn), which free data does not "
                                    "publish; book value and cash flow both understate them, so no fair value is shown."}
    if kind == "bank" or fin == "lender":                # banks, NBFCs, insurers: their borrowing is their business, so P/B vs ROE
        return lender_value(symbol, price)
    if kind in ("reit", "etf", "bond_fund", "index"):
        return {"ok": False, "why": {"reit": "REITs and InvITs are valued on what they pay out: see the yield in the card."}.get(kind, "Not a company: no cash-flow value.")}
    x = inputs(symbol, cyclical)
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
    return {"ok": True, "cases": cases, "price": price, "margin": margin, "verdict": verdict, "implied_growth": implied, "inputs": x,
            "sensitivity": sensitivity(x)}


def value_lines(v: dict | None, name: str = "") -> list[str]:
    """The valuation as fact lines for the chat model."""
    if not v:
        return []
    if not v.get("ok"):
        return [f"Fair value: not worked out. {v.get('why', '')}"]
    if v.get("method") == "pb":
        x, c = v["inputs"], v["cases"]
        return [f"Fair value per share (lender: price to book value against return on equity, Python): bear ₹{c['bear']:,.0f}, base ₹{c['base']:,.0f}, "
                f"bull ₹{c['bull']:,.0f}; price ₹{v['price']:,.2f}, so the price is {v['verdict']} (base value {v['margin']:+.0%} from the price).",
                f"Lender value assumptions: return on equity {x['roe']:.1%}; long-run growth {x['growth']:.1%} a year; 13% cost of equity; book value "
                f"₹{x['book']:,.0f} a share; fair price to book = (ROE - growth) / (13% - growth).",
                f"Reverse: today's price to book of {x['pb']:.2f} assumes a return on equity of about {v['implied_roe']:.1%} for years; it earns {x['roe']:.1%}."]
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
