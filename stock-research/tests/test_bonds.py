import pytest

from stock_research import fixed_income
from stock_research.fixed_income import Bond


def q_of(o, path):
    return {q["q"]: q for q in o[path]}


def test_a_bond_bought_at_face_value_yields_its_coupon():
    assert fixed_income.ytm(Bond("corporate", 1000, 9.0, 1000, 5, 1)) == pytest.approx(0.09, abs=1e-6)


def test_a_zero_coupon_bond_yield_is_the_compound_growth_to_face_value():
    assert fixed_income.ytm(Bond("corporate", 100, 0.0, 80, 3, 1)) == pytest.approx((100 / 80) ** (1 / 3) - 1, abs=1e-6)


def test_a_discount_raises_the_yield_and_a_premium_lowers_it():
    par = fixed_income.ytm(Bond("gsec", 100, 7.0, 100, 5, 2))
    assert fixed_income.ytm(Bond("gsec", 100, 7.0, 95, 5, 2)) > par > fixed_income.ytm(Bond("gsec", 100, 7.0, 105, 5, 2))


def test_part_periods_are_priced_without_error():
    assert 0.06 < fixed_income.ytm(Bond("gsec", 100, 7.0, 100, 4.3, 2)) < 0.08


def test_a_longer_bond_is_more_sensitive_to_interest_rates():
    short, long_ = (fixed_income.analyse_bond(Bond("gsec", 100, 7.0, 100, y, 2, "Sovereign (government)")) for y in (2, 15))
    assert long_["duration"] > short["duration"] and long_["down_1pt"] < short["down_1pt"] < 0 < short["up_1pt"] < long_["up_1pt"]


def test_tax_is_taken_from_interest_except_on_tax_free_bonds():
    taxed = fixed_income.analyse_bond(Bond("gsec", 100, 7.0, 100, 5, 2, tax_pct=30))
    free = fixed_income.analyse_bond(Bond("taxfree", 100, 7.0, 100, 5, 2, tax_pct=30))
    assert taxed["after_tax"] == pytest.approx(taxed["ytm"] * 0.7) and free["after_tax"] == pytest.approx(free["ytm"])


def test_an_sgb_has_no_yield_to_maturity_because_repayment_is_the_gold_price():
    o = fixed_income.analyse_bond(Bond("sgb", 6000, 2.5, 6000, 6, 2, "Sovereign (government)"))
    assert o["ytm"] is None and o["duration"] is None and o["current_yield"] == pytest.approx(0.025) and o["hold"]["range"] == "5 to 8 years"
    assert "gold price" in q_of(o, "buy")["Does it pay more than a bank FD?"]["answer"] and "8 years" in q_of(o, "sell")["What does selling cost?"]["answer"]


def test_a_weak_rating_and_a_big_fd_gap_are_flagged_to_the_buyer():
    buy = q_of(fixed_income.analyse_bond(Bond("corporate", 1000, 12.0, 1000, 3, 1, "BBB or below", fd_pct=7)), "buy")
    assert buy["How safe is the borrower?"]["light"] == "con" and "late or missed payment" in buy["How safe is the borrower?"]["answer"]
    assert buy["Does it pay more than a bank FD?"]["light"] == "pro" and "extra risk" in buy["Does it pay more than a bank FD?"]["answer"]


def test_an_unknown_rating_tells_the_buyer_to_look_it_up():
    q = q_of(fixed_income.analyse_bond(Bond("corporate", 1000, 9.0, 1000, 3, 1)), "buy")["How safe is the borrower?"]
    assert q["light"] == "neutral" and "CRISIL" in q["answer"]


def test_a_government_bond_is_safe_but_may_not_beat_an_fd_after_tax():
    buy = q_of(fixed_income.analyse_bond(Bond("gsec", 100, 7.0, 100, 5, 2, "Sovereign (government)", tax_pct=30, fd_pct=7)), "buy")
    assert buy["How safe is the borrower?"]["light"] == "pro" and buy["Does it pay more than a bank FD?"]["light"] == "neutral"


