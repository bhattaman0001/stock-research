"""The report for funds, ETFs, REITs/InvITs, bonds and schemes."""
from streamlit.testing.v1 import AppTest

from stock_research import report


def _draw(script: str):
    return AppTest.from_string(script, default_timeout=30).run()


def test_any_list_of_sections_draws_with_no_drop_downs():
    at = _draw("from stock_research import report_view\n"
               "secs = [{'key': 'call', 'heading': 'Invest', 'mark': '', 'colour': 'green', 'lines': ['Hold 3+ years.'], 'tables': [], 'chart': None, 'note': None},\n"
               "        {'key': 'x', 'heading': 'Returns', 'mark': '✅', 'lines': ['Up'], 'tables': [{'title': 'T', 'rows': [{'a': 1}], 'alt': 'A table'}], 'chart': None, 'note': 'n'}]\n"
               "report_view.render_sections(secs, 'k')")
    text = " ".join(m.value for m in at.markdown)
    assert not at.exception and not at.expander and ":green[Invest]" in text and "✅ Returns" in text and len(at.table) == 1


def fund(**kw) -> dict:
    f = {"code": 122639, "name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "house": "PPFAS Mutual Fund",
         "category": "Equity Scheme - Flexi Cap Fund", "since": "2013-05-28", "nav": 92.41, "as_of": "26-12-2026", "direct": True, "growth": True,
         "returns": {"1 year": 0.12, "3 years": 0.19, "5 years": 0.21}, "worst_fall": -0.31,
         "rank": {"category": "Flexi Cap", "rank": 2, "count": 40, "score": 84, "best": {"name": "Best Flexi Cap Fund"}},
         "official_nav": {"nav": 92.4105, "date": "26-Dec-2026"}, "notes": []}
    f.update(kw)
    return f


RANK_ROWS = [{"rank": i, "code": 122639 if i == 2 else i, "name": f"Fund {i}", "score": 90 - i, "sip_xirr": 0.2, "cagr3": 0.18,
              "max_drawdown": -0.3, "consistency": 0.6} for i in range(1, 8)]


def _fund_secs(f):
    from stock_research import verdict
    v = verdict.fund_decide(f)
    return report.fund_sections(f, v, {"line": "Put in up to ₹50,000", "reasons": []}, RANK_ROWS), v


def test_a_fund_report_has_its_sections_in_order_and_the_same_call():
    secs, v = _fund_secs(fund())
    assert [s["key"] for s in secs] == ["call", "returns", "falls", "rank", "plan", "sources"]
    assert secs[0]["heading"].startswith(v["call"]) and secs[0]["colour"] == v["colour"]
    rank = next(s for s in secs if s["key"] == "rank")
    assert rank["mark"] == "✅" and any(r["Fund"].startswith("▶") for r in rank["tables"][0]["rows"])


def test_a_fund_too_new_to_rank_says_so():
    secs, _ = _fund_secs(fund(rank=None, returns={"1 year": 0.1, "3 years": None, "5 years": None}))
    keys = [s["key"] for s in secs]
    assert "rank" not in keys and any("too new" in l for l in next(s for s in secs if s["key"] == "returns")["lines"])


def test_a_regular_payout_plan_is_marked_to_watch():
    secs, _ = _fund_secs(fund(direct=False, growth=False))
    assert next(s for s in secs if s["key"] == "plan")["mark"] == "⚠️"


def test_a_fund_report_reads_in_about_a_minute():
    secs, _ = _fund_secs(fund())
    assert report.prose_words(secs) <= 220


def test_the_fund_screen_has_no_drop_downs(monkeypatch):
    from stock_research import fund_rank
    monkeypatch.setattr(fund_rank, "rank_category", lambda category: {"rows": RANK_ROWS})
    at = _draw("import streamlit as st\nfrom tests.test_report_types import fund\nfrom stock_research import product_views\n"
               "st.session_state['funds'] = {'f': fund()}\nproduct_views._fund_view({'id': 1, 'fund': 'f'})")
    assert not at.exception and not at.expander and "Parag Parikh" in " ".join(h.value for h in at.subheader)


