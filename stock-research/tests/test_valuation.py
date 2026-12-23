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


def lender(monkeypatch, pb=1.5, roe=0.15, growth=0.14, industry="Banks - Regional", name="Abc Bank Ltd."):
    monkeypatch.setattr(fundamentals, "load_metrics", lambda s: [{"metric": "pb", "value": pb}, {"metric": "roe", "value": roe},
                                                                 {"metric": "profit_cagr_all", "value": growth}, {"metric": "history_years", "value": 3}])
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {"sector": "Financial Services", "industry": industry, "priceToBook": pb})
    monkeypatch.setattr(valuation, "_nse_name", lambda s: name)


def test_a_bank_is_valued_on_book_value_and_return_on_equity(monkeypatch):
    lender(monkeypatch, pb=1.5, roe=0.15, growth=0.14)
    v = valuation.fair_value("BANK", 150.0, "stock")
    g = min(0.10, 0.6 * 0.15)                                            # long-run growth: capped at 10% and at 60% of ROE
    assert v["ok"] and v["method"] == "pb" and v["inputs"]["growth"] == pytest.approx(g)
    assert v["cases"]["base"] == pytest.approx((0.15 - g) / (0.13 - g) * 100.0)          # book value 150 / 1.5 = 100
    assert v["implied_roe"] == pytest.approx(g + 1.5 * (0.13 - g)) and valuation.is_fair(v)
    assert v["cases"]["bear"] < v["cases"]["base"] < v["cases"]["bull"]
    lines = valuation.value_lines(v)
    assert "price to book value against return on equity" in lines[0] and lines[-1].startswith("Reverse: today's price to book of 1.50")


def test_a_bank_priced_for_much_more_than_it_earns_is_stretched(monkeypatch):
    lender(monkeypatch, pb=4.0, roe=0.12, growth=0.10)
    v = valuation.fair_value("DEAR", 400.0, "stock")
    assert v["margin"] < -0.5 and not valuation.is_fair(v) and valuation.is_stretched(v)
    assert valuation.stretch(v)[1] == "roe"


def test_insurers_and_asset_light_financials_take_their_own_routes(monkeypatch):
    lender(monkeypatch, industry="Insurance - Life", name="Abc Life Insurance Company Ltd.")
    assert "embedded value" in valuation.fair_value("LIFE", 100.0, "stock")["why"]
    lender(monkeypatch, industry="Asset Management", name="Abc Asset Management Company Ltd.")
    assert valuation.financial_kind("AMC") == "asset_light"
    lender(monkeypatch, industry="Credit Services", name="Abc Finance Ltd.")
    assert valuation.financial_kind("NBFC") == "lender"
