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




















# ---- what was fetched online changes the questions
def card(score=72.0, flags=(), trend="uptrend"):
    return {"name": "Jio Financial Services", "symbol": "JIOFIN", "quality": {"score": score}, "flags": list(flags), "snap": {"trend": trend}}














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
