import json
from contextlib import closing

from stock_research import news, storage

_REAL_NSE = news._nse          # kept before the test fixtures swap it for an offline stand-in


class _Page:
    def __init__(self, text): self.text = text
    def extract_text(self): return self.text


class _Pdf:
    def __init__(self, pages): self.pages = [_Page(t) for t in pages]
    def __enter__(self): return self
    def __exit__(self, *a): return False


def test_each_pdf_page_is_stored_with_its_page_number(monkeypatch):
    monkeypatch.setattr(news.pdfplumber, "open", lambda f: _Pdf(["Revenue grew", "Margins held"]))
    text = news._pdf_text_from_bytes(b"%PDF", 40)
    assert text.startswith("[p. 1]\nRevenue grew") and "[p. 2]\nMargins held" in text


def test_the_two_newest_concall_transcripts_are_kept():
    ann = [{"desc": "Analysts/Institutional Investor Meet/Con. Call Updates", "attchmntText": f"Transcript of earnings call {d}",
            "attchmntFile": f"https://x/{d}.pdf", "an_dt": f"{d}-2026 10:00:00"} for d in ("10-Nov", "10-Aug", "10-May")]
    ann += [{"desc": desc, "attchmntText": text, "attchmntFile": f"https://x/{n}.pdf", "an_dt": "20-Nov-2026 10:00:00"}
            for n, (desc, text) in enumerate([("Financial Results", "Financial results for the quarter"),
                                              ("Investor Presentation", "Investor presentation"), ("Credit Rating", "Credit rating reaffirmed"),
                                              ("Press Release", "Press release on acquisition")])]
    get = lambda url, *a: json.dumps(ann if "announcements" in url else {"data": []}).encode()
    fetched = news.nse_filings("ITC", get)[:news.config.OFFICIAL_MAX_PDFS]          # what fetch_official downloads
    assert [f["date"] for f in fetched if f["kind"] == "transcript"] == ["2026-11-10", "2026-08-10"]


def test_a_documents_full_text_is_kept_for_reading():
    storage.add_document("ITC", "transcript", "Call", "2026-11-10", "https://x/a.pdf", "NSE filing", "[p. 1]\nHello\n\n[p. 2]\nWorld")
    assert storage.document_text(storage.make_id("ITC", "transcript", "https://x/a.pdf")) == "[p. 1]\nHello\n\n[p. 2]\nWorld"


def test_page_markers_become_numbered_pages():
    from stock_research import reading
    assert reading.pages("[p. 1]\nHello\n\n[p. 2]\nWorld") == [(1, "Hello"), (2, "World")]
    assert reading.pages("No markers at all") == [(1, "No markers at all")]


def test_chunks_keep_whole_pages_within_the_limit():
    from stock_research import reading
    chunks = reading.chunk_pages([(i, "x" * 6000) for i in range(1, 6)], max_chars=14_000)
    assert all(sum(len(t) for _, t in c) <= 14_000 for c in chunks)
    assert [p for c in chunks for p, _ in c] == [1, 2, 3, 4, 5] and len(chunks) == 3


def test_a_page_too_long_for_one_chunk_is_split_but_keeps_its_number():
    from stock_research import reading
    chunks = reading.chunk_pages([(7, "y" * 30_000)], max_chars=14_000)
    assert len(chunks) == 3 and all(c[0][0] == 7 for c in chunks) and sum(len(c[0][1]) for c in chunks) == 30_000


PAGES = {("concall", 2): "Our hotel revenue grew 18 per cent this quarter, while cigarette volumes were flat.",
         ("concall", 3): "We remain “cautious” on FMCG   margins given input costs."}


def _point(text, quote, page=2, doc="concall"):
    return {"text": text, "quote": quote, "doc": doc, "page": page}


def _check(**fields):
    from stock_research import reading
    return reading.check_points({"good": [], "bad": [], "notice": [], "watch": [], "tone": {"word": "steady", "line": ""}, **fields}, PAGES)


def test_a_quote_on_its_cited_page_is_kept():
    assert len(_check(good=[_point("Hotel revenue up 18%", "hotel revenue grew 18 per cent")])["good"]) == 1


def test_a_quote_cited_to_the_wrong_page_is_dropped():
    assert _check(good=[_point("Hotel revenue up 18%", "hotel revenue grew 18 per cent", page=3)])["good"] == []


def test_spacing_case_and_curly_quotes_do_not_stop_a_match():
    assert len(_check(watch=[_point("Cautious on FMCG margins", '"Cautious" on FMCG margins', page=3)])["watch"]) == 1


