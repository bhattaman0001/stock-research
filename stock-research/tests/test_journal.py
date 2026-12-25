from datetime import date

import pandas as pd
import pytest

from stock_research import config, journal


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")


def prices(start_price, later_price):
    idx = pd.to_datetime(["2026-01-05", "2026-07-06", "2027-01-05"])
    return pd.Series([start_price, (start_price + later_price) / 2, later_price], index=idx)


def test_a_decision_is_kept_with_the_app_call_of_that_moment(db):
    journal.note("share", "TCS", "Tata Consultancy Services", "Bought", 2475.0, amount=40_000, reason="strong business",
                 app_call="Buy now", app_hold="3-5 years", made=date(2026, 1, 5))
    e = journal.entries()[0]
    assert (e["action"], e["price"], e["amount"], e["app_call"], e["reason"]) == ("Bought", 2475.0, 40_000.0, "Buy now", "strong business")


def test_decisions_are_scored_when_due_and_compared_with_the_app(db):
    journal.note("share", "AAA", "A", "Bought", 100.0, app_call="Buy now", made=date(2026, 1, 5))
    journal.note("share", "BBB", "B", "Skipped", 100.0, app_call="Buy now", made=date(2026, 1, 5))
    journal.note("bond", "navi finserv", "Navi NCD", "Bought", 10_000.0, app_call="Buy a small part", made=date(2026, 1, 5))
    series = {"AAA": prices(100, 120), "BBB": prices(100, 130)}
    n = journal.check_due(today=date(2027, 1, 10), price_fn=lambda kind, ident: series.get(ident))
    assert n == 4                                                       # 2 priced entries x (6 and 12 months); the bond is not scored
    card = journal.scorecard()
    assert (card["you"]["right"], card["you"]["of"], card["app"]["right"], card["app"]["of"]) == (2, 4, 4, 4)   # skipping BBB was wrong twice
    assert card["unscored"] == 1


def test_a_buy_call_from_the_app_counts_as_right_when_the_price_rose():
    assert journal.right("Bought", 0.1) and not journal.right("Bought", -0.1)
    assert journal.right("Skipped", -0.05) and not journal.right("Skipped", 0.05)
    assert journal.right("Sold", -0.05) and journal.app_right("Avoid", -0.05) and journal.app_right("Buy now", 0.1)
    assert journal.app_right("Wait", 0.1) is None                          # 'wait' says neither


def test_waiting_counts_entries_not_yet_fully_checked(db):
    journal.note("share", "AAA", "Same Ltd", "Bought", 100.0, made=date(2026, 1, 5))
    journal.note("share", "AAA", "Same Ltd", "Bought", 100.0, made=date(2026, 12, 1))
    journal.check_due(today=date(2026, 7, 10), price_fn=lambda k, i: prices(100, 120))
    assert journal.scorecard()["waiting"] == 2           # the first has its 12-month check left, the second both
    journal.check_due(today=date(2027, 1, 10), price_fn=lambda k, i: prices(100, 120))
    assert journal.scorecard()["waiting"] == 1


def test_a_decision_can_be_noted_from_a_share_card_and_shows_in_my_journal(db, monkeypatch):
    from streamlit.testing.v1 import AppTest
    script = ("from stock_research import app\n"
              "app._note_decision('share', 'TCS', 'Tata Consultancy Services', 2475.0, 'Buy now', '3-5 years', key='t1')\n"
              "with app.st.sidebar:\n    app._my_journal()")
    at = AppTest.from_string(script, default_timeout=30).run()
    at.radio(key="jn_action_t1").set_value("Bought")
    at.number_input(key="jn_amount_t1").set_value(40_000.0)
    at.text_input(key="jn_reason_t1").set_value("strong business at a fair price")
    next(b for b in at.get("form_submit_button") if b.label == "Save").click().run()
    assert not at.exception and journal.entries()[0]["reason"] == "strong business at a fair price"
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "Tata Consultancy Services" in text and "Bought" in text and "waiting" in text.lower()
