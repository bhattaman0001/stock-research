"""Door 3's page, "Grow long-term" (Plan 22). Frames are real-shaped; momentum_status is patched with its real keys."""

import pytest
from streamlit.testing.v1 import AppTest

from stock_research import market_data, tested
from tests.test_door_grow import REC, _frames

SCRIPT = "from stock_research import grow_view\ngrow_view.page_grow()"


@pytest.fixture(autouse=True)
def data(monkeypatch):
    tested._RANKS.clear()
    frames = _frames()
    monkeypatch.setattr(tested, "_saved_universe", lambda: frames)
    monkeypatch.setattr(tested, "record", lambda: REC)
    monkeypatch.setattr(market_data, "load_prices", lambda s, *a, **k: frames["S00"])
    monkeypatch.setattr(tested, "momentum_status", lambda f, n: {})
    return frames


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [i.body for i in at.info]
                    + [w.body for w in at.warning])


def test_page_shows_verdict_swap_dates_and_picks_table():
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    t = _text(at)
    assert not at.exception and "9.3% a year vs the Nifty's 8.7%" in t and "uncertain" in t
    assert "next swap 2027-06-30" in t and "prices to 2027-06-01" in t and "if the swap were today" in t.lower()
    df = next(d.value for d in at.dataframe if "Rank" in d.value.columns)
    assert {"Rank", "Share", "6-month", "12-month", "Price", "Shares", "Amount"} <= set(df.columns)
    assert "not a licensed advisor" in t and "never places orders" in t


def test_changing_money_changes_n_and_quantities():
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    small = len(next(d.value for d in at.dataframe if "Rank" in d.value.columns))
    at.number_input(key="door3_capital").set_value(1_000_000).run()
    big = next(d.value for d in at.dataframe if "Rank" in d.value.columns)
    assert len(big) >= small and len(big) <= 30


def test_too_little_money_shows_the_note_and_no_table():
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.number_input(key="door3_capital").set_value(10_000).run()
    t = _text(at)
    assert not at.exception and ("costs more than" in t or "Closest whole-share version" in t)   # the planner (Plan 24)


def test_paper_portfolio_summary_when_started(monkeypatch):
    monkeypatch.setattr(tested, "momentum_status", lambda f, n: {
        "started": "2026-12-31", "holdings": [{"symbol": "S39", "qty": 3, "price": 3900.0, "day": "2026-12-31", "last": 4000.0, "gain": 0.0256}],
        "cash": 1000.0, "value": 13000.0, "ret": 0.03, "nifty_ret": 0.01, "next_rebalance": "2027-06-30"})
    t = _text(AppTest.from_string(SCRIPT, default_timeout=30).run())
    assert "Your paper momentum portfolio" in t and "+3.0%" in t and "Nifty +1.0%" in t


def test_page_never_changes_the_paper_book(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the page must never change the paper book")
    for name in ("momentum_start", "momentum_check", "rebalance"):
        monkeypatch.setattr(tested, name, boom)
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    assert not at.exception


def test_a_mentor_answer_is_dropped_when_the_amount_changes(monkeypatch):
    from stock_research import app
    seen = []
    monkeypatch.setattr(app, "_question_answer", lambda t, model, subject: seen.append(subject["notes"][2]))
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.button(key="door3_ask").click().run()
    assert at.session_state["door3_turn"]["about"]
    at.number_input(key="door3_capital").set_value(1_000_000).run()
    assert "door3_turn" not in at.session_state                    # the old answer was about another amount


def test_the_grow_mentor_uses_the_installed_model(monkeypatch):
    from stock_research import app, assistant
    used = []
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(app, "_question_answer", lambda t, model, subject: used.append(model))
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.button(key="door3_ask").click().run()
    assert used and used[-1] == "gemma4:12b"


# ---- the small-amount planner on the page (Plan 24)

def test_ten_rupees_says_nothing_fits_yet():
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.number_input(key="door3_capital").set_value(10).run()
    assert not at.exception and "Nothing fits yet" in _text(at) and not [d for d in at.dataframe if "Rank" in d.value.columns]


def test_a_thousand_shows_the_plan_label_costs_and_table():
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.number_input(key="door3_capital").set_value(1000).run()
    t = _text(at)
    assert "Closest whole-share version of the tested portfolio" in t and "Selling these later costs about" in t
    assert any("Rank" in d.value.columns for d in at.dataframe)


def test_the_box_accepts_ten_rupees():
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    assert at.number_input(key="door3_capital").min == 10


def test_fifty_thousand_keeps_todays_behaviour():
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.number_input(key="door3_capital").set_value(50_000).run()
    assert "Closest whole-share version" not in _text(at)


def test_planner_caption_and_mentor_notes_describe_the_real_plan(monkeypatch):
    from stock_research import app
    notes = []
    monkeypatch.setattr(app, "chosen_model", lambda: "m")
    monkeypatch.setattr(app, "_question_answer", lambda t, model, subject: notes.extend(subject["notes"]))
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.number_input(key="door3_capital").set_value(1000).run()
    assert "Equal money in each share" not in _text(at) and "as even as your amount allows" in _text(at)
    at.button(key="door3_ask").click().run()
    joined = " ".join(notes)
    assert "Closest whole-share version" in joined and "Selling these later costs" in joined and " each." not in joined