def test_a_number_not_in_the_quote_is_dropped():
    assert _check(good=[_point("Hotel revenue up 25%", "hotel revenue grew 18 per cent")])["good"] == []


def test_advice_and_predictions_are_dropped():
    out = _check(good=[_point("Investors should buy on hotel growth", "hotel revenue grew 18 per cent")],
                 bad=[_point("The price will fall as volumes stay flat", "cigarette volumes were flat")])
    assert out["good"] == [] and out["bad"] == []


def test_at_most_three_points_and_no_extra_fields():
    q = "cigarette volumes were flat"
    out = _check(bad=[_point(f"Flat volumes {c}", q) for c in "abcd"], score=9)
    assert len(out["bad"]) == 3 and "score" not in out


def test_a_tone_word_outside_the_five_becomes_unclear():
    assert _check(tone={"word": "bullish", "line": "x"})["tone"]["word"] == "unclear"


def test_company_facts_about_investing_or_selling_are_not_mistaken_for_advice():
    from stock_research import reading
    page = {("ar", 4): "The company plans to invest Rs 2,000 crore in new hotels and will sell its paper unit."}
    s = {"good": [{"text": "Plans to invest Rs 2,000 crore in new hotels", "quote": "plans to invest Rs 2,000 crore in new hotels", "doc": "ar", "page": 4}],
         "notice": [{"text": "Selling its paper unit", "quote": "will sell its paper unit", "doc": "ar", "page": 4}]}
    out = reading.check_points(s, page)
    assert len(out["good"]) == 1 and len(out["notice"]) == 1


from stock_research import llm

_REAL_CHAT_JSON = llm.chat_json if hasattr(llm, "chat_json") else None     # kept before conftest blocks it


def test_chat_json_sends_the_schema_at_temperature_zero(monkeypatch):
    sent = {}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"message": {"content": '{"good": []}'}}).encode()

    def fake_open(req, timeout):
        sent.update(json.loads(req.data))
        return Resp()
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_open)
    out = _REAL_CHAT_JSON("m", [{"role": "user", "content": "x"}], {"type": "object"})
    assert out == {"good": []} and sent["format"] == {"type": "object"} and sent["options"]["temperature"] == 0 and sent["stream"] is False


def test_tests_never_call_the_model():
    import pytest
    with pytest.raises(ConnectionError):
        llm.chat_json("m", [], {})


def test_a_chunk_is_read_with_its_page_markers_and_checked():
    from stock_research import reading
    seen = {}

    def ask(model, messages, schema):
        seen["prompt"], seen["schema"] = messages[-1]["content"], schema
        return {"good": [{"text": "Hotel revenue up 18%", "quote": "hotel revenue grew 18 per cent", "doc": "concall", "page": 2},
                         {"text": "Made up", "quote": "not on any page", "doc": "concall", "page": 2}],
                "tone": {"word": "confident", "line": "Upbeat on hotels"}}
    chunk = [(2, PAGES[("concall", 2)]), (3, PAGES[("concall", 3)])]
    out = reading.read_chunk(chunk, "concall", ask=ask)
    assert "[p. 2]" in seen["prompt"] and "[p. 3]" in seen["prompt"] and seen["schema"] is reading.SCHEMA
    assert [p["text"] for p in out["good"]] == ["Hotel revenue up 18%"] and out["tone"]["word"] == "confident"


def test_a_broken_answer_gives_an_empty_reading():
    from stock_research import reading
    for answer in ({}, {"good": "oops"}, None):
        out = reading.read_chunk([(1, "text")], "d", ask=lambda *a: answer)
        assert all(out[f] == [] for f in reading.FIELDS) and out["tone"]["word"] == "unclear"


def test_a_model_that_is_not_running_is_an_error_not_an_empty_reading():
    import pytest
    from stock_research import reading
    def down(*a):
        raise ConnectionError("Ollama is not running")
    with pytest.raises(ConnectionError):
        reading.read_chunk([(1, "text")], "d", ask=down)


def _store(symbol="ITC", pages_text=("Hotel revenue grew 18 per cent.", "Cigarette volumes were flat.")):
    body = "\n\n".join(f"[p. {i}]\n{t}" for i, t in enumerate(pages_text, 1))
    storage.add_document(symbol, "transcript", "Q2 call", "2026-11-10", "https://x/q2.pdf", "NSE filing", body)
    return storage.make_id(symbol, "transcript", "https://x/q2.pdf")


