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
    monkeypatch.setattr(fundamentals, "analyse_stock", lambda s, sec, man: {"quality": {"score": 72}, "red_flags": [],
                                                                             "metrics": [{"metric": "debt_equity", "value": 0.4}]})
    monkeypatch.setattr(valuation, "fair_value", lambda s, p, k, **kw: {"ok": True, "margin": -0.40, "cases": {"base": 80.0}, "implied_growth": 0.14,
                                                                  "inputs": {"growth_seen": 0.12}})
    r = scanner.check({"symbol": "ABC", "name": "Abc", "industry": "x"}, refresh=False)
    assert r["error"] is None and r["strong"] and r["fair"] and r["rising"] and (r["passed"], r["out_of"]) == (3, 3)
    assert r["debt_equity"] == 0.4 and r["lender"] is False
    monkeypatch.setattr(valuation, "fair_value", lambda s, p, k, **kw: {"ok": False, "why": "lender"})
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
    assert [r["symbol"] for r in res["rows"]] == ["B", "A", "C"] and res["failed"] == 1 and seen == [0, 1, 2, 3]
    monkeypatch.setattr(scanner, "check", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should use the saved scan")))
    assert [r["symbol"] for r in scanner.scan("nifty100")["rows"]] == ["B", "A", "C"]


def test_a_stopped_scan_carries_on_where_it_stopped(monkeypatch):
    checked, cut = [], {"once": True}
    def fake(m, refresh=True):
        if m["symbol"] == "C" and cut.pop("once", False):
            raise RuntimeError("cut off")                              # the scan is stopped part-way through, the first time only
        checked.append(m["symbol"])
        return {"symbol": m["symbol"], "error": None, "passed": 1, "out_of": 1, "score": 50}
    monkeypatch.setattr(scanner, "check", fake)
    ms = lambda k: [{"symbol": s, "name": s, "industry": ""} for s in "ABC"]
    try:
        scanner.scan("nifty200", members_fn=ms, workers=1)
    except RuntimeError:
        pass
    assert scanner.latest("nifty200") is None                          # not finished, so nothing shown as a finished scan
    checked.clear()
    res = scanner.scan("nifty200", members_fn=ms, workers=1)
    assert checked == ["C"] and sorted(r["symbol"] for r in res["rows"]) == ["A", "B", "C"]     # A and B were not checked again


def test_a_background_scan_reports_progress_and_the_latest_scan_is_shown(monkeypatch):
    import time
    monkeypatch.setattr(scanner, "check", lambda m, refresh=True: {"symbol": m["symbol"], "error": None, "passed": 1, "out_of": 1, "score": 1})
    ms = lambda k: [{"symbol": s, "name": s, "industry": ""} for s in "XY"]
    assert scanner.status("nifty500")["running"] is False
    assert scanner.start("nifty500", members_fn=ms)
    for _ in range(100):
        if not scanner.status("nifty500")["running"]:
            break
        time.sleep(0.05)
    st_ = scanner.status("nifty500")
    assert st_["error"] is None and (st_["done"], st_["total"]) == (2, 2)
    assert sorted(r["symbol"] for r in scanner.latest("nifty500")["rows"]) == ["X", "Y"]


def test_with_old_stored_prices_a_scan_ranks_6_month_calls_within_the_index(monkeypatch):
    from stock_research import verdict
    rets = {f"S{i}": (i - 30) / 100 for i in range(60)}                 # -30% .. +29%
    monkeypatch.setattr(verdict, "universe_returns", lambda key="nifty200", today=None: [])           # stored prices too old
    monkeypatch.setattr(scanner, "members", lambda key: [{"symbol": s} for s in rets])
    def fake(m, refresh=True):
        weak = m["symbol"] == "S59"
        return {"symbol": m["symbol"], "error": None, "passed": 1, "out_of": 3, "score": 30 if weak else 80, "flags": 0,
                "return_6m": rets[m["symbol"]], "long_call": "Invest", "long_hold": "3-5 years"}
    monkeypatch.setattr(scanner, "check", fake)
    res = scanner.run_scan("nifty100", members_fn=lambda k: [{"symbol": s, "name": s, "industry": ""} for s in rets], workers=1, day="2026-12-01")
    calls = {r["symbol"]: r["short_call"] for r in res["rows"]}
    assert calls["S58"] == "Invest" and calls["S40"] == "Wait" and calls["S5"] == "Don't invest"
    assert calls["S59"] == "Don't invest"                                 # top of the index, but a weak business


def test_find_shares_shows_both_calls_and_old_scans_still_open(monkeypatch):
    from streamlit.testing.v1 import AppTest
    new = {"symbol": "ABC", "name": "Abc", "industry": "x", "error": None, "passed": 3, "out_of": 3, "strong": True, "fair": True, "rising": True,
           "score": 80, "price": 100.0, "fair_value": 120.0, "return_1y": 0.2, "short_call": "Invest", "long_call": "Invest", "long_hold": "5+ years"}
    old = {k: v for k, v in new.items() if k not in ("short_call", "long_call", "long_hold")} | {"symbol": "OLD"}
    monkeypatch.setattr(scanner, "latest", lambda key: {"index": key, "as_of": "2026-12-01", "rows": [new, old], "failed": 0})
    at = AppTest.from_string("from stock_research import sidebar_tools\nsidebar_tools._shares_tab()").run()
    assert not at.exception
    df = at.dataframe[0].value
    assert list(df["Action"]) == ["🟢 Buy now · 5+ years", "—"] and "Passed" not in df.columns and {"3 months", "6 months", "Long run"} <= set(df.columns)


def test_find_shares_ranks_against_nifty_200_like_the_card(monkeypatch):
    from stock_research import verdict
    monkeypatch.setattr(verdict, "universe_returns", lambda key="nifty200", today=None: [i / 100 for i in range(-50, 50)])
    monkeypatch.setattr(scanner, "members", lambda key: [{"symbol": "TOP"}, {"symbol": "OUT"}] if key == "nifty200" else [])
    def fake(m, refresh=True):
        return {"symbol": m["symbol"], "error": None, "passed": 1, "out_of": 3, "score": 80, "flags": 0, "return_6m": 0.45,
                "long_call": "Invest", "long_hold": "3-5 years"}
    monkeypatch.setattr(scanner, "check", fake)
    ms = lambda k: [{"symbol": s, "name": s, "industry": ""} for s in ("TOP", "OUT2")]
    calls = {r["symbol"]: r["short_call"] for r in scanner.run_scan("nifty500", members_fn=ms, workers=1, day="2026-12-02")["rows"]}
    assert calls == {"TOP": "Invest", "OUT2": "Wait"}             # same ranking as the card; outside Nifty 200 is not an untested Invest


def share(sym, industry, score=80, flags=0, de=0.3, r1=0.10, long="Invest", lender=False, error=None):
    return {"symbol": sym, "name": sym, "industry": industry, "error": error, "score": score, "flags": flags, "debt_equity": de,
            "lender": lender, "return_1y": r1, "return_6m": 0.05, "long_call": long, "long_hold": "3-5 years", "short_call": "Wait",
            "passed": 3, "out_of": 3, "strong": True, "fair": True, "rising": True, "price": 100.0, "fair_value": 110.0}


def test_industries_are_ranked_for_the_long_run_with_their_best_safe_shares():
    rows = [share("IT1", "IT", r1=0.10), share("IT2", "IT", r1=0.30), share("IT3", "IT", r1=0.20), share("IT4", "IT", r1=0.50, de=1.5),
            share("BK1", "Financial Services", lender=True, de=6.0, r1=0.25) | {"equity_to_assets": 0.12}, share("BK2", "Financial Services", long="Wait", r1=0.05),
            share("BK3", "Financial Services", long="Don't invest", score=50),
            share("PW1", "Power", long="Don't invest", score=40, r1=0.60), share("PW2", "Power", de=None),
            share("ERR", "Power", error="boom")]
    out = scanner.by_industry(rows)
    assert [g["industry"] for g in out] == ["IT", "Financial Services", "Power"]            # 4/4 long-run Invest, then 1/3, then 1/2... by share
    it = out[0]
    assert (it["shares"], it["safe"], it["thin"]) == (4, 3, False) and [s["symbol"] for s in it["top"]] == ["IT2", "IT3", "IT1"]   # IT4 owes too much
    fin = out[1]
    assert [s["symbol"] for s in fin["top"]] == ["BK1", "BK2"]                              # a lender's debt does not count against it
    pw = out[2]
    assert pw["thin"] and pw["safe"] == 0 and pw["top"] == [] and pw["shares"] == 2           # missing debt is not safe; the error row is left out


def test_the_by_industry_view_lists_industries_and_their_safe_shares(monkeypatch):
    from streamlit.testing.v1 import AppTest
    rows = [share("IT1", "IT", r1=0.30), share("IT2", "IT"), share("IT3", "IT", de=2.0), share("PW1", "Power")]
    monkeypatch.setattr(scanner, "latest", lambda key: {"index": key, "as_of": "2026-12-25", "rows": rows, "failed": 0})
    at = AppTest.from_string("from stock_research import sidebar_tools\nsidebar_tools._shares_tab()")
    at.session_state["scan_view"] = "By industry"
    at.run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert text.index("#### IT") < text.index("#### Power") and "2 of 3 safe" in text and "1 of 1 safe" in text
    buttons = " ".join(b.label for b in at.button)                    # each safe share is a button that opens its full analysis
    assert "IT1" in buttons and "IT3" not in buttons and "rough guide" in text


def test_the_copy_button_copies_the_clicked_rows_symbol(monkeypatch):
    from stock_research import sidebar_tools
    import streamlit as st
    copied = []
    monkeypatch.setattr(sidebar_tools, "copy_text", lambda text: copied.append(text) or True)
    st.session_state["scan_table_copy"] = {"row": 1, "label": "TCS"}
    sidebar_tools._on_copy("scan_table_copy", ["ITC", "TCS", "INFY"])
    assert copied == ["TCS"]


def test_the_scan_call_sees_the_same_investor_checks_as_the_card(monkeypatch):     # 9
    from stock_research import annual_results, checklists, verdict
    monkeypatch.setattr(market_data, "load_prices", lambda s: rising_prices())
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {"sector": "Industrials"})
    monkeypatch.setattr(fundamentals, "analyse_stock", lambda s, sec, man: {"quality": {"score": 72}, "red_flags": [],
                                                                             "metrics": [{"metric": "roe", "value": 0.2}]})
    monkeypatch.setattr(valuation, "fair_value", lambda s, p, k, **kw: {"ok": False, "why": "x"})
    monkeypatch.setattr(annual_results, "history", lambda s, **kw: __import__("pandas").DataFrame())
    seen = []
    real = verdict.decide
    monkeypatch.setattr(verdict, "decide", lambda card: seen.append(card) or real(card))
    scanner.check({"symbol": "ABC", "name": "Abc", "industry": "x"}, refresh=False)
    ck = seen[0]["checklists"]
    assert set(ck) == {"buffett", "coffee_can"} and ck["coffee_can"]["label"] == "no yearly results"


