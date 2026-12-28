"""Reading open and upcoming IPOs (offer document + news) in the same background job as shares."""

import json
import threading
import time

from stock_research import ipo, ipo_reading, news, reading, rhp, storage


def _wait():
    for _ in range(300):
        if not reading.status()["running"]:
            return
        time.sleep(0.02)


ISSUES = [{"symbol": "OSWAL", "series": "EQ", "segment": "Mainboard", "status": "Open", "company": "Oswal Cables Limited"},
          {"symbol": "SOON", "series": "SME", "segment": "SME", "status": "Upcoming", "company": "Soon Ltd"},
          {"symbol": "OLD", "series": "EQ", "segment": "Mainboard", "status": "Closed", "company": "Old Ltd"}]


def _ask(model, messages, schema):
    text = messages[-1]["content"]
    doc = text.split("\n", 1)[0].removeprefix("Document: ")
    if "top ten customers" in text and "[p. 30]" in text:
        return {"bad": [{"text": "57% of revenue from top ten customers", "quote": "over 57% of our revenue came from our top ten customers",
                         "doc": doc, "page": 30}], "tone": {"word": "cautious", "line": "Risks stated plainly"}}
    if "Points:" in text:
        return json.loads(text.split("Points:", 1)[1])
    return {}


def _rhp_stored(symbol="OSWAL"):
    body = "[p. 30]\n1. Over 57% of our revenue came from our top ten customers.\n\n[p. 117]\nOBJECTS OF THE OFFER\nNew plant at Jaipur."
    storage.add_document(rhp.key(symbol), "rhp", "RHP", "", "https://x/RHP.zip", "NSE", body)


def test_targets_are_open_and_upcoming_only(monkeypatch):
    monkeypatch.setattr(ipo, "issues", lambda get=None: ISSUES)
    assert [t["key"] for t in ipo_reading.targets()] == ["IPO:OSWAL", "IPO:SOON"]


def test_start_uses_given_reader():
    seen = []
    assert reading.start(["A", "B"], one=lambda s, ask=None, progress=None: seen.append(s)) is True
    _wait()
    assert seen == ["A", "B"] and reading.status()["done"] == 2


def test_ipo_start_refused_while_share_job_runs(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(reading, "_read_one", lambda symbol, ask=None, progress=None: gate.wait(2))
    monkeypatch.setattr(ipo, "issues", lambda get=None: ISSUES)
    assert reading.start(["ITC"]) is True
    assert ipo_reading.start() is False
    gate.set(); _wait()


def test_read_one_saves_under_ipo_key_with_rhp_citations(monkeypatch):
    monkeypatch.setattr(ipo, "issues", lambda get=None: ISSUES)
    monkeypatch.setattr(ipo, "detail", lambda symbol, series="EQ", get=None: {"rhp": "https://x/RHP.zip"})
    monkeypatch.setattr(news, "google_news", lambda symbol, name, days=30: 0)
    _rhp_stored()
    ipo_reading.read_one("IPO:OSWAL", ask=_ask)
    have = reading.latest("IPO:OSWAL")
    assert have["summary"]["bad"][0]["doc"] == "RHP" and have["summary"]["bad"][0]["page"] == 30
    assert reading.latest("OSWAL") is None                       # never mixed with the share after it lists


def test_read_one_saves_nothing_when_no_document_and_no_news(monkeypatch):
    monkeypatch.setattr(ipo, "issues", lambda get=None: ISSUES)
    monkeypatch.setattr(ipo, "detail", lambda symbol, series="EQ", get=None: {"rhp": None})
    monkeypatch.setattr(news, "google_news", lambda symbol, name, days=30: 0)
    import pytest
    with pytest.raises(RuntimeError):
        ipo_reading.read_one("IPO:SOON", ask=_ask)
    assert reading.latest("IPO:SOON") is None


def test_a_failed_download_is_an_error_and_the_job_goes_on(monkeypatch):
    monkeypatch.setattr(ipo, "issues", lambda get=None: ISSUES)
    monkeypatch.setattr(ipo, "detail", lambda symbol, series="EQ", get=None: {"rhp": "https://x/RHP.zip"})
    monkeypatch.setattr(news, "google_news", lambda symbol, name, days=30: 0)
    _rhp_stored("SOON")                                           # OSWAL's download fails (tests are offline); SOON is stored
    assert ipo_reading.start(ask=_ask) is True
    _wait()
    st = reading.status()
    assert st["done"] == 2 and any("OSWAL" in e for e in st["errors"])


def test_an_sme_prospectus_link_is_used_when_there_is_no_rhp():
    assert ipo.document_link({"Prospectus": "https://x/P.zip"}) == "https://x/P.zip"
    assert ipo.document_link({"Red Herring Prospectus": "https://x/R.zip", "Prospectus": "https://x/P.zip"}) == "https://x/R.zip"
    assert ipo.document_link({"Red Herring Prospectus": "-"}) is None


def test_no_offer_document_is_reported_as_an_error(monkeypatch):
    import pytest
    monkeypatch.setattr(ipo, "issues", lambda get=None: ISSUES)
    monkeypatch.setattr(ipo, "detail", lambda symbol, series="EQ", get=None: {"rhp": None})
    monkeypatch.setattr(news, "google_news", lambda symbol, name, days=30: 0)
    with pytest.raises(RuntimeError, match="offer document"):
        ipo_reading.read_one("IPO:SOON", ask=_ask)


def test_a_news_only_reading_says_so():
    from stock_research import report
    card = {"reading": {"summary": {"tone": {"word": "steady"}}, "at": "2026-12-28T10:00", "docs": []}}
    sec = report.reading_section(card, heading="h", source="the offer document and headlines", source_none="headlines only")
    assert "headlines only" in sec["note"] and "offer document" not in sec["note"]