class _Counter:
    """A fake model: notes quote whatever page it is shown; counts its calls."""
    def __init__(self): self.calls = 0

    def __call__(self, model, messages, schema):
        self.calls += 1
        text = messages[-1]["content"]
        doc = text.split("\n", 1)[0].removeprefix("Document: ")
        if "Hotel revenue grew 18 per cent." in text and "[p. 1]" in text:
            return {"good": [{"text": "Hotel revenue up 18%", "quote": "Hotel revenue grew 18 per cent", "doc": doc, "page": 1}],
                    "tone": {"word": "steady", "line": "Even tone"}}
        if "Points:" in text:                                  # a combine call: pass the points straight back
            return json.loads(text.split("Points:", 1)[1])
        return {}


def test_a_two_chunk_document_is_read_chunk_by_chunk_and_saved(monkeypatch):
    from stock_research import reading
    monkeypatch.setattr(reading, "CHUNK_CHARS", 40)
    doc_id, ask = _store(), _Counter()
    out = reading.read_document(reading.official("ITC")[0], ask=ask)
    assert ask.calls == 2 and out["good"][0]["page"] == 1      # one call per chunk; only one had points, so no combine call
    reading.read_document(reading.official("ITC")[0], ask=ask)
    assert ask.calls == 2                                      # saved: not read again


def test_a_new_model_reads_again(monkeypatch):
    from stock_research import config, reading
    _store(); ask = _Counter()
    reading.read_document(reading.official("ITC")[0], ask=ask)
    monkeypatch.setattr(config, "ASK_MODEL", "other-model")
    reading.read_document(reading.official("ITC")[0], ask=ask)
    assert ask.calls == 2


def test_a_share_with_nothing_to_read_says_nothing_found(monkeypatch):
    from stock_research import reading
    monkeypatch.setattr(reading, "_headlines", lambda symbol: [])
    out = reading.read_share("ZZZ", ask=_Counter())
    assert all(out[f] == [] for f in reading.FIELDS) and out["tone"] == {"word": "unclear", "line": "nothing found"}


def test_the_share_summary_is_saved_with_its_documents(monkeypatch):
    from stock_research import reading
    monkeypatch.setattr(reading, "_headlines", lambda symbol: [])
    doc_id = _store()
    out = reading.read_share("ITC", ask=_Counter())
    saved = reading.latest("ITC")
    assert out["good"] and saved["summary"] == out and saved["docs"] == [doc_id] and saved["at"]


def test_a_combined_point_quoting_a_page_the_document_lacks_is_dropped():
    from stock_research import reading
    _store()
    def ask(model, messages, schema):
        return {"good": [{"text": "Hotels grew", "quote": "Hotel revenue grew 18 per cent", "doc": "transcript 2026-11-10", "page": 9}]}
    assert reading.read_document(reading.official("ITC")[0], ask=ask)["good"] == []


def test_points_from_several_chunks_are_combined_by_one_more_call(monkeypatch):
    from stock_research import reading
    monkeypatch.setattr(reading, "CHUNK_CHARS", 40)
    storage.add_document("ITC", "transcript", "Q2 call", "2026-11-10", "https://x/q2.pdf", "NSE filing",
                         "[p. 1]\nHotel revenue grew 18 per cent.\n\n[p. 2]\nHotel revenue grew 18 per cent.")
    calls = []

    def ask(model, messages, schema):
        calls.append(1)
        text = messages[-1]["content"]
        if "Points:" in text:
            return json.loads(text.split("Points:", 1)[1])
        page = int(text.split("[p. ", 1)[1].split("]", 1)[0])
        return {"good": [{"text": "Hotel revenue up 18%", "quote": "Hotel revenue grew 18 per cent", "doc": "transcript 2026-11-10", "page": page}]}
    out = reading.read_document(reading.official("ITC")[0], ask=ask)
    assert len(calls) == 2 + 1 and [p["page"] for p in out["good"]] == [1, 2]


def _wait(reading):
    import time
    for _ in range(200):
        if not reading.status()["running"]:
            return
        time.sleep(0.02)


def test_followed_shares_put_holdings_first_and_drop_repeats(monkeypatch):
    from stock_research import holdings, journal, reading
    monkeypatch.setattr(holdings, "lots", lambda: [{"kind": "share", "ident": "ITC"}, {"kind": "fund", "ident": "120503"}])
    monkeypatch.setattr(journal, "entries", lambda: [{"kind": "share", "ident": "TCS"}, {"kind": "share", "ident": "ITC"}])
    monkeypatch.setattr(storage, "recent", lambda limit=50, kind=None: [{"meta": {"symbol": "NYKAA", "type": "share"}},
                                                                        {"meta": {"symbol": "123", "type": "fund"}}])
    assert reading.followed() == ["ITC", "TCS", "NYKAA"]


