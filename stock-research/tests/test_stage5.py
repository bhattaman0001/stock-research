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
    monkeypatch.setattr(valuation, "fair_value", lambda s, p, k, **kw: {"ok": False})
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


def test_live_check_fixes():
    from stock_research import allocation
    s = allocation.size_share("IOC", "Energy", "Wait", "Invest small", {"investable": None, "slab": 30.0}, holdings_fn=lambda: [])
    assert "up to 2.5% of your investable money" in s["line"]
    base = {"quality": {"score": 86}, "metrics": {"debt_equity": 0.8, "roe": 0.09}, "kind": "stock"}
    too_good = verdict.scorecard(base | {"value": {"ok": True, "margin": 1.9, "price": 147.0, "cases": {"bear": 300, "base": 427, "bull": 600}}})
    row = next(r for r in too_good if r["label"] == "Price vs worth")
    assert row["mark"] == "⚠️" and "too good to trust" in row["note"]
    lender = base | {"value": {"ok": True, "method": "pb", "margin": -0.7, "price": 860.0, "cases": {"bear": 150, "base": 222, "bull": 300},
                                "implied_roe": 0.3, "inputs": {"roe": 0.09}}}
    assert not any(r["label"] == "Debt" for r in verdict.scorecard(lender))
    strong_lender = lender | {"quality": {"score": 80}, "value": lender["value"] | {"margin": 0.3}, "flags": [], "snap": {},
                              "metrics": {"roe": 0.18, "profit_cagr_all": 0.1}}
    assert verdict.decide(strong_lender)["call"] == "Invest small"                 # a lender without bad-loan figures, found by how it is valued


def test_final_review_fixes(monkeypatch):
    from stock_research import allocation, bond_research as br, portfolio
    from stock_research import app
    # 1. the track record can show the new time frames
    assert app.horizon_label("6 months") == "6 months" and app.horizon_label("long run") == "Long run" and app.horizon_label("short") == portfolio.HORIZONS["short"]
    # 2. an unknown sector is not one shared 25% bucket
    s = allocation.size_share("X", "Unknown", "Invest", "Invest", {"investable": 100_000.0, "slab": 30.0},
                              holdings_fn=lambda: [{"symbol": "Y", "sector": "Unknown", "value": 30_000}])
    assert s["amount"] == 8_000
    # 3. a warning beats an old rating
    w = {"rating": "AA", "outlook": "Stable", "source": "CARE", "date": "2025-01-01"}
    f = {"ratings": {"CARE": w}, "worst": w, "warnings": [{"word": "defaulted on", "context": "x", "source": "CARE", "url": "u"}], "secured": []}
    assert br.verdict(f, {"ytm": 9.0}, 0.0725)["call"] == "Do not buy"
    # 5. the ruler does not crash without a price
    assert verdict.ruler({"ok": True, "price": None, "cases": {"bear": 1, "base": 2, "bull": 3}}) == ""
    # 6. a lagging share is marked bad
    row = next(r for r in verdict.scorecard({"return_6m": -0.2, "short": {"rank": 0.1}}) if r["label"] == "Last 6 months")
    assert row["mark"] == "❌"
    # 9. the part-buy-after-checking call is sized like a small part
    assert allocation.size_bond("X", "Only a small part, after checking the yield", "A+", {"investable": 100_000.0, "slab": 30.0},
                                holdings_fn=lambda: [])["pct"] == 0.025


def test_the_track_record_says_when_its_first_results_come(tmp_path, monkeypatch):
    from datetime import date
    from stock_research import config, ledger
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    assert ledger.next_due() is None
    ledger.record_calls("TCS", 100.0, {"call": "Invest"}, {"call": "Invest"}, made=date(2026, 12, 25))
    assert ledger.next_due() == "2027-06-25"