def test_tax_free_bonds_beat_an_fd_after_tax():
    o = fixed_income.analyse_bond(Bond("taxfree", 1000, 6.0, 1000, 8, 1, "AAA", tax_pct=30, fd_pct=7))
    assert q_of(o, "buy")["Does it pay more than a bank FD?"]["light"] == "pro" and "not for tax-free bonds" in q_of(o, "sell")["What does selling cost?"]["answer"]


def test_the_seller_is_asked_different_questions_from_the_buyer():
    o = fixed_income.analyse_bond(Bond("gsec", 100, 7.0, 100, 12, 2, "Sovereign (government)"))
    assert set(q_of(o, "buy")).isdisjoint(q_of(o, "sell"))
    sell = q_of(o, "sell")
    assert sell["What happens to the price if interest rates change?"]["light"] == "pro" and sell["What would you give up by selling?"]["light"] == "con"


def test_the_price_against_face_value_reads_differently_for_buyer_and_seller():
    dear = fixed_income.analyse_bond(Bond("gsec", 100, 7.0, 108, 5, 2, "Sovereign (government)"))
    assert q_of(dear, "buy")["Is the price fair?"]["light"] == "con" and q_of(dear, "sell")["What would you get if you sold early?"]["light"] == "pro"
    cheap = fixed_income.analyse_bond(Bond("gsec", 100, 7.0, 92, 5, 2, "Sovereign (government)"))
    assert q_of(cheap, "buy")["Is the price fair?"]["light"] == "pro" and q_of(cheap, "sell")["What would you get if you sold early?"]["light"] == "con"


# ---- what was fetched online changes the questions
def card(score=72.0, flags=(), trend="uptrend"):
    return {"name": "Jio Financial Services", "symbol": "JIOFIN", "quality": {"score": score}, "flags": list(flags), "snap": {"trend": trend}}


def test_without_online_context_the_company_specific_questions_are_absent():
    o = fixed_income.analyse_bond(Bond("corporate", 1000, 8.5, 1000, 5, 1, "AA"))
    assert "How strong is the company behind it?" not in q_of(o, "buy") and "Does it pay more than the government?" not in q_of(o, "buy")
    assert "Is there news about its rating or borrowing?" not in q_of(o, "sell")


def test_the_government_yield_shows_whether_the_bond_pays_for_the_extra_risk():
    pays = q_of(fixed_income.analyse_bond(Bond("corporate", 1000, 9.0, 1000, 5, 1, "AA"), {"benchmark": (0.0722, "2026-12-11")}), "buy")["Does it pay more than the government?"]
    assert pays["light"] == "pro" and "7.22%" in pays["answer"] and "more" in pays["answer"]
    thin = q_of(fixed_income.analyse_bond(Bond("corporate", 1000, 7.3, 1000, 5, 1, "AA"), {"benchmark": (0.0722, "")}), "buy")["Does it pay more than the government?"]
    assert thin["light"] == "con" and "almost nothing extra" in thin["answer"]


def test_a_government_bond_is_not_compared_with_itself():
    o = fixed_income.analyse_bond(Bond("gsec", 100, 7.3, 100, 10, 2, "Sovereign (government)"), {"benchmark": (0.0722, "")})
    assert "Does it pay more than the government?" not in q_of(o, "buy")


def test_a_strong_or_weak_issuer_changes_the_buyers_and_sellers_answers():
    strong = fixed_income.analyse_bond(Bond("corporate", 1000, 8.5, 1000, 5, 1), {"issuer": card()})
    assert q_of(strong, "buy")["How strong is the company behind it?"]["light"] == "pro" and "Jio Financial Services" in q_of(strong, "buy")["How strong is the company behind it?"]["answer"]
    assert q_of(strong, "sell")["Is the company behind it getting weaker?"]["light"] == "neutral"
    weak = fixed_income.analyse_bond(Bond("corporate", 1000, 8.5, 1000, 5, 1), {"issuer": card(score=30.0, flags=["debt/equity above 1.0"], trend="downtrend")})
    assert q_of(weak, "buy")["How strong is the company behind it?"]["light"] == "con" and "borrowed more money" in q_of(weak, "buy")["How strong is the company behind it?"]["answer"]
    assert q_of(weak, "sell")["Is the company behind it getting weaker?"]["light"] == "pro"