def test_a_second_start_while_reading_is_refused(monkeypatch):
    import threading
    from stock_research import reading
    gate = threading.Event()
    monkeypatch.setattr(reading, "_read_one", lambda symbol, ask=None, progress=None: gate.wait(2))
    assert reading.start(["ITC"]) is True and reading.start(["TCS"]) is False
    gate.set(); _wait(reading)


def test_a_job_reads_each_share_and_a_restart_skips_what_is_done(monkeypatch):
    from stock_research import news, reading
    monkeypatch.setattr(news, "fetch_official", lambda symbol, **k: {"status": "cached"})
    monkeypatch.setattr(reading, "_headlines", lambda symbol: [])
    _store("AAA"); _store("BBB")
    ask = _Counter()
    reading.start(["AAA"], ask=ask); _wait(reading)
    first = ask.calls
    reading.start(["AAA", "BBB"], ask=ask); _wait(reading)
    assert reading.status()["done"] == 2 and reading.latest("AAA") and reading.latest("BBB")
    assert ask.calls - first == first                         # only BBB was read the second time


def test_a_failing_share_is_noted_and_the_job_goes_on(monkeypatch):
    from stock_research import reading
    def one(symbol, ask=None, progress=None):
        if symbol == "BAD":
            raise ConnectionError("Ollama is not running")
    monkeypatch.setattr(reading, "_read_one", one)
    reading.start(["BAD", "OK"]); _wait(reading)
    st = reading.status()
    assert st["done"] == 2 and "BAD" in st["errors"][0] and "Ollama" in st["errors"][0]


