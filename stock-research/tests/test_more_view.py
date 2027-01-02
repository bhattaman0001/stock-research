"""The More page: every other tool, one section at a time (Plan 23). The tools themselves are tested in their own files."""

import pytest
from streamlit.testing.v1 import AppTest

from stock_research import more_view

SCRIPT = "from stock_research import more_view\nmore_view.page_more()"
DIALOGS = ("_holdings_dialog", "_discover_dialog", "_ipo_dialog", "_practice_dialog", "_swing_dialog")


@pytest.fixture
def opened(monkeypatch):
    calls = []
    for name in DIALOGS:
        monkeypatch.setattr(more_view, name, lambda n=name: calls.append(n))
    for name in ("_my_money", "_my_journal", "_track_record", "_reading_tool"):
        monkeypatch.setattr(more_view, name, lambda n=name: more_view.st.caption(f"[{n}]"))
    return calls


def _keys(at):
    return {b.key for b in at.button}


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])


def test_more_shows_one_section_at_a_time(opened):
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    assert "open_holdings" in _keys(at) and "open_ipos" not in _keys(at)
    for part in ("[_my_money]", "[_my_journal]", "[_track_record]"):
        assert part in _text(at), part


def test_each_section_has_its_tools(opened):
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.segmented_control(key="more_section").set_value("Find investments").run()
    assert {"open_discover", "open_ipos"} <= _keys(at) and "[_reading_tool]" in _text(at)
    at.segmented_control(key="more_section").set_value("Research lab").run()
    assert {"open_practice", "open_swing"} <= _keys(at) and "including the strategies that failed" in _text(at)


def test_buttons_open_their_dialogs(opened):
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.button(key="open_holdings").click().run()
    at.segmented_control(key="more_section").set_value("Research lab").run()
    at.button(key="open_practice").click().run()
    assert opened == ["_holdings_dialog", "_practice_dialog"]


def test_a_reopen_flag_opens_its_dialog_in_its_section(opened):
    at = AppTest.from_string(SCRIPT, default_timeout=30)
    at.session_state["reopen_swing"] = True
    at.run()
    assert opened == ["_swing_dialog"] and at.segmented_control(key="more_section").value == "Research lab"
    assert "reopen_swing" not in at.session_state


def test_more_caption_has_the_disclaimer(opened):
    assert "not a licensed advisor" in _text(AppTest.from_string(SCRIPT, default_timeout=30).run())
