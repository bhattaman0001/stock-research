import pytest

from stock_research import allocation, fixed_income, verdict

PROFILE = {"investable": 1_000_000.0, "slab": 30.0}


def fund(rank=2, count=40, category="Flexi Cap", direct=True, r3=0.15, name="Abc Flexi Cap Fund - Direct Plan - Growth"):
    return {"code": 1, "name": name, "category": "Equity Scheme - Flexi Cap Fund", "direct": direct, "growth": True,
            "returns": {"1 year": 0.1, "3 years": r3, "5 years": 0.14}, "worst_fall": -0.3,
            "rank": {"category": category, "rank": rank, "count": count, "score": 80, "best": {"name": "Best Flexi Cap Fund"}} if category else None}


@pytest.mark.parametrize("kw, call, hold", [
    (dict(rank=3), "Invest small", "5+ years"), (dict(rank=30), "Invest small", "5+ years"),        # active equity: rank did not predict
    (dict(rank=2, category="Nifty 50 Index"), "Invest", "5+ years"),
    (dict(rank=2, category="Small Cap"), "Invest small", "7+ years"), (dict(rank=2, category="Aggressive Hybrid"), "Invest small", "3-5 years"),
    (dict(rank=2, category="Short Duration Debt"), "Invest", "1-3 years"), (dict(rank=2, category="Corporate Bond"), "Invest", "3+ years"),
    (dict(rank=15, category="Corporate Bond"), "Invest small", "3+ years"), (dict(rank=30, category="Corporate Bond"), "Don't invest", "")])
def test_a_fund_is_judged_by_its_place_in_its_category(kw, call, hold):
    v = verdict.fund_decide(fund(**kw))
    assert v["call"] == call and v["hold"] == hold


def test_a_bottom_half_debt_fund_names_the_best_one_and_active_equity_says_why_rank_is_not_used():
    assert any("Best Flexi Cap Fund" in r for r in verdict.fund_decide(fund(rank=30, category="Corporate Bond"))["reasons"])
    assert any("55%" in r and "index fund" in r for r in verdict.fund_decide(fund(rank=3))["reasons"])


def test_a_regular_plan_says_buy_the_direct_one():
    v = verdict.fund_decide(fund(direct=False, name="Abc Flexi Cap Fund - Regular Plan - Growth"))
    assert v["call"] == "Don't invest" and any("Direct plan" in r for r in v["reasons"])


def test_unranked_or_young_funds_are_not_called():
    assert verdict.fund_decide(fund(category=None))["call"] == "Not enough data"
    assert verdict.fund_decide(fund(r3=None))["call"] == "Wait"


@pytest.mark.parametrize("category, call, pct", [("Flexi Cap", "Invest", 0.20), ("Mid Cap", "Invest", 0.10), ("Small Cap", "Invest small", 0.05),
                                                 ("Corporate Bond", "Invest", 0.20), ("Flexi Cap", "Don't invest", 0.0)])
def test_a_fund_gets_a_share_of_your_money_by_type(category, call, pct):
    s = allocation.size_fund(1, category, call, PROFILE, holdings_fn=lambda: [])
    assert s["pct"] == pct and s["amount"] == round(1_000_000 * pct)


def test_what_you_hold_in_the_same_fund_counts():
    s = allocation.size_fund(1, "Flexi Cap", "Invest", PROFILE, holdings_fn=lambda: [{"symbol": "1", "sector": "", "value": 150_000}])
    assert s["amount"] == 50_000


def test_a_scheme_is_judged_against_the_government_bond_after_your_tax():
    ppf = verdict.scheme_decide(fixed_income.SCHEMES["ppf"], slab=30.0, gsec=0.0725)
    assert ppf["call"] == "Invest" and ppf["hold"] == "15 years" and any("tax-free" in r for r in ppf["reasons"])
    td1 = verdict.scheme_decide(fixed_income.SCHEMES["td1"], slab=30.0, gsec=0.0725)
    assert td1["call"] == "Wait" and any("government bond" in r for r in td1["reasons"])
    assert any("60" in r for r in verdict.scheme_decide(fixed_income.SCHEMES["scss"], slab=0.0, gsec=0.0725)["reasons"])


