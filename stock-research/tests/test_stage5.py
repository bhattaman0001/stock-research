"""Stage 5 of the review improvements: one set of inputs, failures that show, and data dates."""
import numpy as np
import pandas as pd

from stock_research import fundamentals, market_data, scanner, valuation, verdict


def prices(n=300):
    idx = pd.bdate_range(end="2026-12-24", periods=n)
    c = 100 * 1.001 ** np.arange(n)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6}, index=idx)


def test_find_shares_uses_the_same_manual_figures_as_the_share_card(monkeypatch):
    seen = {}
    monkeypatch.setattr(market_data, "load_prices", lambda s: prices())
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {"sector": "Financial Services"})
    monkeypatch.setattr(fundamentals, "load_manual", lambda path: {"ABC": {"gross_npa": 0.02}})
    monkeypatch.setattr(fundamentals, "analyse_stock", lambda s, sec, man: seen.update(manual=man) or {"quality": {"score": 70}, "red_flags": [], "metrics": []})
    monkeypatch.setattr(valuation, "fair_value", lambda s, p, k: {"ok": False})
    scanner.check({"symbol": "ABC", "name": "Abc", "industry": "Financial Services"}, refresh=False)
    assert seen["manual"] == {"ABC": {"gross_npa": 0.02}}


def test_a_failed_comparison_group_is_reported_not_hidden(monkeypatch):
    from stock_research import scanner as sc
    monkeypatch.setattr(sc, "members", lambda key: 1 / 0)
    verdict._universe.clear()
    assert verdict.universe_returns("nifty200", today="2026-12-25") == [] and "ZeroDivisionError" in verdict.LAST_ERROR["nifty200"]


def test_dividends_that_could_not_be_read_are_not_shown_as_none(monkeypatch):
    from stock_research import app
    monkeypatch.setattr(fundamentals, "load_dividends", lambda s: 1 / 0)
    assert app._giving_back({"symbol": "ABC", "facts": {"close": 100.0}}) == "dividends could not be read"
