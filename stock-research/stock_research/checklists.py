"""Investor checklists: a share scored the way three famous investors judged one, as fixed Python rules on the stored numbers.

Each rule passes, fails, or is 'n/a' when the number is missing or does not apply (debt and margin rules for banks and other lenders).
They are adapted to Indian markets where noted. A checklist is a second opinion next to the health score, not a verdict.

  Graham (The Intelligent Investor, the 'defensive investor'): cheap on profit and on book value, little debt, profit every year,
    steady dividends, some growth. Strict: few large Indian shares pass all of it.
  Lynch (One Up on Wall Street): growth at a fair price (P/E no higher than the growth rate), growth in the 10-25% 'fast grower'
    range, low debt, not yet owned heavily by institutions.
  Buffett (letters to shareholders, as usually summarised): high return on equity, little debt, wide and steady margins, growing
    profit, profit that turns into cash, and a sensible price.
"""

from stock_research import fundamentals

LENDER_KINDS = ("bank",)


def _rule(name: str, value, ok, shown: str) -> dict:
    return {"rule": name, "value": value, "pass": ok, "shown": shown}


NOT_KNOWN, LENDER = "not known", "does not apply to banks and lenders"


def _pct(x):
    return NOT_KNOWN if x is None else f"{x:.0%}"


def _times(x):
    return NOT_KNOWN if x is None else f"it is {x:.0f} times" if x >= 10 else f"it is {f'{x:.1f}'.removesuffix('.0')} times"


def _debt(de, lender):
    return LENDER if lender else NOT_KNOWN if de is None else f"borrowing is {de:.2f} times its own money"


def _growth(g):
    return NOT_KNOWN if g is None else f"{g:.0%} a year"


def graham(m: dict, profits: list[float], dividend_years: int, lender: bool) -> list[dict]:
    pe, pb, de, g = m.get("pe"), m.get("pb"), m.get("debt_equity"), m.get("eps_cagr_all")
    both = None if pe is None or pb is None else pe * pb
    return [
        _rule("Price under 15 times a year's profit", pe, None if pe is None else 0 < pe <= 15, _times(pe)),
        _rule("Cheap on both profit and assets (price-to-profit × price-to-assets under 22.5)", both,
              None if both is None else 0 < both <= 22.5, NOT_KNOWN if both is None else f"it is {both:,.0f}"),
        _rule("Borrowing under half its own money", de, None if lender or de is None else de <= 0.5, _debt(de, lender)),
        _rule("Made a profit in every year shown", len(profits), None if not profits else all(p > 0 for p in profits),
              f"{sum(p > 0 for p in profits)} of {len(profits)} years" if profits else NOT_KNOWN),
        _rule("Paid a dividend in each of the last 5 years", dividend_years, dividend_years >= 5, f"{dividend_years} of 5 years"),
        _rule("Profit per share growing 3%+ a year", g, None if g is None else g >= 0.03, _growth(g)),
    ]


def lynch(m: dict, institutions: float | None, lender: bool) -> list[dict]:
    pe, g, de = m.get("pe"), m.get("eps_cagr_all"), m.get("debt_equity")
    peg = pe / (g * 100) if pe and g and g > 0 else None
    return [
        _rule("Price fair for its growth (price-to-profit no higher than its growth rate)", peg,
              None if pe is None or g is None else (peg is not None and peg <= 1),
              f"{peg:.2f} times what its growth justifies" if peg is not None else ("profit is not growing" if g is not None and g <= 0 else NOT_KNOWN)),
        _rule("Profit growing 10-25% a year: fast, but not too fast to last", g, None if g is None else 0.10 <= g <= 0.25, _growth(g)),
        _rule("Borrowing under a third of its own money", de, None if lender or de is None else de <= 0.33, _debt(de, lender)),
        _rule("Big investors (funds, insurers) own under 60%: room for more buyers", institutions,
              None if institutions is None else institutions < 0.60, NOT_KNOWN if institutions is None else f"they own {institutions:.0%}"),
    ]


