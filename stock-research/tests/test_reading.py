import json
from contextlib import closing

from stock_research import news, storage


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


def test_filings_stored_without_page_numbers_are_cleared_for_a_fresh_fetch():
    storage.add_document("ITC", "transcript", "Old", "2026-08-10", "https://x/old.pdf", "NSE filing", "no markers here")
    storage.add_document("ITC", "transcript", "New", "2026-11-10", "https://x/new.pdf", "NSE filing", "[p. 1]\nmarked")
    assert news.refetch_unmarked("ITC") == 1
    assert [d["title"] for d in news.official_docs("ITC")] == ["New"]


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