def test_a_long_size_line_goes_under_the_heading_not_in_it():
    from stock_research import verdict
    f = fund(); v = verdict.fund_decide(f)
    long = "Put in up to 10% of your mutual funds money (set your investable money in the sidebar to see rupees)"
    call = report.fund_sections(f, v, {"line": long}, RANK_ROWS)[0]
    assert call["heading"] == v["call"] and long in call["lines"]


def etf_card(**kw) -> dict:
    from stock_research import verdict
    c = {"symbol": "NIFTYBEES", "name": "Nippon India ETF Nifty BeES", "kind": "etf", "sector": "", "steps": [], "note": "",
         "facts": {"as_of": "24 Dec 2026", "close": 288.76, "change_pct": 0.4}, "turnover": 1.85e9, "return_6m": 0.05,
         "etf": {"price": 288.76, "nav": 291.33, "premium": 288.76 / 291.33 - 1, "underlying": "Nifty 50"},
         "range": [{"horizon": "1 year", "worst_10": -0.1, "middle": 0.12, "best_10": 0.3, "loss_share": 0.18, "windows": 2000}],
         "headlines": [], "official": [], "size": {"line": "Buy 34 units", "reasons": []}}
    c.update(kw)
    c["verdict"] = verdict.etf_decide(c, [])
    return c


def reit_card(**kw) -> dict:
    from stock_research import verdict
    c = {"symbol": "EMBASSY", "name": "Embassy Office Parks REIT", "kind": "reit", "sector": "REIT", "steps": [], "note": "",
         "facts": {"as_of": "24 Dec 2026", "close": 395.0, "change_pct": -0.2}, "turnover": 2e8, "quality": {"score": 70},
         "metrics": {"distribution_yield": 0.075, "distribution_payout_of_ocf": 0.8, "net_debt_to_assets": 0.3},
         "headlines": [], "official": [], "size": {"line": "Buy 12 units", "reasons": []}}
    c.update(kw)
    c["verdict"] = verdict.reit_decide(c, 0.065)
    return c


def test_an_etf_report_shows_its_price_against_its_real_value():
    secs = {s["key"]: s for s in report.listed_fund_sections(etf_card())}
    assert list(secs) == ["call", "tracking", "range", "today", "sources"]
    assert secs["tracking"]["mark"] == "✅" and any("NAV (net asset value)" in l for l in secs["tracking"]["lines"])


def test_an_etf_nse_does_not_list_says_not_available():
    t = {s["key"]: s for s in report.listed_fund_sections(etf_card(etf=None))}["tracking"]
    assert any("not available now" in l for l in t["lines"])


def test_an_etf_far_above_its_value_is_marked():
    c = etf_card(etf={"price": 110.0, "nav": 100.0, "premium": 0.10, "underlying": "Nasdaq 100"})
    assert {s["key"]: s for s in report.listed_fund_sections(c)}["tracking"]["mark"] == "❌"


def test_a_reit_report_shows_its_payout_and_the_same_call():
    c = reit_card()
    secs = {s["key"]: s for s in report.listed_fund_sections(c)}
    assert "payout" in secs and secs["call"]["heading"].startswith(c["verdict"]["call"]) and secs["payout"]["mark"] == "✅"


def test_a_reit_with_no_payout_history_says_so():
    c = reit_card(metrics={})
    p = {s["key"]: s for s in report.listed_fund_sections(c)}["payout"]
    assert any("could not be read" in l for l in p["lines"])


def test_etf_and_reit_reports_read_in_about_a_minute():
    assert report.prose_words(report.listed_fund_sections(etf_card())) <= 220
    assert report.prose_words(report.listed_fund_sections(reit_card())) <= 220


def test_an_etf_card_opens_as_a_report_with_no_drop_downs():
    at = _draw("from stock_research import card_view\nfrom tests.test_report_types import etf_card\ncard_view.render_card(etf_card(), 'e')")
    assert not at.exception and not at.expander and "Price against its real value" in " ".join(m.value for m in at.markdown)