def test_a_scheme_amount_respects_its_limit_and_the_lock_in_cap():
    ppf = allocation.size_scheme(fixed_income.SCHEMES["ppf"], "Invest", PROFILE)
    assert ppf["amount"] == 150_000                                   # its own yearly limit
    nsc = allocation.size_scheme(fixed_income.SCHEMES["nsc"], "Invest", PROFILE)
    assert nsc["amount"] == 300_000                                   # 30% of your money in locked-in schemes
    assert allocation.size_scheme(fixed_income.SCHEMES["td1"], "Wait", PROFILE)["amount"] == 0


def test_fund_and_scheme_screens_open_with_the_verdict(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from stock_research import assistant, market_data, products
    # the money split is stated here: the sidebar's My money tool used to add it to this dict as a side effect (Plan 23)
    monkeypatch.setattr(allocation, "profile", lambda: PROFILE | {"split": dict(allocation.DEFAULT_SPLIT)})
    monkeypatch.setattr(allocation, "holdings_now", lambda: [])
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(products, "search_funds", lambda q: [{"code": 1, "name": "Abc Flexi Cap Fund - Direct Plan - Growth"}])
    monkeypatch.setattr(products, "analyse_fund", lambda code: fund(rank=3) | {"house": "Abc MF", "nav": 50.0, "as_of": "24 Dec 2026", "since": "Jan 2015",
                                                                             "notes": ["n"], "history": []})
    monkeypatch.setattr(fixed_income, "gsec_yield", lambda: (0.0725, "2026-12-24"))
    from stock_research import fund_rank
    monkeypatch.setattr(fund_rank, "rank_category", lambda cat, **k: {"count": 1, "rows": [
        {"code": 2, "name": "Best Flexi Cap Fund", "rank": 1, "score": 90.0, "sip_xirr": 0.15, "cagr3": 0.16, "max_drawdown": -0.2, "consistency": 0.8}]})
    at = AppTest.from_string("from stock_research import app\napp.page_home()", default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("fund"); at.chat_input(key="chat_input").set_value("abc flexi").run()
    at.button(key="choice_0_0").click().run()
    text = " ".join(m.value for m in at.main.markdown)
    assert not at.exception and "### :green[Invest small]" in text and "Hold 5+ years" in text and "Put in up to ₹30,000 (10% of your ₹3,00,000 for mutual funds)" in text
    at.selectbox(key="inv_type").set_value("scheme"); at.chat_input(key="chat_input").set_value("PPF").run()
    at.button(key="choice_1_0").click().run()
    text = " ".join(m.value for m in at.main.markdown)
    assert not at.exception and "Hold 15 years" in text and "Put in up to ₹50,000 (100% of your ₹50,000 for government schemes)" in text


def test_a_scheme_limit_shows_even_without_your_money_set():
    s = allocation.size_scheme(fixed_income.SCHEMES["ppf"], "Invest", {"investable": None, "slab": 30.0})
    assert s["line"] == "Put in up to ₹1,50,000 a year (its limit), and at most 30% of your money in locked-in schemes"


# ---- Plan 10: the missing government schemes

def test_savings_account_and_floating_rate_bonds_are_schemes():
    from stock_research import fixed_income
    s = fixed_income.SCHEMES
    assert s["posa"].rate == 4.0 and s["posa"].lock_years == 0 and s["frsb"].years == 7
    from stock_research import discover
    rows = {r["key"]: r for r in discover.schemes(30.0, 0.07)}
    assert rows["posa"]["lock"] == "none (withdraw any time)" and rows["frsb"]["lock"] == "7 years"


def test_frsb_rate_follows_nsc():
    from stock_research import fixed_income
    assert fixed_income.SCHEMES["frsb"].rate == fixed_income.SCHEMES["nsc"].rate + 0.35


def test_a_savings_account_is_never_an_invest_call():
    from stock_research import fixed_income, verdict
    assert verdict.scheme_decide(fixed_income.SCHEMES["posa"], 30.0, None)["call"] == "Wait"
