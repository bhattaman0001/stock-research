import numpy as np
import pandas as pd
import pytest

from stock_research import checklists, fundamentals, market_mood

REAL_MOOD = market_mood.mood          # conftest swaps mood() out for every test; this file tests the real one


def series(values, end="2026-12-22"):
    return pd.Series(values, index=pd.bdate_range(end=end, periods=len(values)), dtype=float)


def test_a_steady_rise_with_low_fear_is_calm_and_a_falling_fearful_market_is_fearful():
    up = series(100 * 1.0005 ** np.arange(400))
    calm = market_mood.readings(up, series([12.0] * 400))
    assert calm["level"].iloc[-1] == 0 and calm["falls"].iloc[-1] == 0
    rng = np.random.default_rng(2)
    steps = np.concatenate([np.full(330, 0.001), rng.choice([-0.02, 0.004], size=70, p=[0.4, 0.6])])
    down = series(100 * np.cumprod(1 + steps))
    scared = market_mood.readings(down, series([12.0] * 330 + [26.0] * 70))
    last = scared.iloc[-1]
    assert last["vix_pts"] == 2 and last["fall_pts"] == 2 and last["level"] == 2


def test_the_mood_sets_the_pace_and_reports_its_own_record():
    n = 252 * 3
    nifty = pd.DataFrame({"close": 100 * 1.0004 ** np.arange(n)}, index=pd.bdate_range(end="2026-12-22", periods=n))
    vix = pd.DataFrame({"close": [13.0] * n}, index=nifty.index)
    m = REAL_MOOD(prices_fn=lambda s: nifty if s == market_mood.NIFTY else vix)
    assert m["mood"] == "calm" and (m["now_share"], m["months"]) == market_mood.PACE["calm"]
    assert m["record"]["calm"]["up_share"] == 1.0 and m["record"]["fearful"]["days"] == 0
    assert REAL_MOOD(prices_fn=lambda s: nifty.tail(100)) is None


def numbers(monkeypatch, metrics, info=None, profits=(10, 12, 14, 16), dividend_years=(2022, 2023, 2024, 2025, 2026)):
    monkeypatch.setattr(fundamentals, "load_metrics", lambda s: [{"metric": k, "value": v} for k, v in metrics.items()])
    monkeypatch.setattr(fundamentals, "load_info", lambda s: info or {"sector": "Industrials", "heldPercentInstitutions": 0.3})
    years = pd.to_datetime([f"{2023 + i}-03-31" for i in range(len(profits))])
    monkeypatch.setattr(fundamentals, "load_statement", lambda s, k: pd.DataFrame([list(profits)], index=["Net Income"], columns=years))
    monkeypatch.setattr(fundamentals, "load_dividends", lambda s: pd.Series(1.0, index=pd.to_datetime([f"{y}-06-01" for y in dividend_years])))


def test_a_cheap_steady_company_passes_graham_and_a_quality_compounder_passes_buffett(monkeypatch):
    numbers(monkeypatch, {"pe": 9.0, "pb": 1.2, "debt_equity": 0.2, "eps_cagr_all": 0.06, "roe": 0.13, "operating_margin": 0.1,
                          "profit_cagr_all": 0.06, "fcf_conversion": 0.9})
    c = checklists.run("VAL")
    assert (c["graham"]["passed"], c["graham"]["out_of"]) == (6, 6)
    assert c["lynch"]["rules"][0]["shown"] == "1.50 times what its growth justifies" and c["lynch"]["rules"][0]["pass"] is False  # P/E 9 vs 6% growth
    assert c["graham"]["rules"][0] == {"rule": "Price under 15 times a year's profit", "value": 9.0, "pass": True, "shown": "it is 9 times"}
    numbers(monkeypatch, {"pe": 40.0, "pb": 12.0, "debt_equity": 0.05, "eps_cagr_all": 0.18, "roe": 0.35, "operating_margin": 0.3,
                          "operating_margin_change_2y": 0.01, "profit_cagr_all": 0.18, "fcf_conversion": 0.95})
    fair = {"ok": True, "margin": -0.5, "implied_growth": 0.19, "inputs": {"growth_seen": 0.18}}
    c = checklists.run("QUAL", value=fair)
    assert (c["buffett"]["passed"], c["buffett"]["out_of"]) == (6, 6) and c["graham"]["passed"] <= 4
    lines = checklists.checklist_lines(c)
    assert lines[0].startswith("Graham checklist (Python rules): passes") and lines[2].startswith("Buffett checklist")


def test_debt_and_margin_rules_do_not_apply_to_lenders(monkeypatch):
    numbers(monkeypatch, {"pe": 15.0, "pb": 2.0, "debt_equity": 6.0, "eps_cagr_all": 0.12, "roe": 0.16, "profit_cagr_all": 0.12},
            info={"sector": "Financial Services", "industry": "Banks - Regional", "heldPercentInstitutions": 0.7})
    c = checklists.run("BANK", kind="bank")
    debt = [r for r in c["graham"]["rules"] if r["rule"].startswith("Borrowing")][0]
    assert debt["pass"] is None and debt["shown"] == "does not apply to banks and lenders"
    assert c["buffett"]["out_of"] == 2                                  # return on equity and profit growth only
