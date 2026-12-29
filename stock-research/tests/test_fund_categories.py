"""The Mutual funds tab of Find investments: every ranked fund of every category in one sortable list."""

from streamlit.testing.v1 import AppTest

from stock_research import fund_rank


OLD_ELEVEN = ["Large Cap", "Flexi Cap", "Large & Mid Cap", "Mid Cap", "Small Cap", "ELSS (tax saving)", "Nifty 50 Index",
              "Aggressive Hybrid", "Balanced Advantage", "Short Duration Debt", "Corporate Bond"]


def _ranked(cat, n=2):
    rows = [{"code": i, "name": f"{cat} Fund {i}", "rank": i, "score": 90.0 - i, "cagr3": 0.15, "max_drawdown": -0.2} for i in range(1, n + 1)]
    return {"category": cat, "computed_at": "2026-12-29T18:00:00", "count": n, "rows": rows}


def _app(monkeypatch, saved):
    monkeypatch.setattr(fund_rank, "cached", lambda cat: saved.get(cat))
    monkeypatch.setattr(fund_rank, "categories", lambda: OLD_ELEVEN)
    def run():
        from stock_research import sidebar_tools
        sidebar_tools._funds_tab()
    return AppTest.from_function(run, default_timeout=30)


def test_one_list_of_every_saved_fund_with_its_category(monkeypatch):
    saved = {"Large Cap": _ranked("Large Cap", 3), "Small Cap": _ranked("Small Cap", 2)}
    at = _app(monkeypatch, saved).run()
    assert not at.exception and not at.selectbox and not at.pills
    df = at.dataframe[0].value
    assert len(df) == 5 and set(df["Category"]) == {"Large Cap", "Small Cap"}
    assert {"Fund", "Category", "Rank", "Of", "Score", "3-year return", "Worst fall", "Call"} <= set(df.columns)


def test_unranked_categories_are_named(monkeypatch):
    at = _app(monkeypatch, {"Large Cap": _ranked("Large Cap")}).run()
    text = " ".join(c.value for c in at.caption)
    assert "Not ranked yet" in text and "Small Cap" in text and "ELSS (tax saving)" in text


def test_cached_reads_any_age_and_none_when_missing(tmp_path, monkeypatch):
    import json
    from contextlib import closing
    with closing(fund_rank._connect()) as conn, conn:
        conn.execute("INSERT INTO fund_rank VALUES (?, ?, ?)", ("Mid Cap", "2020-01-01T10:00:00", json.dumps([{"code": 1}])))
    assert fund_rank.cached("Mid Cap")["count"] == 1 and fund_rank.cached("Small Cap") is None


def test_find_investments_is_the_dialog_not_the_funds_tab():
    from stock_research import sidebar_tools
    assert hasattr(sidebar_tools._discover_dialog, "__wrapped__") and not hasattr(sidebar_tools._funds_tab, "__wrapped__")


def test_numbers_sort_as_numbers(monkeypatch):
    saved = {"Large Cap": _ranked("Large Cap", 3)}
    saved["Large Cap"]["rows"][0]["score"] = 100.0
    df = _app(monkeypatch, saved).run().dataframe[0].value
    assert df["Score"].dtype.kind == "f" and df["3-year return"].dtype.kind == "f" and df["Rank"].dtype.kind == "i"


def test_scan_again_ranks_every_category_in_the_background(monkeypatch):
    started = []
    monkeypatch.setattr(fund_rank, "rank_all_start", lambda **kw: started.append(1) or True)
    monkeypatch.setattr(fund_rank, "rank_all_status", lambda: {"running": True, "done": 3, "total": 43, "current": "Gilt", "failed": {}})
    at = _app(monkeypatch, {"Large Cap": _ranked("Large Cap")}).run()
    at.button(key="disc_funds_again").click().run()
    assert started == [1] and not at.exception
    assert any("3 of 43" in p.text for p in at.get("progress")) or "3 of 43" in " ".join(c.value for c in at.caption)
