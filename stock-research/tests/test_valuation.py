import pandas as pd
import pytest

from stock_research import fundamentals, valuation


def statements(fcf, profit, shares=1e9, debt=0.0, cash=0.0, sector="Industrials", industry="Machinery"):
    years = pd.to_datetime([f"{2022 + i}-03-31" for i in range(len(fcf))])
    data = {"cashflow": pd.DataFrame([fcf], index=["Free Cash Flow"], columns=years),
            "income": pd.DataFrame([profit], index=["Net Income"], columns=years),
            "balance": pd.DataFrame([[debt] * len(fcf), [cash] * len(fcf)], index=["Total Debt", "Cash And Cash Equivalents"], columns=years)}
    info = {"sharesOutstanding": shares, "sector": sector, "industry": industry}
    return (lambda symbol, kind: data[kind]), (lambda symbol: info)


def use(monkeypatch, **kw):
    load, info = statements(**kw)
    monkeypatch.setattr(fundamentals, "load_statement", load)
    monkeypatch.setattr(fundamentals, "load_info", info)


def test_a_flat_business_is_worth_its_cash_over_the_rate_minus_growth():
    # no growth for 10 years means: growth fades from 0% to 5%; check against a direct sum instead of a formula
    v = valuation.project(100.0, 0.0, 0.12)
    cash, total = 100.0, 0.0
    for y in range(1, 11):
        cash *= 1 + 0.05 * (y - 1) / 9
        total += cash / 1.12 ** y
    total += cash * 1.05 / 0.07 / 1.12 ** 10
    assert v == pytest.approx(total)


def test_the_reverse_dcf_finds_the_growth_back():
    worth = valuation._steady(100.0, 0.15, 0.12)
    assert valuation.implied_growth(worth, 100.0) == pytest.approx(0.15, abs=1e-4)
    assert valuation.implied_growth(1e12, 100.0) is None                      # no believable growth gets there


def test_fair_value_has_three_ordered_cases_and_a_verdict(monkeypatch):
    use(monkeypatch, fcf=[80e7, 90e7, 100e7, 110e7], profit=[100e7, 110e7, 121e7, 133e7], shares=1e8, debt=50e7, cash=20e7)
    v = valuation.fair_value("ABC", 50.0, "stock")
    assert v["ok"] and v["cases"]["bear"] < v["cases"]["base"] < v["cases"]["bull"]
    assert v["inputs"]["basis"] == "free cash flow" and v["inputs"]["growth"] == pytest.approx(0.10, abs=0.002)     # profit grew 10% a year
    assert v["margin"] > 0.2 and "margin of safety" in v["verdict"]
    lines = valuation.value_lines(v)
    assert lines[0].startswith("Fair value per share") and lines[-1].startswith("Reverse DCF:")


def test_lenders_and_debt_heavy_firms_are_not_valued_on_cash_flow(monkeypatch):
    use(monkeypatch, fcf=[1e9] * 4, profit=[1e9] * 4, sector="Financial Services", industry="Credit Services")
    assert not valuation.fair_value("NBFC", 100.0, "stock")["ok"]
    use(monkeypatch, fcf=[1e7] * 4, profit=[1e7] * 4, shares=1e8, debt=1e11)
    v = valuation.fair_value("DEBT", 10.0, "stock")
    assert not v["ok"] and "smaller than its debt" in v["why"]
    use(monkeypatch, fcf=[-1e7] * 4, profit=[-1e7] * 4)
    assert "not positive" in valuation.fair_value("LOSS", 10.0, "stock")["why"]


def test_fair_value_moves_the_long_term_call_only(monkeypatch):
    from stock_research import portfolio
    from tests.test_decision import prices
    df = prices()
    from stock_research import technicals
    card = {"symbol": "ABC", "snap": technicals.snapshot(df), "facts": {}, "quality": None, "flags": []}
    base = portfolio.share_setup(card, df=df)
    cheap = {"ok": True, "margin": 0.5, "cases": {"base": 999.0}, "implied_growth": 0.05, "inputs": {"growth_seen": 0.1}}
    with_value = portfolio.share_setup(card | {"value": cheap}, df=df)
    assert with_value["horizons"]["short"]["score"] == base["horizons"]["short"]["score"]
    assert with_value["horizons"]["long"]["score"] > base["horizons"]["long"]["score"]
    good, _ = portfolio.plain_reasons(with_value["horizons"]["long"]["why"])
    assert any(g.startswith("its cash flows are worth about ₹999 a share") for g in good)
