import numpy as np
import pandas as pd

from stock_research import fundamentals, market_data, scanner, valuation

CSV = b"""Company Name,Industry,Symbol,Series,ISIN Code
Abc Ltd.,Capital Goods,ABC,EQ,INE1
Def Ltd.,Power,DEF,EQ,INE2
Ghi Ltd.,Power,GHI,BE,INE3
"""


def test_members_come_from_the_nse_list_and_are_kept():
    ms = scanner.members("nifty100", get=lambda url: CSV)
    assert [m["symbol"] for m in ms] == ["ABC", "DEF"]                 # only the EQ series
    assert scanner.members("nifty100")[1]["industry"] == "Power"       # read back from the database


def rising_prices(n=300):
    idx = pd.bdate_range(end="2026-12-22", periods=n)
    close = 100 * 1.001 ** np.arange(n)
    return pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e6}, index=idx)


def test_a_share_is_checked_on_three_tests(monkeypatch):
    monkeypatch.setattr(market_data, "load_prices", lambda s: rising_prices())
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {"sector": "Industrials"})
    monkeypatch.setattr(fundamentals, "analyse_stock", lambda s, sec, man: {"quality": {"score": 72}, "red_flags": []})
    monkeypatch.setattr(valuation, "fair_value", lambda s, p, k: {"ok": True, "margin": -0.40, "cases": {"base": 80.0}, "implied_growth": 0.14,
                                                                  "inputs": {"growth_seen": 0.12}})
    r = scanner.check({"symbol": "ABC", "name": "Abc", "industry": "x"}, refresh=False)
    assert r["error"] is None and r["strong"] and r["fair"] and r["rising"] and (r["passed"], r["out_of"]) == (3, 3)
    monkeypatch.setattr(valuation, "fair_value", lambda s, p, k: {"ok": False, "why": "lender"})
    r = scanner.check({"symbol": "ABC", "name": "Abc", "industry": "x"}, refresh=False)
    assert r["fair"] is None and (r["passed"], r["out_of"]) == (2, 2)
    monkeypatch.setattr(market_data, "load_prices", lambda s: rising_prices(50))
    assert "210 days" in scanner.check({"symbol": "NEW", "name": "New", "industry": "x"}, refresh=False)["error"]


def test_a_scan_ranks_by_tests_passed_and_is_kept_for_the_day(monkeypatch):
    results = {"A": {"passed": 1, "out_of": 3, "score": 90}, "B": {"passed": 3, "out_of": 3, "score": 61}, "C": None}
    def fake(m, refresh=True):
        r = results[m["symbol"]]
        return {"symbol": m["symbol"], "error": "boom" if r is None else None, **(r or {})}
    monkeypatch.setattr(scanner, "check", fake)
    seen = []
    res = scanner.scan("nifty100", progress=lambda n, t, s: seen.append(n),
                       members_fn=lambda k: [{"symbol": s, "name": s, "industry": ""} for s in "ABC"])
    assert [r["symbol"] for r in res["rows"]] == ["B", "A", "C"] and res["failed"] == 1 and seen == [1, 2, 3]
    monkeypatch.setattr(scanner, "check", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should use the saved scan")))
    assert [r["symbol"] for r in scanner.scan("nifty100")["rows"]] == ["B", "A", "C"]
