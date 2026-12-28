"""The IPO window's reading part: the scan button, its progress, and the offer-document section."""

import json
from contextlib import closing

from streamlit.testing.v1 import AppTest

from stock_research import reading, report


def _app(symbol="OSWAL"):
    def run(symbol):
        from stock_research import sidebar_tools
        sidebar_tools._ipo_reading_button()
        sidebar_tools._ipo_reading_view(symbol)
    return AppTest.from_function(run, kwargs={"symbol": symbol}, default_timeout=30)


def _save(key, point):
    s = {"good": [], "bad": [point], "notice": [], "watch": [], "tone": {"word": "cautious", "line": "x"}}
    with closing(reading._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO share_readings VALUES (?, ?, ?, ?, ?)", (key, reading._model(), "2026-12-28T10:00:00", json.dumps(s), "[]"))


def test_ipo_window_has_read_button():
    at = _app().run()
    assert any(b.label == "Read IPO documents" for b in at.button)


def test_ipo_detail_shows_offer_document_section_when_read():
    _save("IPO:OSWAL", {"text": "57% of revenue from top ten customers", "quote": "q", "doc": "RHP", "page": 30})
    at = _app().run()
    md = " ".join(m.value for m in at.markdown)
    assert "What the offer document and news say" in md
    assert at.table and "RHP, p. 30" in at.table[0].value.to_string()


def test_ipo_detail_says_not_read_yet_otherwise():
    at = _app("NEW").run()
    assert any("Not read yet: use Read IPO documents" in c.value for c in at.caption)


def test_busy_message_when_job_running(monkeypatch):
    import threading
    gate = threading.Event()
    reading.start(["ITC"], one=lambda s, ask=None, progress=None: gate.wait(5))
    try:
        at = _app().run()
        at.button(key="ipo_read").click().run()
        assert any("already reading" in w.value.lower() for w in at.warning)
    finally:
        gate.set()


def test_reading_section_heading_and_empty_note_can_be_set():
    sec = report.reading_section({"reading": None}, heading="What the offer document and news say", empty="Not read yet: use Read IPO documents.")
    assert sec["heading"] == "What the offer document and news say" and sec["note"].startswith("Not read yet: use Read IPO documents")
