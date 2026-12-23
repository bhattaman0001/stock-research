import json

from stock_research import assistant, llm, news

ANN = [
    {"an_dt": "02-Nov-2026 18:19:12", "desc": "Outcome of Board Meeting", "attchmntText": "submitted the financial results for the quarter",
     "attchmntFile": "https://nsearchives.nseindia.com/corporate/ABC_results.pdf"},
    {"an_dt": "04-Nov-2026 12:18:21", "desc": "Analysts/Institutional Investor Meet/Con. Call Updates", "attchmntText": "transcript of the earnings call",
     "attchmntFile": "https://nsearchives.nseindia.com/corporate/ABC_transcript.pdf"},
    {"an_dt": "05-Nov-2026 10:00:00", "desc": "Trading Window", "attchmntText": "closure of trading window", "attchmntFile": "https://x/ABC_tw.pdf"},
    {"an_dt": "06-Nov-2026 10:00:00", "desc": "Loss of Share Certificate", "attchmntText": "duplicate share", "attchmntFile": "https://x/ABC_loss.pdf"},
]
AR = {"data": [{"fromYr": "2025", "toYr": "2026", "broadcast_dttm": "26-JUN-2026 16:54:22", "fileName": "https://nsearchives.nseindia.com/annual_reports/AR_ABC.pdf"}]}


def fake_nse(url, accept_json=True):
    if "corporate-announcements" in url:
        return json.dumps(ANN).encode()
    if "annual-reports" in url:
        return json.dumps(AR).encode()
    return b"%PDF fake"


def test_important_filings_are_kept_and_routine_notices_skipped():
    out = news.nse_filings("ABC", get=fake_nse)
    assert [f["kind"] for f in out] == ["transcript", "results", "annual_report"]                # newest of each kind
    assert out[0]["date"] == "2026-11-04" and all(f["url"].endswith(".pdf") for f in out)


def test_official_filings_are_read_stored_embedded_once_a_day(monkeypatch):
    monkeypatch.setattr(news, "_pdf_text_from_bytes", lambda data, pages: "Cigarette segment revenue grew 7%. EBITDA margin 34%.")
    vec = lambda model, texts: [[1.0, 0.0] if "margin" in t.lower() or "cigarette" in t.lower() else [0.0, 1.0] for t in texts]
    r = news.fetch_official("ABC", get=fake_nse, embed=vec)
    assert r["status"] == "fetched" and len(r["added"]) == 3 and not r["failed"]
    assert news.fetch_official("ABC", get=fake_nse, embed=vec)["status"] == "cached"              # once a day
    hits = llm.search("What was the cigarette margin?", "ABC", k=2, doc_types=news.OFFICIAL_KINDS, embed=vec)
    assert hits and hits[0]["source"] == "NSE filing" and "EBITDA margin 34%" in hits[0]["text"]


def test_the_switch_in_config_turns_nse_off(monkeypatch):
    monkeypatch.setattr(news.config, "USE_NSE_FILINGS", False)
    assert news.fetch_official("ABC", get=lambda *a, **k: 1 / 0)["status"] == "off"


def test_official_passages_go_into_the_fact_sheet_with_source_and_date(monkeypatch):
    monkeypatch.setattr(llm, "search", lambda q, sym, k=4, doc_types=None, embed=None: [
        {"score": 0.8, "text": "Cigarette revenue grew 7%.", "doc_type": "results", "source": "NSE filing", "published": "2026-11-02"},
        {"score": 0.2, "text": "unrelated", "doc_type": "results", "source": "NSE filing", "published": "2026-11-02"},
        {"score": 0.9, "text": "a news story", "doc_type": "news", "source": "ET", "published": "2026-11-02"}])
    lines = assistant.official_passages("cigarette growth?", "ABC")
    assert lines == ["From the official quarterly results (NSE filing, 2026-11-02): Cigarette revenue grew 7%."]   # low scores and news left out


def test_the_amfi_file_gives_the_official_nav(monkeypatch):
    text = ("Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
            "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n\n"
            "122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct;Growth;96.4192;21-Dec-2026\n").encode()
    assert news.amfi_nav(122639, get=lambda url: text) == {"name": "Parag Parikh Flexi Cap Fund", "nav": 96.4192, "date": "21-Dec-2026"}


def test_sebi_releases_are_stored_for_general_questions():
    rss = b"""<rss><channel><item><title>Circular on mutual fund expense ratios</title><link>https://www.sebi.gov.in/x.html</link>
              <description>New limits on total expense ratio</description><pubDate>Mon, 21 Dec 2026 10:00:00 +0530</pubDate></item></channel></rss>"""
    assert news.fetch_sebi(get=lambda url: rss, embed=lambda m, t: [[1.0, 0.0]] * len(t)) == 1
    assert [d["title"] for d in news.official_docs("SEBI")] == []                                 # regulator releases are not company filings
    assert llm.search("expense ratio", "SEBI", k=1, doc_types=("regulator",), embed=lambda m, t: [[1.0, 0.0]] * len(t))[0]["published"] == "2026-12-21"




def test_your_own_pdfs_are_named_into_the_official_kinds(tmp_path, monkeypatch):
    folder = tmp_path / "filings" / "ABC"
    folder.mkdir(parents=True)
    (folder / "earnings_2026-11-03_Q2FY27.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(news.config, "FILINGS_DIR", tmp_path / "filings")
    monkeypatch.setattr(news, "pdf_text", lambda path: "Revenue grew 9%.")
    assert news.ingest_folder("ABC") == {"ABC/earnings_2026-11-03_Q2FY27.pdf": "added"}
    assert [(d["kind"], d["date"], d["source"]) for d in news.official_docs("ABC")] == [("results", "2026-11-03", "local PDF")]
