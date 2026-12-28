"""Finding the key pages of an IPO's offer document (RHP) and storing them once."""

import io
import zipfile
from types import SimpleNamespace

import pytest

from stock_research import rhp, storage

TOC = """TABLE OF CONTENTS
SECTION I – GENERAL ........................................................ 2
DEFINITIONS AND ABBREVIATIONS ................................................ 2
SECTION II – RISK FACTORS ..................................................... 10
SECTION III – INTRODUCTION .................................................. 20
SUMMARY OF FINANCIAL INFORMATION ........................................... 21
OBJECTS OF THE ISSUE ......................................................... 23
SECTION IV – ABOUT OUR COMPANY ............................................ 30
OUR BUSINESS .................................................................... 30
MANAGEMENT’S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF
OPERATIONS ......................................................................... 40
OUTSTANDING LITIGATION AND MATERIAL DEVELOPMENTS ....................... 50
DECLARATION ...................................................................... 60"""

OFFSET = 4


def _doc(footers: bool = True) -> list[str]:
    """A 66-page document: pdf index i holds printed page i - OFFSET + 1, with the contents on pdf page 3."""
    out = []
    for i in range(66):
        printed = i - OFFSET + 1
        body = f"text of printed page {printed}"
        if printed in (10, 21, 23, 30, 40, 50):
            body = {10: "SECTION II – RISK FACTORS", 21: "SUMMARY OF FINANCIAL INFORMATION", 23: "OBJECTS OF THE ISSUE",
                    30: "OUR BUSINESS", 40: "MANAGEMENT’S DISCUSSION", 50: "OUTSTANDING LITIGATION AND MATERIAL DEVELOPMENTS"}[printed] + "\n" + body
        if i == 2:
            body = TOC
        out.append(body + (f"\n{printed}" if footers and printed > 0 else ""))
    return out


def test_contents_reads_section_pages():
    got = rhp.contents(_doc())
    assert got["Risk factors"] == 10 and got["Objects of the offer"] == 23 and got["Summary of financial information"] == 21
    assert got["Our business"] == 30 and got["Outstanding litigation"] == 50


def test_contents_joins_a_title_split_over_two_lines():
    assert ("MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF OPERATIONS", 40) in rhp.toc(_doc())


def test_printed_number_from_footer():
    assert rhp.printed_number("some text\nmore\n 117 ") == 117
    assert rhp.printed_number("some text ending 2026") is None


def test_key_pages_maps_printed_to_pdf_with_offset_and_budgets():
    got = [n for n, _ in rhp.key_pages(_doc())]
    assert got == [21, 22, 23, 24, 25, 30, 31, 50, 51]          # financial summary 2 (stops at 23), objects 3, business 2, litigation 2
    assert dict(rhp.key_pages(_doc()))[23].startswith("OBJECTS OF THE ISSUE")


def test_key_pages_falls_back_to_heading_search_without_footer_numbers():
    got = dict(rhp.key_pages(_doc(footers=False)))
    assert got[23].startswith("OBJECTS OF THE ISSUE") and got[50].startswith("OUTSTANDING LITIGATION")


def test_key_pages_empty_when_no_contents():
    assert rhp.key_pages(["no contents here"] * 30) == []


def _page(lines: list[tuple[str, bool]], text: str = "") -> SimpleNamespace:
    chars, top = [], 100
    for s, bold in lines:
        chars += [{"text": c, "fontname": "Arial-BoldMT" if bold else "ArialMT", "top": top, "x0": 10 + k} for k, c in enumerate(s)]
        top += 12
    return SimpleNamespace(chars=chars, extract_text=lambda: text or "\n".join(s for s, _ in lines))


def test_risk_headlines_joins_bold_lines_and_skips_table_headers():
    pages = [(30, _page([("1. Over 57% of our revenue came from our top ten customers in the period, and the loss", True),
                         ("of any of them could hurt our business.", True),
                         ("We sell to many customers across India and abroad.", False),
                         ("Particulars Six months Fiscal 2026 Fiscal 2025", True),
                         ("2. We depend on one unit at Jaipur.", True)]))]
    pages += [(31 + k, _page([(f"{3 + k}. Risk number {3 + k} about our business.", True)])) for k in range(4)]
    got = rhp.risk_headlines(pages)
    assert got[0] == (30, "1. Over 57% of our revenue came from our top ten customers in the period, and the loss of any of them could hurt our business.\n"
                          "2. We depend on one unit at Jaipur.")
    assert len(got) == 5 and "Particulars" not in got[0][1]


