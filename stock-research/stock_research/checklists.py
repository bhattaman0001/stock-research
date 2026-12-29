"""Investor checks: a share judged the way two famous investors would, as fixed Python rules on the stored numbers.

  Buffett (letters to shareholders, as usually summarised): two deal-breakers (return on equity 15%+; borrowing at most half its
    own money, skipped for lenders), then points out of 100: return on equity 25, wide steady margins 20, profit into cash 20,
    little debt 15, profit growing 10, a sensible price 10. Missing or not-applicable rules are left out and the points scaled to
    100. Pass = no deal-breaker failed and 70+ points; under 3 rules checked = not known.
  Coffee Can (Saurabh Mukherjea, built on Indian companies): sales growth 10%+ and return on equity 11%+ in every one of the last
    10 years, from NSE's yearly filings (annual_results). Return on equity stands in for the original return on capital (NSE's
    filings before 2018 carry no borrowings); the original's 15% is before tax, about 11% after 25% tax, so the bar is 11%. 5-9 years of data: the same test on those years, labelled; under 5: too new.
    Lenders: return on equity only. Sales growth is not checked for FY2017 and FY2018 (FY2017 filings count excise duty in
    sales and GST replaced it from July 2017) or for FY2021 (Covid: nearly every company grew under 10%; your choice after the
    past test, so a slow Covid year does not fail an otherwise steady company). Return on equity is checked every year.

Both feed the long-run verdict (verdict._investor_step).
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


BUFFETT_POINTS = (25, 15, 20, 10, 20, 10)       # in the order of the rules below: ROE, debt, margin, growth, cash, price
BUFFETT_PASS, MIN_RULES = 70, 3


def buffett(m: dict, value: dict | None, lender: bool) -> dict:
    roe, de, om, omc = m.get("roe"), m.get("debt_equity"), m.get("operating_margin"), m.get("operating_margin_change_2y")
    pg, fcf = m.get("profit_cagr_all"), m.get("fcf_conversion")
    from stock_research import valuation
    sensible = valuation.is_fair(value, margin_floor=-0.25)
    margin = (LENDER if lender else NOT_KNOWN if om is None else
              f"keeps {om * 100:.0f} paise of each ₹1 of sales" + ("" if omc is None else
              f", {'down' if omc < 0 else 'up'} {abs(omc) * 100:.1f} paise in 2 years"))
    cash = (LENDER if lender else NOT_KNOWN if fcf is None else
            f"{fcf:.0%}: more cash went out than came in" if fcf < 0 else f"{fcf:.0%} of its profit")
    rules = [
        _rule("Earns 15%+ a year on its own money (return on equity)", roe, None if roe is None else roe >= 0.15, _pct(roe)),
        _rule("Borrowing under half its own money", de, None if lender or de is None else de <= 0.5, _debt(de, lender)),
        _rule("Keeps 15+ paise of each ₹1 of sales as operating profit, and that is not shrinking", om,
              None if lender or om is None else om >= 0.15 and (omc is None or omc >= -0.02), margin),
        _rule("Profit growing", pg, None if pg is None else pg > 0, _growth(pg)),
        _rule("Turns 80%+ of its profit into cash", fcf, None if lender or fcf is None else fcf >= 0.8, cash),
        _rule("Priced sensibly against its worth", None, sensible,
              "worth not worked out" if sensible is None else ("yes" if sensible else "the price is well above its worth")),
    ]
    for r, pts in zip(rules, BUFFETT_POINTS):
        r["points"] = pts
    checked = [r for r in rules if r["pass"] is not None]
    got, of = sum(r["points"] for r in checked if r["pass"]), sum(r["points"] for r in checked)
    score = round(100 * got / of) if of else None
    breaker = ("return on equity under 15%" if rules[0]["pass"] is False else
               "borrowing more than half its own money" if rules[1]["pass"] is False else None)
    ok = None if len(checked) < MIN_RULES else breaker is None and score >= BUFFETT_PASS
    if breaker and len(checked) < MIN_RULES:
        ok = False
    return {"rules": rules, "passed": sum(r["pass"] is True for r in rules), "out_of": len(checked), "score": score,
            "pass": ok, "breaker": breaker}


CAN_YEARS, CAN_MIN_YEARS, CAN_GROWTH = 10, 5, 0.10
CAN_ROE = 0.11      # the original's 15% return on capital is before tax; after 25% tax that is about 11% return on equity
SKIP_SALES_YEARS = {2017: "excise counted in sales", 2018: "GST replaced excise", 2021: "Covid"}   # fiscal years ending March


def coffee_can(hist, lender: bool) -> dict:
    """{'pass': bool | None, 'years', 'label', 'rows': [{year, sales_growth, roe, ok, sales_growth_skipped}]} over the last 10 years."""
    import pandas as pd
    if hist is None or len(hist) == 0:
        return {"pass": None, "years": 0, "label": "no yearly results", "rows": []}
    h = hist.sort_index()
    window = h[h.index.year > h.index.year.max() - CAN_YEARS]          # the last 10 fiscal years, gaps and all
    rows = []
    for when, r in window.iterrows():
        pos = h.index.get_loc(when)
        prev = h.iloc[pos - 1] if pos > 0 and (when - h.index[pos - 1]).days <= 400 else None
        skipped = when.year in SKIP_SALES_YEARS
        growth = None
        if prev is not None and pd.notna(r.get("sales")) and pd.notna(prev.get("sales")) and prev["sales"] > 0:
            growth = r["sales"] / prev["sales"] - 1
        eq, np_ = r.get("equity"), r.get("net_profit")
        roe = None if pd.isna(eq) or pd.isna(np_) else (np_ / eq if eq > 0 else float("-inf"))
        checks = [roe >= CAN_ROE] if roe is not None else []
        if not lender and not skipped and growth is not None:
            checks.append(growth >= CAN_GROWTH)
        counted = roe is not None and (lender or skipped or growth is not None)    # both tests known, where they apply
        rows.append({"year": when.year, "sales_growth": growth, "roe": None if roe == float("-inf") else roe,
                     "negative_equity": roe == float("-inf"), "ok": all(checks) if counted else (False if checks and not all(checks) else None),
                     "sales_growth_skipped": skipped and not lender, "counted": counted})
    years = sum(r["counted"] for r in rows)
    if years < CAN_MIN_YEARS:              # a failed year still fails; otherwise too few fully checked years to judge
        if any(r["ok"] is False for r in rows):
            return {"pass": False, "years": years, "label": f"{years} of {CAN_YEARS} years", "rows": rows}
        return {"pass": None, "years": years, "label": "too new", "rows": rows}
    ok = all(r["ok"] is not False for r in rows)
    return {"pass": ok, "years": years, "label": f"{years} of {CAN_YEARS} years", "rows": rows}


def _history(symbol: str):
    from stock_research import annual_results
    return annual_results.history(symbol)


def is_lender(symbol: str, kind: str = "stock") -> bool:
    """A bank or other financial firm: labelled so, or named so in its stored sector, industry or NSE industry."""
    from stock_research import valuation
    info = fundamentals.load_info(symbol)
    return kind in LENDER_KINDS or bool(valuation.LENDER_WORDS.search(" ".join(
        x for x in (info.get("sector"), info.get("industry"), valuation._nse_industry(symbol)) if x)))


def run(symbol: str, kind: str = "stock", value: dict | None = None) -> dict | None:
    """{'buffett': {...}, 'coffee_can': {...}} for one share, or None without stored numbers."""
    if kind in ("reit", "etf", "bond_fund", "index"):        # trusts and funds: these company checklists do not apply
        return None
    rows = fundamentals.load_metrics(symbol)
    if not rows:
        return None
    m = {r["metric"]: r["value"] for r in rows}
    lender = is_lender(symbol, kind)
    try:
        hist = _history(symbol)
    except Exception:
        hist = None
    return {"buffett": buffett(m, value, lender), "coffee_can": coffee_can(hist, lender)}


NAMES = {"buffett": "Buffett", "coffee_can": "Coffee Can"}


def summary(k: str, r: dict) -> str:
    """One short line: 'Buffett 85/100, passes', 'Coffee Can passes, 10 of 10 years', 'Coffee Can: too new'."""
    if k == "buffett":
        if r.get("pass") is None:
            return "Buffett: not enough figures"
        return (f"Buffett {r['score']}/100, {'passes' if r['pass'] else 'fails'}"
                + (f" ({r['breaker']})" if r.get("breaker") and not r["pass"] else ""))
    if r.get("pass") is None:
        return f"Coffee Can: {r.get('label') or 'not known'}"
    return f"Coffee Can {'passes' if r['pass'] else 'fails'}, {r['label']}"


def _failed_years(r: dict) -> list[str]:
    out = []
    for x in r.get("rows") or []:
        if x["ok"] is False:
            bits = []
            if x.get("negative_equity"):
                bits.append("equity below zero")
            elif x.get("roe") is not None and x["roe"] < CAN_ROE:
                bits.append(f"return on equity {x['roe']:.0%}")
            if x.get("sales_growth") is not None and x["sales_growth"] < CAN_GROWTH and not x.get("sales_growth_skipped"):
                bits.append(f"sales growth {x['sales_growth']:.0%}")
            out.append(f"FY{x['year']} ({', '.join(bits)})")
    return out


def checklist_lines(c: dict | None) -> list[str]:
    """The checks as fact lines for the chat model."""
    if not c:
        return []
    out = []
    if b := c.get("buffett"):
        failed = [f"{x['rule']} ({x['shown']})" for x in b["rules"] if x["pass"] is False]
        out.append(f"Buffett check (Python rules): {summary('buffett', b).removeprefix('Buffett ')}"
                   + (f"; fails: {'; '.join(failed)}" if failed else "") + ".")
    if k := c.get("coffee_can"):
        bad = _failed_years(k)
        out.append(f"Coffee Can check (Python rules): {summary('coffee_can', k).removeprefix('Coffee Can').lstrip(': ')}"
                   + (f"; failing years: {'; '.join(bad)}" if bad else "")
                   + " (sales growth 10%+ and return on equity 11%+ every year).")
    from stock_research import investor_backtest
    try:
        out.append(investor_backtest.summary(investor_backtest.load()))
    except Exception:
        pass
    return out
