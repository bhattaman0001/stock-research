"""Stage 4 of the review improvements: calls that claim no more than the evidence allows."""
from datetime import date, timedelta

from stock_research import bond_research as br, verdict


def card(score=80, margin=0.30, bear_ratio=0.7, sector="Technology", industry="Information Technology", kind="stock", metrics=None):
    base = 100 * (1 + margin)
    return {"symbol": "ABC", "kind": kind, "sector": sector, "industry": industry, "quality": {"score": score}, "flags": [],
            "snap": {"trend": "uptrend"}, "metrics": metrics if metrics is not None else {"profit_cagr_all": 0.18, "roe": 0.2},
            "value": {"ok": True, "margin": margin, "price": 100.0, "cases": {"bear": base * bear_ratio, "base": base, "bull": base * 1.4},
                      "implied_growth": 0.05, "inputs": {"growth_seen": 0.10}}}


def test_a_worth_far_above_the_price_is_unknown_not_fair():
    v = verdict.decide(card(score=55, margin=1.9))
    assert v["price"] is None and v["call"] == "Wait" and any("too good to trust" in r for r in v["reasons"])


def test_cheap_needs_even_the_bad_case_above_the_price():
    assert verdict.decide(card(score=55, margin=0.30, bear_ratio=0.9))["price"] == "cheap"          # bear 117 >= price 100
    soft = verdict.decide(card(score=55, margin=0.30, bear_ratio=0.6))                                 # bear 78 < price 100
    assert soft["price"] == "fair" and any("bad case" in r for r in soft["reasons"])


def test_a_cyclical_business_is_capped_at_invest_small():
    v = verdict.decide(card(sector="Basic Materials", industry="Metals & Mining"))
    assert v["call"] == "Invest small" and any("cyclical" in r for r in v["reasons"])
    assert verdict.decide(card())["call"] == "Invest"


def test_a_bank_without_its_bad_loan_figures_is_capped_at_invest_small():
    bank = card(kind="bank", sector="Banking", industry="Financial Services", metrics={"roe": 0.18})
    v = verdict.decide(bank)
    assert v["call"] == "Invest small" and any("bad-loan" in r for r in v["reasons"])
    full = card(kind="bank", sector="Banking", industry="Financial Services", metrics={"roe": 0.18, "gross_npa": 0.02, "capital_adequacy": 0.17})
    assert verdict.decide(full)["call"] == "Invest"


def test_the_6_month_reason_states_the_edge_after_costs_and_tax():
    u = [i / 100 for i in range(-50, 50)]
    c = card() | {"return_6m": 0.45, "in_universe": True}
    assert any("about 3% after costs and 20% short-term tax" in r for r in verdict.short_decide(c, u)["reasons"])


def facts(rating, days_old=30):
    d = (date.today() - timedelta(days=days_old)).isoformat()
    w = {"rating": rating, "outlook": "Stable", "source": "CARE", "date": d}
    return {"ratings": {"CARE": w}, "worst": w, "warnings": [], "secured": ["secured"]}


def test_bonds_need_more_extra_pay_as_the_rating_falls():
    assert br.verdict(facts("AA"), {"ytm": 8.0}, 0.0725)["call"] == "Do not buy"                    # 0.75 points: under the 1 point AA needs
    assert br.verdict(facts("AA"), {"ytm": 8.4}, 0.0725)["call"] == "Buy"
    assert br.verdict(facts("A+"), {"ytm": 9.9}, 0.0725)["call"] == "Do not buy"                    # 2.65 points: under the 3 an A needs
    assert br.verdict(facts("A+"), {"ytm": 10.5}, 0.0725)["call"] == "Buy a small part"


def test_a_bond_rating_over_a_year_old_is_not_enough_to_judge():
    v = br.verdict(facts("AA+", days_old=500), {"ytm": 9.0}, 0.0725)
    assert v["call"] == "Not enough to judge" and any("over a year old" in r for r in v["reasons"])
