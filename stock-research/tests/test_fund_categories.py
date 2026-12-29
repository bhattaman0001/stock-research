"""The Mutual funds tab of Find investments: every category is visible at once, one click picks it."""

from streamlit.testing.v1 import AppTest

from stock_research import discover, fund_rank


def _app(monkeypatch):
    monkeypatch.setattr(fund_rank, "rank_category", lambda cat, force=False: {"computed_at": "2026-12-29T18:00:00", "category": cat})
    monkeypatch.setattr(discover, "funds", lambda cat, rank_fn=None: [
        {"name": f"{cat} Fund A", "rank": 1, "of": 9, "score": 80.0, "return_3y": 0.15, "worst_fall": -0.2, "call": "Invest", "code": 1}])
    def run():
        from stock_research import sidebar_tools
        sidebar_tools._funds_tab()
    return AppTest.from_function(run, default_timeout=30)


def test_every_category_is_a_visible_pill_not_a_dropdown(monkeypatch):
    at = _app(monkeypatch).run()
    assert not at.exception and not at.selectbox
    assert list(at.pills(key="disc_cat").options) == list(fund_rank.CATEGORIES)
    assert at.pills(key="disc_cat").value == "Large Cap"


def test_clicking_a_category_shows_its_funds(monkeypatch):
    at = _app(monkeypatch).run()
    at.pills(key="disc_cat").set_value("Small Cap").run()
    assert "Small Cap Fund A" in at.dataframe[0].value.to_string()
