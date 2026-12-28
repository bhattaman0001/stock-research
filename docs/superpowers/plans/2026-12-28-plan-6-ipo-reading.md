# IPO Reading Scan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Read IPO documents" button that reads the key RHP sections and recent news of every open and upcoming IPO in the background and shows checked points in the IPO window.

**Architecture:** A new `rhp.py` finds and stores the key pages of an RHP (printed page numbers). The stored RHP is an ordinary document, so `reading.read_document`, `read_headlines` and `_combine` read it unchanged. The existing reading job gains a pluggable per-item reader, so IPOs and shares share one lock and one progress display. Readings are saved in `share_readings` under the key `IPO:<SYMBOL>`.

**Tech Stack:** Python, pdfplumber, zipfile, SQLite, Streamlit 1.68, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-ipo-reading-design.md`

## Global Constraints
- Risk factors: every numbered bold headline (pdfplumber chars whose fontname contains "Bold", lines starting `^\d{1,3}\.`, continued by following bold lines within 16 pt); fallback to the first 8 pages when fewer than 5 are found.
- Page budgets: Objects of the offer/issue 3, Summary of financial information 2, Outstanding litigation 2, Our business 2. No MD&A.
- Points cite the RHP's printed page number; the document label is `RHP`.
- Ignore the General Information Document (file name containing `GID` or first-page text "General Information Document").
- Never used in `ipo.verdict`; shown only.
- No network or model in tests (`conftest.py` blocks them; add `rhp._get` to the blocked list).
- Downloads go through the NSE gateway/`news._nse` with `news.FILE_TIMEOUT`.

## Review Focus
1. An SME IPO whose document is a "Prospectus", not an RHP, or whose zip holds only one PDF — must still be read.
2. Contents headings that vary: "OBJECTS OF THE ISSUE", "MANAGEMENT'S DISCUSSION…" with a curly apostrophe, a heading split across two lines.
3. Offset found wrongly (footer has no number) — must fall back to a heading search, never cite a wrong page.
4. The zip has no PDF, or NSE returns an error page — the IPO shows "could not be read", the job goes on.
5. Starting the IPO scan while the share scan runs — refused with a busy message, nothing lost.

---

### Task 1: Find the key pages of an RHP

**Files:** Create `stock_research/rhp.py`; Test `tests/test_rhp.py`

**Interfaces — Produces:**
- `SECTIONS: list[tuple[str, re.Pattern, int]]` — (name, heading pattern, page budget), in the order above.
- `pick_pdf(zip_bytes: bytes) -> bytes | None` — the largest PDF that is not the GID; a bare PDF (not a zip) is returned as it is.
- `contents(texts: list[str]) -> dict[str, int]` — section name → printed start page, from the contents page among the first 15 pages.
- `printed_number(text: str) -> int | None` — the printed page number in a page's footer (last line that is a bare number).
- `key_pages(texts: list[str]) -> list[tuple[int, str]]` — (printed page, text) for each budgeted section, stopping at the next section's start; no page twice.
- `risk_headlines(pages: list) -> list[tuple[int, str]]` — (printed page, the page's risk headlines joined) from pdfplumber page objects of the risk section; the fallback above when fewer than 5.

- [ ] **Step 1: Write failing tests** — `test_contents_reads_section_pages` (synthetic contents page with dotted leaders, incl. "OBJECTS OF THE ISSUE" and a curly apostrophe → expected dict); `test_printed_number_from_footer`; `test_key_pages_maps_printed_to_pdf_with_offset` (texts where pdf index = printed + 4, budgets respected, next section stops early); `test_key_pages_falls_back_to_heading_search_without_footer_numbers`; `test_risk_headlines_joins_bold_lines_and_skips_table_headers` (fake page objects with `chars` carrying fontname/top/x0), `test_risk_headlines_falls_back_to_pages_when_few`, `test_pick_pdf_skips_gid` and `test_pick_pdf_accepts_bare_pdf`; `test_key_pages_empty_when_no_contents`.
- [ ] **Step 2:** `cd stock-research && .venv/bin/python -m pytest -q tests/test_rhp.py` — Expected: FAIL (no module).
- [ ] **Step 3:** Implement. Offset: for a section's printed start, look ±10 pdf pages around `printed + 4` for the page whose `printed_number` equals it; otherwise the first page from index 15 whose first 300 characters match the section heading; otherwise skip the section.
- [ ] **Step 4:** Run tests — Expected: PASS. Live check on the Oswal Cables RHP in the scratchpad: 82 risk headlines, five parts found, about 50,000 characters, risk factors start printed p. 30.
- [ ] **Step 5:** Commit.

### Task 2: Download and store an IPO's RHP once

**Files:** Modify `stock_research/rhp.py`; Test `tests/test_rhp.py`; Modify `tests/conftest.py`

**Interfaces — Produces:** `fetch(symbol: str, company: str, url: str, get=None) -> str | None` — the stored doc_id for `IPO:<SYMBOL>` (doc_type `rhp`, title `RHP`, body pages marked `[p. <printed>]`); an existing one is reused without downloading; None when nothing could be read. Consumes `storage.add_document`, `storage.make_id`.

- [ ] **Step 1: Failing tests** — `test_fetch_stores_key_pages_with_printed_numbers` (fake `get` returning a zip built in the test with a GID and an RHP made from text pages via a tiny PDF fixture or a monkeypatched `_texts`); `test_fetch_reuses_stored_document`; `test_fetch_returns_none_for_zip_without_pdf`.
- [ ] **Step 2:** Run — Expected: FAIL.
- [ ] **Step 3:** Implement; PDF text via pdfplumber in `_texts(pdf_bytes) -> list[str]` (monkeypatchable). Add `rhp._get` to the conftest block.
- [ ] **Step 4:** Run — PASS. **Step 5:** Commit.

### Task 3: Read an IPO in the shared background job

**Files:** Modify `stock_research/reading.py`; Create `stock_research/ipo_reading.py`; Test `tests/test_ipo_reading.py`

**Interfaces — Consumes:** `rhp.fetch`, `ipo.issues`, `ipo.detail`, `news.google_news`, `reading.read_document`, `reading.read_headlines`, `reading._combine`.
**Produces:**
- `reading.start(symbols, ask=None, one=None) -> bool` — `one(symbol, ask, progress)` defaults to `_read_one`; same lock, same `_job`.
- `ipo_reading.targets() -> list[dict]` — open and upcoming IPOs `{key: "IPO:<SYM>", symbol, series, company}`.
- `ipo_reading.read_one(key, ask=None, progress=None) -> None` — fetch RHP + `google_news(key, f"{company} IPO")`, read, combine, save to `share_readings` under `key` (docs = [rhp doc_id] or []). Nothing saved when neither the RHP nor any headline was read.
- `ipo_reading.start(ask=None) -> bool` — `reading.start([t["key"] for t in targets()], ask, one=read_one)`.

- [ ] **Step 1: Failing tests** — `test_start_uses_given_reader`; `test_ipo_start_refused_while_share_job_runs`; `test_read_one_saves_under_ipo_key_with_rhp_citations` (stub ask returning a point quoting an RHP page → `reading.latest("IPO:X")` holds it with doc `RHP`); `test_read_one_saves_nothing_when_no_document_and_no_news`; `test_targets_are_open_and_upcoming_only`.
- [ ] **Step 2:** Run — FAIL. **Step 3:** Implement. **Step 4:** Run full suite — PASS. **Step 5:** Commit.

### Task 4: The button and the section in the IPO window

**Files:** Modify `stock_research/sidebar_tools.py` (`_ipo_dialog`); Modify `stock_research/report.py` (reading-section heading as a parameter); Test `tests/test_ipo_view.py` (AppTest)

**Interfaces — Consumes:** `ipo_reading.start`, `reading.status`, `reading.latest`, the reading section builder in `report.py`.

- [ ] **Step 1: Failing tests** — `test_ipo_window_has_read_button`; `test_ipo_detail_shows_offer_document_section_when_read` (saved reading for `IPO:X` → heading "What the offer document and news say" and a point with "RHP p."); `test_ipo_detail_says_not_read_yet_otherwise`; `test_busy_message_when_job_running`.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Implement: button "Read IPO documents" (`:material/menu_book:`) under the tabs with a one-line progress fragment (`run_every=5` while running); the section drawn after "Dates to watch" with `report_view._draw`; caption "Shown only; not used in the apply/skip call."
- [ ] **Step 4:** Run full suite — PASS. Live check: run the scan on the open IPOs, open one, confirm points and page citations against the RHP; then clean up nothing (IPO readings are real data, not test rows).
- [ ] **Step 5:** Commit; update `stock-research/README.md` (one line under IPOs).
