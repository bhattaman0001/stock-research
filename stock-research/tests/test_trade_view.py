"""Door 2's page, "Find a trade" (Plan 21). Records are saved through the real functions; the clock is door_trade._now."""

from datetime import datetime

import pytest
from streamlit.testing.v1 import AppTest

from stock_research import door_trade as dt, swing_view
from tests.test_door_trade import PICK, _book, _save_picks, _save_rules_verdict, _save_setup_stats

SCRIPT = "from stock_research import trade_view\ntrade_view.page_trade()"


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(swing_view, "_settle_daily", lambda: None)


def _at(monkeypatch, now):
    monkeypatch.setattr(dt, "_now", lambda: now)
    return AppTest.from_string(SCRIPT, default_timeout=30).run()


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [w.body for w in at.warning]
                    + [i.body for i in at.info] + [s.body for s in at.success] + [str(x.value) for x in at.metric]
                    + [x.label for x in at.metric])


def test_intraday_shows_one_share_with_plan_banner_and_log_button(monkeypatch):
    _book(); _save_rules_verdict("nothing passed")
    at = _at(monkeypatch, datetime(2026, 12, 31, 8, 30))
    t = _text(at)
    assert not at.exception and "I1" in t and "Yesterday's high breakout" in t and "lost money in testing" in t
    assert {"Entry", "Stop", "Target (1:3)", "Qty", "Max loss"} <= {m.label for m in at.metric}
    assert not at.button(key="door2_log_intraday").disabled
    assert "not a licensed advisor" in t and "real fill price" in t


def test_working_out_expander_holds_the_lines(monkeypatch):
    _book()
    at = _at(monkeypatch, datetime(2026, 12, 31, 8, 30))
    box = next(e for e in at.expander if e.label == "How these were worked out")
    assert "a share" in " ".join(m.value for m in box.markdown)


def test_log_button_logs_before_0915_and_then_shows_logged(monkeypatch):
    from stock_research import practice
    _book()
    at = _at(monkeypatch, datetime(2026, 12, 31, 9, 14, 59))
    at.button(key="door2_log_intraday").click().run()
    assert len(practice.logged()) == 1 and "Logged" in _text(at)


def test_log_button_is_disabled_after_0915_with_the_reason(monkeypatch):
    _book()
    at = _at(monkeypatch, datetime(2026, 12, 31, 9, 15))
    assert at.button(key="door2_log_intraday").disabled and "Logging closed at 09:15" in _text(at)


def test_swing_shows_the_3r_target_and_stale_notice(monkeypatch):
    _save_picks(PICK); _save_setup_stats("vcp", False)
    at = _at(monkeypatch, datetime(2027, 1, 5, 18, 0))
    at.segmented_control(key="door2_style").set_value("Swing").run()
    t = _text(at)
    assert "4,428.50" in t and "These setups are from 2026-12-31" in t and "Lost money in its 10-year test" in t


def test_not_planned_yet_offers_plan_today(monkeypatch):
    at = _at(monkeypatch, datetime(2026, 12, 31, 8, 30))
    assert any(b.key == "door2_plan_today" for b in at.button)


def test_no_swing_picks_offers_find_todays_setups(monkeypatch):
    at = _at(monkeypatch, datetime(2026, 12, 31, 18, 0))
    at.segmented_control(key="door2_style").set_value("Swing").run()
    assert any(b.key == "door2_find_setups" for b in at.button)


def test_the_page_starts_the_daily_swing_settling(monkeypatch):
    called = []
    monkeypatch.setattr(swing_view, "_settle_daily", lambda: called.append(1))
    _at(monkeypatch, datetime(2026, 12, 31, 18, 0))
    assert called


def test_an_old_2r_plan_is_labelled_1_to_2(monkeypatch):
    import json
    from contextlib import closing
    from stock_research import practice
    _book()
    with closing(practice._connect()) as conn, conn:            # plans made before Door 2 have no rr: they are 2R
        for pid, plan in conn.execute("SELECT id, plan FROM practice_plans WHERE kind='intraday'").fetchall():
            p = json.loads(plan)
            p.pop("rr")
            p["target"] = round(p["level"] + 2 * (p["level"] - p["stop"]), 2) if p.get("level") is not None else None
            conn.execute("UPDATE practice_plans SET plan = ? WHERE id = ?", (json.dumps(p), pid))
    at = _at(monkeypatch, datetime(2026, 12, 31, 8, 30))
    labels = {m.label for m in at.metric}
    assert "Target (1:2)" in labels and "Target (1:3)" not in labels
    box = next(e for e in at.expander if e.label == "How these were worked out")
    assert "entry + 2 × risk" in " ".join(m.value for m in box.markdown)


def test_a_mentor_answer_is_dropped_when_the_card_changes(monkeypatch):
    from stock_research import app
    monkeypatch.setattr(app, "_question_answer", lambda t, model, subject: None)
    _book()
    at = _at(monkeypatch, datetime(2026, 12, 31, 8, 30))
    at.button(key="door2_ask_intraday").click().run()
    at.session_state["door2_turn_intraday"]["about"] = "2026-12-30|OTHER|pdh"      # as if asked about another day's card
    at.run()
    assert "door2_turn_intraday" not in at.session_state


def test_the_mentor_uses_the_installed_model_without_the_settings_box(monkeypatch):
    from stock_research import app, assistant
    used = []
    monkeypatch.setattr(assistant, "chat_models", lambda: ["qwen2.5:7b-instruct", "gemma4:12b"])
    monkeypatch.setattr(app, "_question_answer", lambda t, model, subject: used.append(model))
    _book()
    at = _at(monkeypatch, datetime(2026, 12, 31, 8, 30))            # this page has no Settings box: no ask_model set
    at.button(key="door2_ask_intraday").click().run()
    assert used and used[-1] == "gemma4:12b"