def test_risk_headlines_falls_back_to_pages_when_few():
    pages = [(30 + k, _page([("plain text only", False)], text=f"page {30 + k} text")) for k in range(12)]
    got = rhp.risk_headlines(pages)
    assert [n for n, _ in got] == list(range(30, 38)) and got[0][1] == "page 30 text"


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_pick_pdf_skips_gid():
    data = _zip({"RHP_X/Oswal-GID.pdf": b"%PDF-" + b"g" * 500, "RHP_X/Oswal RHP.pdf": b"%PDF-" + b"r" * 100})
    assert rhp.pick_pdf(data) == b"%PDF-" + b"r" * 100


def test_pick_pdf_accepts_bare_pdf_and_rejects_zip_without_pdf():
    assert rhp.pick_pdf(b"%PDF-1.7 body") == b"%PDF-1.7 body"
    assert rhp.pick_pdf(_zip({"readme.txt": b"hi"})) is None
    assert rhp.pick_pdf(b"<html>error</html>") is None


# ---------------------------------------------------------------- storing once

@pytest.fixture
def fake_pdf(monkeypatch):
    """rhp reads the PDF through _open; here the 'PDF' is the 66-page fake document with plain (non-bold) risk pages."""
    texts = _doc()
    pages = [_page([(t.splitlines()[0], False)], text=t) for t in texts]
    monkeypatch.setattr(rhp, "_open", lambda data: (texts, pages))
    return texts


def test_fetch_stores_key_pages_with_printed_numbers(fake_pdf):
    calls = []
    doc_id = rhp.fetch("OSWAL", "Oswal Cables", "https://x/RHP_OSWAL.zip", get=lambda url: calls.append(url) or b"%PDF-1.7")
    body = storage.document_text(doc_id)
    assert calls == ["https://x/RHP_OSWAL.zip"]
    assert "[p. 10]\nSECTION II – RISK FACTORS" in body and "[p. 23]\nOBJECTS OF THE ISSUE" in body
    assert "[p. 2]" not in body                                     # definitions are never read


def test_fetch_reuses_stored_document(fake_pdf):
    first = rhp.fetch("OSWAL", "Oswal Cables", "https://x/a.zip", get=lambda url: b"%PDF-1.7")
    again = rhp.fetch("OSWAL", "Oswal Cables", "https://x/a.zip", get=lambda url: pytest.fail("downloaded twice"))
    assert again == first


def test_fetch_returns_none_for_zip_without_pdf():
    assert rhp.fetch("NOPDF", "No Pdf Ltd", "https://x/b.zip", get=lambda url: _zip({"a.txt": b"x"})) is None


def test_a_cover_page_mentioning_contents_is_not_the_contents_page():
    texts = _doc()
    texts[0] = "RED HERRING PROSPECTUS\nInvestors should read the contents of this document carefully.\n"
    assert rhp.contents(texts)["Risk factors"] == 10


def test_a_section_heading_without_a_page_is_not_glued_to_the_next_title():
    texts = ["cover", "x", "TABLE OF CONTENTS\nSECTION II – RISK FACTORS ........ 10\nSECTION III: INTRODUCTION\n"
             "SUMMARY OF FINANCIAL INFORMATION ........ 21\nOBJECTS OF THE OFFER ........ 23\nSECTION VI: LEGAL AND OTHER INFORMATION\n"
             "OUTSTANDING LITIGATION AND MATERIAL DEVELOPMENTS ........ 50\nDECLARATION ........ 60"] + ["p"] * 60
    got = rhp.contents(texts)
    assert got["Summary of financial information"] == 21 and got["Outstanding litigation"] == 50


def test_pick_pdf_keeps_a_company_whose_name_contains_gid():
    assert rhp.pick_pdf(_zip({"DIGIDRIVE_RHP.pdf": b"%PDF-r"})) == b"%PDF-r"
    assert rhp.pick_pdf(_zip({"Digidrive-GID.pdf": b"%PDF-" + b"g" * 50, "DIGIDRIVE_RHP.pdf": b"%PDF-r"})) == b"%PDF-r"