def test_bad_rating_news_is_a_reason_a_seller_would_note():
    news = [{"title": "Agency downgrades Abc bonds", "tone": "negative", "rating": True}, {"title": "Abc raises funds", "tone": "neutral", "rating": False}]
    q = q_of(fixed_income.analyse_bond(Bond("corporate", 1000, 8.5, 1000, 5, 1), {"news": news}), "sell")["Is there news about its rating or borrowing?"]
    assert q["light"] == "pro" and "downgrades" in q["answer"]
    quiet = q_of(fixed_income.analyse_bond(Bond("corporate", 1000, 8.5, 1000, 5, 1), {"news": []}), "sell")["Is there news about its rating or borrowing?"]
    assert quiet["light"] == "neutral" and "No recent headlines" in quiet["answer"]


@pytest.mark.parametrize("bad", [Bond("gsec", 100, 7, 0, 5), Bond("gsec", 100, 7, 100, 0), Bond("gsec", 100, 50, 100, 5), Bond("gsec", 100, 7, 100, 5, 3)])
def test_impossible_terms_are_refused(bad):
    with pytest.raises(ValueError):
        fixed_income.analyse_bond(bad)


def test_nse_bonds_are_matched_to_the_borrower_and_odd_prices_are_flagged():
    import json
    from datetime import date
    from stock_research import fixed_income
    rows = {"data": [{"symbol": "1065NFL27", "series": "NC", "coupr": "10.65", "maturity_date": "13-Mar-2027", "ltP": "1002", "face_value": "1000",
                      "isin": "INE342T07460", "credit_rating": "A/Stable"},
                     {"symbol": "1119NFL27", "series": "ND", "coupr": "11.19", "maturity_date": "13-Mar-2027", "ltP": "1077", "face_value": "1000",
                      "isin": "INE342T07445", "credit_rating": "A/Stable"},
                     {"symbol": "810NFL31", "series": "N0", "coupr": "8.10", "maturity_date": "29-Sep-2031", "ltP": None, "face_value": "100000",
                      "isin": "INE165U08024", "credit_rating": "AAA/"}]}
    get = lambda url: json.dumps(rows)
    exact = fixed_income.nse_bond_terms("Navi Finserv", {"INE342T"}, get=get, today=date(2026, 12, 23))
    assert [t["isin"] for t in exact] == ["INE342T07460", "INE342T07445"] and exact[0]["rating"] == "A" and not exact[0]["check"]
    assert "yield looks wrong" in exact[1]["check"] and exact[1]["ytm"] == 11.19                    # 1077 for a 3-month bond: not a real yield
    loose = fixed_income.nse_bond_terms("Navi Finserv", get=get, today=date(2026, 12, 23))
    assert len(loose) == 3 and all("short name only" in t["check"] for t in loose)                  # 'NFL' could be another borrower


def test_a_typed_maturity_that_is_not_among_the_bonds_found_is_noticed():
    from stock_research import fixed_income
    found = [{"maturity": "May 2028", "coupon": 10.3}, {"maturity": "Mar 2027", "coupon": 10.65}]
    assert fixed_income.typed_terms("navi finserv dec 27 bond") and fixed_income.bond_match(found, "navi finserv dec 27 bond") is None
    assert fixed_income.bond_match(found, "navi mar 2027") == 1 and fixed_income.bond_match(found, "navi 10.3% ncd") == 0
    assert not fixed_income.typed_terms("navi finserv bond")
