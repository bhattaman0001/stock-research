"""Find investments tabs: every listed name in one sortable list, with a line saying how many the source lists."""

from streamlit.testing.v1 import AppTest

from stock_research import discover
from tests.test_discover import ETF_ROWS


def _tab(name):
    def run(name):
        from stock_research import sidebar_tools
        getattr(sidebar_tools, name)()
    return AppTest.from_function(run, args=(name,), default_timeout=30).run()


def _captions(at):
    return " ".join(c.value for c in at.caption)


def test_etf_tab_lists_every_etf_and_says_how_many(monkeypatch):
    from stock_research import market_data, sidebar_tools
    monkeypatch.setattr(market_data, "_nse_etf_rows", lambda: ETF_ROWS)
    sidebar_tools._etf_list.clear()
    at = _tab("_etfs_tab")
    assert not at.exception
    df = at.dataframe[0].value
    assert len(df) == len(ETF_ROWS) and {"ETF", "Group", "Traded today (₹ cr)", "1-year return", "Call"} <= set(df.columns)
    assert df["1-year return"].dtype.kind == "f"
    assert f"NSE lists {len(ETF_ROWS)} ETFs: all {len(ETF_ROWS)} shown (1 thinly traded" in _captions(at)


def test_bond_tab_lists_every_a_to_aaa_bond_and_counts_the_rest(monkeypatch):
    from datetime import date
    from stock_research import sidebar_tools
    rows = [{"symbol": f"B{i}", "name": "Same Issuer Ltd", "series": "AA", "rating": "AA", "ytm": 0.09, "after_tax": 6.2, "spread": 0.02,
             "matures": date(2029, 6, 25), "minimum": 1000.0, "traded": 2000.0 if i == 0 else 5e5, "thin": i == 0, "call": "Wait" if i == 0 else "Buy"}
            for i in range(3)]
    monkeypatch.setattr(discover, "bonds", lambda slab, gsec: {"rows": rows, "left_out": {"below_a": 4, "unrated": 2, "high_yield": 1, "maturing": 3}})
    sidebar_tools._bond_list.clear()
    def run():
        from stock_research import sidebar_tools
        sidebar_tools._bonds_tab(30.0, 0.07)
    at = AppTest.from_function(run, default_timeout=30).run()
    assert not at.exception
    df = at.dataframe[0].value
    assert len(df) == 3 and {"Borrower", "Rating", "Yield", "After your tax", "Traded today (₹ lakh)", "Call"} <= set(df.columns)
    assert df["Yield"].dtype.kind == "f"
    t = _captions(at)
    assert "3 rated A to AAA shown: 2 traded well today, 1 thinly, 0 not at all" in t and "4 rated below A" in t and "3 maturing within 3 months" in t


def test_schemes_tab_shows_lock_and_the_sgbs(monkeypatch):
    from datetime import date
    from stock_research import sidebar_tools
    monkeypatch.setattr(discover, "sgbs", lambda: {"day": date(2026, 12, 29), "rows": [
        {"symbol": "SGBAPR28I", "price": 12441.84, "traded": 1193000.0, "thin": False, "matures": "Apr 2028"}]})
    sidebar_tools._sgb_list.clear()
    def run():
        from stock_research import sidebar_tools
        sidebar_tools._schemes_tab(30.0, 0.07)
    at = AppTest.from_function(run, default_timeout=30).run()
    assert not at.exception
    schemes = at.dataframe[0].value
    assert "Post Office Savings Account" in set(schemes["Scheme"]) and "RBI Floating Rate Savings Bonds" in set(schemes["Scheme"])
    assert "none (withdraw any time)" in set(schemes["Locked for"])
    assert "SGBAPR28I" in set(at.dataframe[1].value["Bond"]) and "1 Sovereign Gold Bond" in _captions(at)


def test_savings_account_verdict_has_no_lock():
    from stock_research import fixed_income, verdict
    v = verdict.scheme_decide(fixed_income.SCHEMES["posa"], 30.0, 0.07)
    assert any("No lock" in r for r in v["reasons"]) and "1 years" not in v["hold"]


def test_reits_tab_counts_every_trust(monkeypatch):
    rows = [{"symbol": f"T{i}", "name": f"Trust {i}", "kind": "REIT" if i < 2 else "InvIT", "yield": 0.07, "payout_of_cash": 0.9,
             "debt_to_assets": 0.3, "traded": 5e6 if i == 0 else 5e7, "thin": i == 0, "call": "Wait"} for i in range(5)]
    discover.save_reits(rows, at="2026-12-29 18:00")
    def run():
        from stock_research import sidebar_tools
        sidebar_tools._reits_tab(0.07)
    at = AppTest.from_function(run, default_timeout=30).run()
    assert not at.exception and len(at.dataframe[0].value) == 5
    assert "NSE lists 5 REITs and InvITs (2 REITs, 3 InvITs): all 5 shown (1 thinly traded)" in _captions(at)


# ---- copy buttons instead of click-to-open

def test_copy_text_puts_it_on_the_clipboard():
    from stock_research import sidebar_tools
    calls = []
    assert sidebar_tools.copy_text("ITC", run=lambda cmd, **kw: calls.append((cmd, kw["input"]))) is True
    assert calls == [(["pbcopy"], b"ITC")]


def test_copy_text_says_false_when_it_cannot():
    from stock_research import sidebar_tools
    def boom(cmd, **kw):
        raise FileNotFoundError("pbcopy")
    assert sidebar_tools.copy_text("ITC", run=boom) is False


def test_tables_lead_with_a_copy_column_and_names_no_longer_open_anything(monkeypatch):
    from stock_research import market_data, sidebar_tools
    monkeypatch.setattr(market_data, "_nse_etf_rows", lambda: ETF_ROWS)
    sidebar_tools._etf_list.clear()
    df = _tab("_etfs_tab").dataframe[0].value
    assert df.columns[0] == "ETF" and "Copy" not in df.columns                       # the symbol column is itself the copy button
    assert set(df["ETF"]) == {r["symbol"] for r in ETF_ROWS}
    assert not hasattr(sidebar_tools, "_open_full") and not hasattr(sidebar_tools, "_clickable")



def test_a_table_whose_name_differs_from_the_copied_symbol_keeps_a_copy_column(monkeypatch):
    from datetime import date
    from stock_research import sidebar_tools
    rows = [{"symbol": "B1", "name": "Same Issuer Ltd", "series": "AA", "rating": "AA", "ytm": 0.09, "after_tax": 6.2, "spread": 0.02,
             "matures": date(2029, 6, 25), "minimum": 1000.0, "traded": 5e5, "thin": False, "call": "Buy"}]
    monkeypatch.setattr(discover, "bonds", lambda slab, gsec: {"rows": rows, "left_out": {}})
    sidebar_tools._bond_list.clear()
    def run():
        from stock_research import sidebar_tools
        sidebar_tools._bonds_tab(30.0, 0.07)
    df = AppTest.from_function(run, default_timeout=30).run().dataframe[0].value
    assert list(df.columns[:2]) == ["Copy", "Borrower"] and df["Copy"].iloc[0] == "B1"


def test_shares_are_the_first_tab_of_find_investments_and_find_shares_is_gone():
    import inspect
    from stock_research import app, sidebar_tools
    src = inspect.getsource(sidebar_tools._discover_dialog)
    assert '"Shares"' in src and src.index('"Shares"') < src.index('"Bonds"')
    assert not hasattr(sidebar_tools, "_scanner_dialog") and "open_scanner" not in inspect.getsource(app)