def bond_result(**kw) -> dict:
    r = {"issuer": "Navi Finserv", "blocked": False, "new_docs": 3,
         "size": {"line": "Buy 5 bonds", "reasons": []},
         "docs": [{"url": "https://crisil.com/a.pdf", "title": "Rating rationale", "source": "CRISIL (rating agency)", "official": True, "pdf": True},
                  {"url": "https://x.com/b", "title": "News piece", "source": "x.com", "official": False, "pdf": False}],
         "picked": {"ytm": 10.4, "maturity": "2028-05-15", "years": 1.4, "freq_text": "monthly", "price": 1002.0},
         "gsec": 0.065,
         "facts": {"ratings": {"CRISIL": {"rating": "A", "outlook": "Stable", "source": "CRISIL (rating agency)"}},
                   "worst": {"rating": "A", "outlook": "Stable", "source": "CRISIL (rating agency)"},
                   "warnings": [{"word": "default", "context": "no default so far", "source": "CRISIL (rating agency)", "url": ""}], "secured": ["secured"]},
         "verdict": {"call": "Buy a small part", "colour": "orange", "hold": "", "reasons": ["Rated A: a small part only."]}}
    r.update(kw)
    return r


def test_a_bond_report_has_its_terms_warnings_and_documents():
    secs = report.bond_sections(bond_result(), 30.0)
    assert [s["key"] for s in secs] == ["call", "terms", "watch", "documents", "sources"]
    assert secs[0]["heading"].startswith("Buy a small part") and secs[0]["colour"] == "orange"
    assert any("YTM (yield to maturity)" in l for l in secs[1]["lines"]) and secs[2]["mark"] == "⚠️"


def test_a_blocked_bond_research_says_saved_documents_were_used():
    secs = {s["key"]: s for s in report.bond_sections(bond_result(blocked=True, new_docs=0), 30.0)}
    assert any("saved documents were used" in l for l in secs["sources"]["lines"])


def test_a_bond_report_reads_in_about_a_minute():
    assert report.prose_words(report.bond_sections(bond_result(), 30.0)) <= 220


def _scheme(key="ppf", result=False):
    from stock_research import fixed_income, verdict
    s = fixed_income.SCHEMES[key]
    v = verdict.scheme_decide(s, 30.0, 0.065)
    res = fixed_income.analyse_scheme(key, max(s.min_amount, 50_000), 30.0) if result else None
    return s, v, res


def test_a_scheme_report_shows_its_terms_and_facts_before_the_calculator_runs():
    s, v, _ = _scheme()
    secs = report.scheme_sections(s, v, {"line": "Put in up to ₹1,50,000"}, None, facts=["Fact one.", "Fact two."])
    assert [x["key"] for x in secs] == ["call", "terms", "facts"] and secs[0]["heading"].startswith(v["call"])
    assert any(f"{s.rate}%" in l for l in secs[1]["lines"])


def test_a_scheme_report_shows_the_calculators_result():
    s, v, res = _scheme(result=True)
    secs = report.scheme_sections(s, v, None, res, facts=res["facts"])
    result = next(x for x in secs if x["key"] == "result")
    assert {r["What"] for r in result["tables"][0]["rows"]} >= {"You put in", "Tax on the interest", "Back to you at the end"}


def test_a_scheme_report_reads_in_about_a_minute():
    s, v, res = _scheme(result=True)
    assert report.prose_words(report.scheme_sections(s, v, None, res, facts=res["facts"])) <= 220


def test_the_scheme_screen_keeps_its_calculator_and_has_no_drop_downs():
    at = _draw("from stock_research import product_views\nproduct_views._scheme_view({'id': 1, 'scheme': 'ppf', 'text': 'ppf'})")
    assert not at.exception and not at.expander and at.number_input and any("Work it out" in b.label for b in at.button)


def test_no_hold_period_next_to_buying_nothing():
    c = etf_card(size={"line": "Buy 0 shares: one share costs more than your limit", "shares": 0})
    call = report.listed_fund_sections(c)[0]
    assert not any(l.startswith("Hold ") for l in call["lines"])
