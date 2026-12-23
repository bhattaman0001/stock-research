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


def _pct(x):
    return "n/a" if x is None else f"{x:.0%}"


def _num(x, nd=1):
    return "n/a" if x is None else f"{x:.{nd}f}"


def graham(m: dict, profits: list[float], dividend_years: int, lender: bool) -> list[dict]:
    pe, pb, de, g = m.get("pe"), m.get("pb"), m.get("debt_equity"), m.get("eps_cagr_all")
    return [
        _rule("P/E at most 15", pe, None if pe is None else 0 < pe <= 15, _num(pe)),
        _rule("P/E x P/B at most 22.5", None if pe is None or pb is None else pe * pb,
              None if pe is None or pb is None else 0 < pe * pb <= 22.5, _num(None if pe is None or pb is None else pe * pb)),
        _rule("Debt at most half of equity", de, None if lender or de is None else de <= 0.5, "n/a (lender)" if lender else _num(de, 2)),
        _rule("A profit in every year shown", len(profits), None if not profits else all(p > 0 for p in profits),
              f"{sum(p > 0 for p in profits)} of {len(profits)} years" if profits else "n/a"),
        _rule("Dividends in each of the last 5 years", dividend_years, dividend_years >= 5, f"{dividend_years} of 5 years"),
        _rule("Earnings per share growing 3%+ a year", g, None if g is None else g >= 0.03, _pct(g)),
    ]


def lynch(m: dict, institutions: float | None, lender: bool) -> list[dict]:
    pe, g, de = m.get("pe"), m.get("eps_cagr_all"), m.get("debt_equity")
    peg = pe / (g * 100) if pe and g and g > 0 else None
    return [
        _rule("P/E no higher than the growth rate (PEG at most 1)", peg, None if pe is None or g is None else (peg is not None and peg <= 1),
              _num(peg, 2) if peg is not None else ("not growing" if g is not None and g <= 0 else "n/a")),
        _rule("Earnings growing 10-25% a year", g, None if g is None else 0.10 <= g <= 0.25, _pct(g)),
        _rule("Debt at most a third of equity", de, None if lender or de is None else de <= 0.33, "n/a (lender)" if lender else _num(de, 2)),
        _rule("Institutions own under 60% (room for discovery)", institutions, None if institutions is None else institutions < 0.60, _pct(institutions)),
    ]


def buffett(m: dict, value: dict | None, lender: bool) -> list[dict]:
    roe, de, om, omc = m.get("roe"), m.get("debt_equity"), m.get("operating_margin"), m.get("operating_margin_change_2y")
    pg, fcf = m.get("profit_cagr_all"), m.get("fcf_conversion")
    sensible = None
    if value and value.get("ok"):
        seen, implied = value["inputs"].get("growth_seen"), value.get("implied_growth")
        sensible = value["margin"] >= -0.25 or (implied is not None and seen is not None and implied - seen <= 0.05)
    return [
        _rule("Return on equity 15%+", roe, None if roe is None else roe >= 0.15, _pct(roe)),
        _rule("Debt at most half of equity", de, None if lender or de is None else de <= 0.5, "n/a (lender)" if lender else _num(de, 2)),
        _rule("Operating margin 15%+ and not falling more than 2 points", om,
              None if lender or om is None else om >= 0.15 and (omc is None or omc >= -0.02),
              "n/a (lender)" if lender else f"{_pct(om)} ({'n/a' if omc is None else f'{omc * 100:+.1f} points in 2 years'})"),
        _rule("Profit growing", pg, None if pg is None else pg > 0, _pct(pg)),
        _rule("Profit turns into cash (80%+)", fcf, None if lender or fcf is None else fcf >= 0.8, "n/a (lender)" if lender else _pct(fcf)),
        _rule("A sensible price (fair value or growth the price assumes)", None, sensible,
              "n/a" if sensible is None else ("yes" if sensible else "stretched")),
    ]


def run(symbol: str, kind: str = "stock", value: dict | None = None) -> dict | None:
    """{'graham'|'lynch'|'buffett': {'rules', 'passed', 'out_of'}} for one share, or None without stored numbers."""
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