def test_every_member_is_listed_by_default_including_unreadable_ones(monkeypatch):
    from streamlit.testing.v1 import AppTest
    good = {"symbol": "ABC", "name": "Abc", "industry": "x", "error": None, "passed": 3, "out_of": 3, "strong": True, "fair": True,
            "rising": True, "score": 80, "price": 100.0, "fair_value": 120.0, "return_1y": 0.2, "short_call": "Invest", "long_call": "Invest",
            "long_hold": "5+ years"}
    weak = good | {"symbol": "WEAK", "passed": 1}
    new = {"symbol": "NEWCO", "name": "Newco", "industry": "y", "error": "ValueError: less than 210 days of prices"}
    broke = {"symbol": "ODD", "name": "Odd", "industry": "z", "error": "KeyError: 'close'"}
    monkeypatch.setattr(scanner, "latest", lambda key: {"index": key, "as_of": "2026-12-30", "rows": [good, weak, new, broke], "failed": 2})
    at = AppTest.from_string("from stock_research import sidebar_tools\nsidebar_tools._shares_tab()").run()
    assert not at.exception
    df = at.dataframe[0].value
    assert list(df["Share"]) == ["ABC", "WEAK", "NEWCO", "ODD"]                                  # all members, unreadable last
    acts = dict(zip(df["Share"], df["Action"]))
    assert acts["NEWCO"] == "Too new: under 210 days of prices" and acts["ODD"] == "Could not be read"
    at.toggle(key="scan_passing_only").set_value(True).run()
    assert list(at.dataframe[0].value["Share"]) == ["ABC"]
