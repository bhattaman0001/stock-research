"""The remaining review items (docs/reviews/2026-12-25-full-review.md)."""
from datetime import date

import pandas as pd

from stock_research import fundamentals, scanner, valuation, verdict


def statements(monkeypatch, fcf, profit, equity=None):
    years = pd.to_datetime([f"{2020 + i}-03-31" for i in range(len(fcf))])
    cf = pd.DataFrame({"Free Cash Flow": fcf}, index=years).T
    inc = pd.DataFrame({"Net Income": profit}, index=years).T
    bal = pd.DataFrame({"Total Debt": [0.0] * len(fcf), "Cash And Cash Equivalents": [0.0] * len(fcf),
                        **({"Stockholders Equity": equity} if equity else {})}, index=years).T
    monkeypatch.setattr(fundamentals, "load_statement", lambda s, k: {"cashflow": cf, "income": inc, "balance": bal}[k])
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {"sharesOutstanding": 100.0})


def test_a_cyclical_is_valued_on_all_its_years_not_its_peak(monkeypatch):
    statements(monkeypatch, fcf=[100, 80, 300, 900, 1000], profit=[100, 90, 350, 950, 1100])
    peak, mid = valuation.inputs("X"), valuation.inputs("X", cyclical=True)
    assert peak["start"] > 700 and mid["start"] == (100 + 80 + 300 + 900 + 1000) / 5 and mid["growth"] <= 0.08
    assert mid["basis"].startswith("free cash flow averaged over all 5 years")


def test_a_lender_uses_its_average_return_on_equity(monkeypatch):
    statements(monkeypatch, fcf=[1] * 5, profit=[10, 12, 14, 16, 30], equity=[100, 100, 100, 100, 100])
    monkeypatch.setattr(fundamentals, "load_metrics", lambda s: [{"metric": "pb", "value": 2.0}, {"metric": "roe", "value": 0.30}])
    v = valuation.lender_value("BANK", 200.0)
    assert abs(v["inputs"]["roe"] - (0.12 + 0.14 + 0.16 + 0.30 + 0.10) / 5) < 1e-9 and "5 years" in v["inputs"]["roe_basis"]


def test_an_insurer_is_not_enough_data():
    card = {"kind": "stock", "quality": {"score": 80}, "flags": [], "snap": {}, "metrics": {"roe": 0.2},
            "value": {"ok": False, "why": "Insurers are valued on embedded value..."}}
    assert verdict.decide(card)["call"] == "Not enough data"


def test_a_lender_is_safe_only_with_enough_equity():
    row = {"score": 80, "flags": 0, "lender": True}
    assert not scanner.is_safe(row | {"equity_to_assets": 0.05}) and scanner.is_safe(row | {"equity_to_assets": 0.12})
    assert not scanner.is_safe(row)                                     # leverage not known: not safe


def test_five_years_needs_returns_and_cash_not_profit_growth_again():
    base = {"kind": "stock", "quality": {"score": 80}, "flags": [], "snap": {},
            "value": {"ok": True, "margin": 0.5, "price": 100.0, "cases": {"bear": 120, "base": 150, "bull": 200}, "implied_growth": 0.05,
                      "inputs": {"growth_seen": 0.1}}}
    assert verdict.decide(base | {"metrics": {"roe": 0.2, "fcf_conversion": 0.9, "profit_cagr_all": 0.02}})["hold"] == "5+ years"
    assert verdict.decide(base | {"metrics": {"roe": 0.2, "fcf_conversion": 0.5, "profit_cagr_all": 0.30}})["hold"] == "3-5 years"
