from datetime import date

import pandas as pd

from stock_research import fundamentals, nse_data, valuation

YEAR_ENDS = pd.to_datetime(["2026-03-31", "2025-03-31", "2024-03-31"])      # newest first, as yfinance gives them


def _statements(profit: list[float], cash: list[float], eps: list[float] | None = None):
    inc = pd.DataFrame([profit] + ([eps] if eps else []), index=["Net Income"] + (["Diluted EPS"] if eps else []), columns=YEAR_ENDS[:len(profit)])
    cfs = pd.DataFrame([cash], index=["Operating Cash Flow"], columns=YEAR_ENDS[:len(cash)])
    return inc, cfs


def test_cash_against_profit_per_year_and_its_mark():
    inc, cfs = _statements(profit=[100, 100, 100], cash=[90, 110, 60])
    out = fundamentals.cash_vs_profit("X", inc, cfs)
    assert [round(y["ratio"], 2) for y in out["years"]] == [0.9, 1.1, 0.6] and out["years"][0]["year"] == "FY2026"
    assert round(out["average"], 3) == 0.867 and out["mark"] == "✅" and "rule of thumb" in out["note"]


def test_a_loss_year_is_left_out_of_cash_against_profit():
    inc, cfs = _statements(profit=[100, -50, 100], cash=[40, 30, 50])
    out = fundamentals.cash_vs_profit("X", inc, cfs)
    assert len(out["years"]) == 2 and out["mark"] == "❌"


def test_one_usable_year_is_not_enough():
    inc, cfs = _statements(profit=[100, -5], cash=[90, 10])
    assert fundamentals.cash_vs_profit("X", inc, cfs) is None