def test_the_sidebar_shows_progress_but_no_reading_button(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from stock_research import reading
    monkeypatch.setattr(reading, "status", lambda: {"running": True, "done": 1, "total": 3, "current": "ITC", "step": "Reading concall", "errors": []})
    at = AppTest.from_string("from stock_research import sidebar_tools\nsidebar_tools._reading_tool()", default_timeout=30).run()
    assert not at.exception
    assert not any("Read news and filings" in b.label for b in at.button)
    assert "1 of 3" in " ".join(str(p.value) + " " + str(getattr(p, "text", "")) for p in at.get("progress"))


def test_each_auto_tick_reads_followed_shares_unless_already_reading(monkeypatch):
    from stock_research import reading
    started = []
    monkeypatch.setattr(reading, "followed", lambda: ["ITC", "TCS"])
    monkeypatch.setattr(reading, "start", lambda symbols, **k: started.append(symbols) or True)
    monkeypatch.setattr(reading, "status", lambda: {"running": False})
    reading.auto_tick()
    monkeypatch.setattr(reading, "status", lambda: {"running": True})
    reading.auto_tick()
    monkeypatch.setattr(reading, "followed", lambda: [])
    monkeypatch.setattr(reading, "status", lambda: {"running": False})
    reading.auto_tick()
    assert started == [["ITC", "TCS"]]


from stock_research import reading as _reading_module
REAL_ENSURE_AUTO = _reading_module.ensure_auto       # conftest turns the loop off for every test; this test checks the real one


def test_the_auto_reader_starts_once_and_ticks_every_three_minutes(monkeypatch):
    from stock_research import reading
    monkeypatch.setattr(reading, "ensure_auto", REAL_ENSURE_AUTO)
    loops = []
    monkeypatch.setattr(reading, "_auto", {"started": False})
    monkeypatch.setattr(reading.threading, "Thread", lambda target, name, daemon: type("T", (), {"start": lambda self: loops.append(name)})())
    reading.ensure_auto()
    reading.ensure_auto()
    assert loops == ["auto-reading"] and reading.AUTO_EVERY == 180


def test_the_card_carries_the_saved_reading_and_starts_a_new_one(monkeypatch):
    from stock_research import reading, research
    from tests.test_nse_data import _card
    started = []
    monkeypatch.setattr(research, "_start_reading", lambda symbols: started.append(symbols) or True)
    monkeypatch.setattr(reading, "latest", lambda symbol: {"summary": {"good": [1]}, "at": "2026-12-28T10:00:00", "docs": []})
    monkeypatch.setattr(reading, "status", lambda: {"running": True, "current": "ABCBEES"})
    card = research.reading_view("ABCBEES", "stock")
    assert card["reading"]["summary"] == {"good": [1]} and card["reading_running"] is True and started == [["ABCBEES"]]
    assert research.reading_view("NIFTYBEES", "etf") == {"reading": None, "reading_running": False}


def test_reading_never_changes_the_call(monkeypatch):
    from stock_research import reading, research
    from tests.test_nse_data import _card
    up = _card(monkeypatch, True)
    def boom(*a, **k):
        raise RuntimeError("reading broke")
    monkeypatch.setattr(reading, "latest", boom)
    down = _card(monkeypatch, True)
    assert all(up.get(k) == down.get(k) for k in ("verdict", "short", "three"))


def test_filings_are_asked_for_the_last_twelve_months():
    seen = []
    get = lambda url, *a: seen.append(url) or json.dumps([] if "announcements" in url else {"data": []}).encode()
    news.nse_filings("ITC", get)
    assert "from_date=" in seen[0] and "to_date=" in seen[0]


def test_meeting_schedules_conferences_and_audio_recordings_are_skipped():
    ann = [{"desc": "Analysts/Institutional Investor Meet/Con. Call Updates", "attchmntText": t, "attchmntFile": f"https://x/{i}.pdf",
            "an_dt": "04-Nov-2026 10:00:00"} for i, t in enumerate([
                "ITC Limited has informed the Exchange about Schedule of meet",
                "ITC Limited has informed the Exchange about participation in Investor Conference",
                "Audio recording of the discussion on the Unaudited Financial Results",
                "Transcript of the discussion on the Unaudited Financial Results"])]
    get = lambda url, *a: json.dumps(ann if "announcements" in url else {"data": []}).encode()
    assert [f["kind"] for f in news.nse_filings("RELIANCE", get)] == ["transcript"]


def test_files_get_a_longer_wait_than_api_answers(monkeypatch):
    waits = []

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"%PDF"

    class Opener:
        def open(self, req, timeout):
            waits.append(timeout)
            return Resp()
    monkeypatch.setattr(news, "_nse_opener", Opener())
    _REAL_NSE("https://x/annual.pdf", False)
    _REAL_NSE(news.NSE + "/api/etf")
    assert waits == [news.FILE_TIMEOUT, 30] and news.FILE_TIMEOUT >= 120


def test_a_bare_table_row_is_dropped_but_a_sentence_with_numbers_is_kept():
    from stock_research import reading
    page = {("results", 7): "PROFIT BEFORE TAX 10241.16 13390.83\nThe company reported total net profit after tax of Rs. 152.59 crores and Rs. 299.21 crores for the half year."}
    s = {"bad": [{"text": "PROFIT BEFORE TAX 10241.16 13390.83", "quote": "PROFIT BEFORE TAX 10241.16 13390.83", "doc": "results", "page": 7}],
         "good": [{"text": "Net profit of Rs. 152.59 crores and Rs. 299.21 crores", "quote": "total net profit after tax of Rs. 152.59 crores and Rs. 299.21 crores",
                   "doc": "results", "page": 7}]}
    out = reading.check_points(s, page)
    assert out["bad"] == [] and len(out["good"]) == 1


def test_a_change_to_the_reading_rules_reads_documents_again(monkeypatch):
    from stock_research import reading
    _store(); ask = _Counter()
    reading.read_document(reading.official("ITC")[0], ask=ask)
    monkeypatch.setattr(reading, "READER_VERSION", reading.READER_VERSION + 1)
    reading.read_document(reading.official("ITC")[0], ask=ask)
    assert ask.calls == 2


def test_the_combine_step_asks_the_real_model_not_the_save_key(monkeypatch):
    from stock_research import config, reading
    monkeypatch.setattr(reading, "CHUNK_CHARS", 40)
    storage.add_document("ITC", "transcript", "Q2 call", "2026-11-10", "https://x/q2.pdf", "NSE filing",
                         "[p. 1]\nHotel revenue grew 18 per cent.\n\n[p. 2]\nHotel revenue grew 18 per cent.")
    models = []

    def ask(model, messages, schema):
        models.append(model)
        text = messages[-1]["content"]
        if "Points:" in text:
            return json.loads(text.split("Points:", 1)[1])
        page = int(text.split("[p. ", 1)[1].split("]", 1)[0])
        return {"good": [{"text": "Hotel revenue up 18%", "quote": "Hotel revenue grew 18 per cent", "doc": reading.official("ITC")[0]["label"], "page": page}]}
    reading.read_document(reading.official("ITC")[0], ask=ask)
    assert len(models) == 3 and set(models) == {config.ASK_MODEL}


def test_two_documents_of_the_same_kind_and_day_get_different_labels():
    from stock_research import reading
    for u in ("a", "b"):
        storage.add_document("ITC", "results", "Results", "2026-11-02", f"https://x/{u}.pdf", "NSE filing", f"[p. 1]\nPage of {u}")
    labels = [d["label"] for d in reading.official("ITC")]
    assert len(set(labels)) == 2


def test_a_document_without_stored_text_is_skipped_not_saved_as_empty():
    from contextlib import closing
    from stock_research import reading
    doc_id = _store()
    with closing(storage.connect()) as conn, conn:
        conn.execute("DELETE FROM doc_text WHERE doc_id = ?", (doc_id,))
    ask = _Counter()
    assert reading.read_document(reading.official("ITC")[0], ask=ask) == reading.NOTHING and ask.calls == 0
    assert reading._saved(doc_id) is None


def test_a_long_statement_row_in_capitals_is_dropped():
    from stock_research import reading
    q = "PROFIT FOR THE PERIOD ATTRIBUTABLE TO: OWNERS OF THE PARENT 4168.40 5126.11"
    out = reading.check_points({"bad": [{"text": q, "quote": q, "doc": "r", "page": 9}]}, {("r", 9): q})
    assert out["bad"] == []


def test_a_filing_with_the_same_text_as_one_already_read_is_skipped(monkeypatch):
    from stock_research import reading
    monkeypatch.setattr(reading, "_headlines", lambda symbol: [])
    body = "[p. 1]\nHotel revenue grew 18 per cent."
    storage.add_document("ITC", "results", "Results", "2026-11-02", "https://x/r.pdf", "NSE filing", body)
    storage.add_document("ITC", "announcement", "Outcome of board meeting", "2026-11-02", "https://x/o.pdf", "NSE filing", body)
    ask = _Counter()
    reading.read_share("ITC", ask=ask)
    assert ask.calls == 1


def test_a_stored_meeting_notice_is_not_read():
    from stock_research import reading
    storage.add_document("ITC", "announcement", "Con. Call Updates: ITC Limited has informed the Exchange about Schedule of meet",
                         "2026-11-04", "https://x/m.pdf", "NSE filing", "[p. 1]\nSchedule")
    assert reading.official("ITC") == []


# ---------------------------------------------------------------- annual-report boilerplate is not sent to the model
from stock_research import reading  # noqa: E402

def test_annual_report_boilerplate_pages_are_dropped():
    pgs = [(1, "Chairman's letter: demand for cigarettes held steady while hotels grew."),
           (2, "Instructions for remote e-voting. Login method for individual shareholders holding securities in demat mode."),
           (3, "Independent Auditor's Report. Key Audit Matters are those matters that, in our professional judgment..."),
           (4, "Business Responsibility and Sustainability Report. Section C: Essential Indicators."),
           (5, "Management discussion and analysis: the paper business faced cheap imports.")]
    assert [n for n, _ in reading.useful_pages(pgs, "annual_report")] == [1, 5]


def test_other_filings_keep_every_page():
    pgs = [(1, "Notes: in line with Ind AS 103 the Company completed the acquisition of the paper business."),
           (2, "For S R B C & CO LLP, Chartered Accountants. Key Audit Matters reviewed.")]
    assert reading.useful_pages(pgs, "results") == pgs


def test_an_all_boilerplate_annual_report_is_kept_whole():
    pgs = [(1, "Proxy form and attendance slip."), (2, "Remote e-voting instructions.")]
    assert reading.useful_pages(pgs, "annual_report") == pgs


def test_read_document_does_not_send_boilerplate_pages(monkeypatch):
    sent = []
    def ask(model, messages, schema):
        sent.append(messages[-1]["content"])
        return {}
    text = "[p. 1]\nChairman's letter: hotels grew.\n[p. 2]\nProxy form and attendance slip for the AGM."
    monkeypatch.setattr(storage, "document_text", lambda doc_id: text)
    monkeypatch.setattr(reading, "_saved", lambda doc_id: None)
    monkeypatch.setattr(reading, "_save", lambda doc_id, s: None)
    reading.read_document({"doc_id": "x", "kind": "annual_report", "label": "annual report 2026"}, ask=ask)
    assert sent and all("attendance slip" not in s for s in sent) and any("hotels grew" in s for s in sent)