def buffett(m: dict, value: dict | None, lender: bool) -> list[dict]:
    roe, de, om, omc = m.get("roe"), m.get("debt_equity"), m.get("operating_margin"), m.get("operating_margin_change_2y")
    pg, fcf = m.get("profit_cagr_all"), m.get("fcf_conversion")
    from stock_research import valuation
    sensible = valuation.is_fair(value, margin_floor=-0.25)
    margin = (LENDER if lender else NOT_KNOWN if om is None else
              f"keeps {om * 100:.0f} paise of each ₹1 of sales" + ("" if omc is None else
              f", {'down' if omc < 0 else 'up'} {abs(omc) * 100:.1f} paise in 2 years"))
    cash = (LENDER if lender else NOT_KNOWN if fcf is None else
            f"{fcf:.0%}: more cash went out than came in" if fcf < 0 else f"{fcf:.0%} of its profit")
    return [
        _rule("Earns 15%+ a year on its own money (return on equity)", roe, None if roe is None else roe >= 0.15, _pct(roe)),
        _rule("Borrowing under half its own money", de, None if lender or de is None else de <= 0.5, _debt(de, lender)),
        _rule("Keeps 15+ paise of each ₹1 of sales as operating profit, and that is not shrinking", om,
              None if lender or om is None else om >= 0.15 and (omc is None or omc >= -0.02), margin),
        _rule("Profit growing", pg, None if pg is None else pg > 0, _growth(pg)),
        _rule("Turns 80%+ of its profit into cash", fcf, None if lender or fcf is None else fcf >= 0.8, cash),
        _rule("Priced sensibly against its worth", None, sensible,
              "worth not worked out" if sensible is None else ("yes" if sensible else "the price is well above its worth")),
    ]


def run(symbol: str, kind: str = "stock", value: dict | None = None) -> dict | None:
    """{'graham'|'lynch'|'buffett': {'rules', 'passed', 'out_of'}} for one share, or None without stored numbers."""
    if kind in ("reit", "etf", "bond_fund", "index"):        # trusts and funds: these company checklists do not apply
        return None
    rows = fundamentals.load_metrics(symbol)
    if not rows:
        return None
    m = {r["metric"]: r["value"] for r in rows}
    info = fundamentals.load_info(symbol)
    from stock_research import valuation
    lender = kind in LENDER_KINDS or bool(valuation.LENDER_WORDS.search(" ".join(
        x for x in (info.get("sector"), info.get("industry"), valuation._nse_industry(symbol)) if x)))
    inc = fundamentals.load_statement(symbol, "income")
    profits = [float(x) for x in fundamentals.series(inc, "Net Income Common Stockholders", "Net Income")]
    divs = fundamentals.load_dividends(symbol)
    years = {d.year for d in divs.index} if len(divs) else set()
    last = max(years) if years else 0
    dividend_years = sum(1 for y in range(last - 4, last + 1) if y in years) if years else 0
    out = {"graham": graham(m, profits, dividend_years, lender), "lynch": lynch(m, info.get("heldPercentInstitutions"), lender),
           "buffett": buffett(m, value, lender)}
    return {k: {"rules": v, "passed": sum(r["pass"] is True for r in v), "out_of": sum(r["pass"] is not None for r in v)} for k, v in out.items()}


NAMES = {"graham": "Graham", "lynch": "Lynch", "buffett": "Buffett"}


def checklist_lines(c: dict | None) -> list[str]:
    """The checklists as fact lines for the chat model."""
    if not c:
        return []
    out = []
    for k, r in c.items():
        passed = [x["rule"] for x in r["rules"] if x["pass"] is True]
        failed = [f"{x['rule']} ({x['shown']})" for x in r["rules"] if x["pass"] is False]
        out.append(f"{NAMES[k]} checklist (Python rules): passes {r['passed']} of {r['out_of']}"
                   + (f"; fails: {'; '.join(failed)}" if failed else "") + (f"; passes: {'; '.join(passed)}" if passed else "") + ".")
    return out
