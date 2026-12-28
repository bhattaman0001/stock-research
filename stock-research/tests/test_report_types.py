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
