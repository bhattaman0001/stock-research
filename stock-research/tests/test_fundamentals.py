import pandas as pd
import pytest

from stock_research import fundamentals


def test_cagr_basic_and_guards():
    s = pd.Series([100.0, 110.0, 121.0, 133.1])
    assert fundamentals.cagr(s, 3) == pytest.approx(0.10)
    assert fundamentals.cagr(s) == pytest.approx(0.10)
    assert fundamentals.cagr(s, 5) is None                        # not enough history
    assert fundamentals.cagr(pd.Series([-5.0, 10.0]), 1) is None  # negative base is meaningless


def test_series_picks_first_available_item():
    df = pd.DataFrame({pd.Timestamp("2024-03-31"): [1.0, 2.0], pd.Timestamp("2023-03-31"): [3.0, 4.0]},
                      index=["Net Income", "Other"])
    s = fundamentals.series(df, "Missing", "Net Income")
    assert list(s) == [3.0, 1.0] and s.index.is_monotonic_increasing


def test_score_is_monotonic_and_renormalises():
    weak = fundamentals.quality_score({"roe": 0.05, "debt_equity": 2.0})
    strong = fundamentals.quality_score({"roe": 0.25, "debt_equity": 0.1})
    assert weak["score"] == 0 and strong["score"] == 100
    assert 0 < strong["coverage"] < 1                 # only some metrics supplied
    assert fundamentals.quality_score({})["score"] is None


def test_red_flags():
    flags = fundamentals.red_flags({"debt_equity": 1.5, "operating_cash_flow": -5, "promoter_pledge": 0.4})
    assert any("debt" in f for f in flags) and any("cash flow" in f for f in flags) and any("pledge" in f for f in flags)
    assert fundamentals.red_flags({"debt_equity": 0.2}) == []


def test_cagr_uses_real_elapsed_time_with_skipped_year():
    s = pd.Series([100.0, 121.0], index=pd.to_datetime(["2022-03-31", "2024-03-31"]))   # FY2023 missing
    assert fundamentals.cagr(s) == pytest.approx(0.10, abs=0.005)       # 2 years, not 1
    assert fundamentals.cagr(s, 3) is None


def test_distribution_stats():
    divs = pd.Series([2.0, 2.1, 2.0, 2.2, 2.2, 2.3, 2.2, 2.4])
    d = fundamentals.distribution_stats(divs, 100.0)
    assert d["distribution_ttm_per_unit"] == pytest.approx(9.1)
    assert d["distribution_yield"] == pytest.approx(0.091)
    assert d["worst_qoq_cut"] == pytest.approx(1 - 2.0 / 2.1, abs=1e-6) or d["worst_qoq_cut"] > 0
    assert d["distribution_growth_1y"] == pytest.approx(9.1 / 8.3 - 1)


def test_kind_scoring_and_flags():
    steady = fundamentals.quality_score({"distribution_yield": 0.08, "worst_qoq_cut": 0.0, "net_debt_to_assets": 0.25}, "reit")
    shaky = fundamentals.quality_score({"distribution_yield": 0.04, "worst_qoq_cut": 0.10, "net_debt_to_assets": 0.49}, "reit")
    assert steady["score"] == 100 and shaky["score"] == 0
    assert fundamentals.quality_score({"roa": 0.018}, "bank")["score"] == 100
    assert any("cover" in f for f in fundamentals.red_flags({"fcf_distribution_coverage": 0.9}, "reit"))


def test_a_manual_figure_replaces_the_calculated_one_not_duplicates_it(monkeypatch):
    import pandas as pd
    from stock_research import fundamentals as f
    years = pd.to_datetime(["2024-03-31", "2025-03-31", "2026-03-31"])
    inc = pd.DataFrame([[100.0, 110.0, 120.0], [1000.0, 1100.0, 1200.0]], index=["Net Income", "Total Revenue"], columns=years)
    bal = pd.DataFrame([[800.0, 850.0, 900.0], [5000.0, 5500.0, 6000.0]], index=["Stockholders Equity", "Total Assets"], columns=years)
    monkeypatch.setattr(f, "load_statement", lambda s, k: {"income": inc, "balance": bal}.get(k, pd.DataFrame()))
    monkeypatch.setattr(f, "load_info", lambda s: {})
    monkeypatch.setattr(f, "load_dividends", lambda s: pd.Series(dtype=float))
    rows = f.compute_ratios("BANKX", "Financial Services", None, {"roe": (0.141, "2026-03-31", "Q4 results")})
    roe = [r for r in rows if r["metric"] == "roe"]
    assert len(roe) == 1 and roe[0]["value"] == 0.141 and roe[0]["source"] == "Q4 results"
