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
