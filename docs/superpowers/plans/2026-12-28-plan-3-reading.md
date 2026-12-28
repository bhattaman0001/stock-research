# Plan 3: Reading the news and filings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The local model reads every stored official filing page by page and the recent headlines, and Python keeps only what it can prove: a fixed summary per share (good, bad, notice, watch: at most 3 points each, each with a verbatim quote and a page; plus tone) that the report (Plan 4) shows. It runs in the background when a share is opened, and from a "Read news and filings" button that works through the shares you follow.

**Architecture:** A new `reading.py` owns the pipeline: split a document into page-marked chunks that fit the model's context, ask the model for notes on each chunk with Ollama structured output (a JSON schema, temperature 0), check every point in Python (`check_points`), combine chunk notes into one document summary and document summaries into one share summary (each combine step is another tightly held model call, checked again), and save each step so nothing is read twice. A background job (the `scanner.start/status` pattern) runs one share at a time. `llm.py` gains `chat_json`. `news.py` stores PDFs with page markers.

**Tech Stack:** Python 3.11+, Ollama `/api/chat` with `format` = JSON schema, sqlite3, threading, Streamlit fragment for progress, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-report-and-data-design.md` ("Reading the news and filings (model, held tightly)"; "Calls made while writing this up": page numbers and two transcripts).

## Global Constraints

- The model only writes text; every quote is checked against the page it cites; a point that fails any check is dropped, never repaired by Python.
- Fixed output: `good`, `bad`, `notice`, `watch` (lists of at most 3 points `{"text", "quote", "doc", "page"}`), `tone` (`{"word": "confident"|"steady"|"cautious"|"defensive"|"unclear", "line": str}`). Nothing else is kept.
- Dropped automatically: a quote not found on the cited page (whitespace and case ignored); a number in `text` not present in `quote`; advice or prediction words in `text` (`buy`, `sell`, `invest`, `target price`, `will rise`, `will fall`, `should`, `recommend`, `undervalued`, `overvalued`); a point over 160 characters.
- Temperature 0; model `config.ASK_MODEL`; each saved result records the model name; a document is read again only if the model changes.
- Headlines are labelled "news, not verified"; filings "official filing". Not used in any call.
- Tests never call Ollama: `llm.chat_json` is injected or blocked in conftest.
- All existing tests keep passing (487 today). Branch `plan-3-reading`; "Merge into main?" at the end; on yes: fast-forward, test, delete branch, push.

## Review Focus

1. The model returns malformed JSON, an empty object, or extra fields: the chunk gives no points; the pipeline goes on.
2. A quote that spans two pages, or has different spacing or curly quotes from the PDF text: normalised before matching; still dropped if not on the cited page.
3. A share with no filings and no headlines: the summary is "nothing found" for every field, not an error.
4. The background job is started twice, or the app reruns while it works: one job per share at a time; a stopped job resumes, skipping saved documents.
5. A very long annual report (40 pages): chunked within the context limit; the run's time is shown so a slow share is visible.

---

### Task 1: Page-marked filings and two transcripts

**Files:** Modify `news.py` (`_pdf_text_from_bytes`, `nse_filings`, `fetch_official`); Test `tests/test_reading.py` (new)

**Interfaces:**
- `_pdf_text_from_bytes(data, max_pages) -> str` now prefixes each page with `[p. N]` on its own line.
- `nse_filings` keeps the two newest `transcript` filings within `config.OFFICIAL_MAX_PDFS` (raised to 5).
- `refetch_unmarked(symbol: str) -> int`: deletes this share's stored official documents with no `[p. ` marker (and their chunks and vectors) so the next `fetch_official(force=True)` stores them page-marked; returns how many.

- [ ] **Step 1:** Failing tests: a 2-page fake PDF (built with pdfplumber-readable bytes from a fixture, or by monkeypatching `pdfplumber.open`) gives `"[p. 1]\n…\n\n[p. 2]\n…"`; announcements with three transcripts pick the newest two; `refetch_unmarked` removes an unmarked transcript and keeps a marked one.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_reading.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run file + suite. Expected: pass.
- [ ] **Step 5: Commit** `"Store filings with page markers and keep the last two concall transcripts"`.

### Task 2: Pages and chunks

**Files:** Create `reading.py`; Test `test_reading.py`

**Interfaces:** `pages(text: str) -> list[tuple[int, str]]` (from `[p. N]` markers; text without markers is page 1); `chunk_pages(pages, max_chars: int = CHUNK_CHARS) -> list[list[tuple[int, str]]]` keeping whole pages together where they fit, splitting a page longer than `max_chars` into parts that keep its page number. `CHUNK_CHARS = 14_000` (about 3,500 tokens, leaving room for the prompt and answer in `config.NUM_CTX` 8192).

- [ ] **Step 1:** Failing tests: markers parsed; 5 pages of 6,000 chars → chunks of at most 14,000 chars, page numbers preserved and in order; a 30,000-char page split in 3 parts all numbered that page.
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass).
- [ ] **Step 5: Commit** `"Split documents into page-marked chunks that fit the model"`.

### Task 3: The checker

**Files:** `reading.py`; Test `test_reading.py`

**Interfaces:** `check_points(summary: dict, pages: dict[tuple[str, int], str]) -> dict` → the summary with only fields `good/bad/notice/watch/tone`, each list cut to 3, every point dropped that breaks a Global Constraints rule; `tone.word` not in the five words → `"unclear"`. `pages` maps `(doc, page)` to that page's text. `normalise(text) -> str` (lower case, curly quotes and dashes to plain, whitespace collapsed).

- [ ] **Step 1:** Failing tests, one per rule: quote on the cited page kept; same quote cited to the wrong page dropped; curly-quote and spacing differences still match; "Revenue up 18%" with quote lacking 18 dropped; "Investors should buy" dropped; a fourth point dropped; an extra field `"score"` removed; tone word "bullish" → "unclear".
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass).
- [ ] **Step 5: Commit** `"Python checks every point the model writes"`.

### Task 4: Asking the model, held tightly

**Files:** Modify `llm.py`; `reading.py`; Test `test_reading.py`; `tests/conftest.py` (block `llm.chat_json`)

**Interfaces:**
- `llm.chat_json(model: str, messages: list[dict], schema: dict, timeout: int = 600) -> dict`: one non-streamed `/api/chat` call with `"format": schema`, `"options": {"temperature": 0, "num_ctx": config.NUM_CTX}`, `"think": False`; returns the parsed object, `{}` on invalid JSON.
- `reading.SCHEMA` (the fixed output as JSON schema, `maxItems: 3`, `additionalProperties: false`), `reading.SYSTEM` (the tight prompt: only these fields; only what the text says; a verbatim quote and its page for every point; no advice, prices, predictions or outside knowledge; write "nothing found" by leaving a list empty).
- `read_chunk(chunk, doc: str, ask=llm.chat_json) -> dict` (checked by `check_points` against that chunk's pages).

- [ ] **Step 1:** Failing tests with a fake `ask`: the prompt sent contains each page marker and the schema; a fake answer with one good point quoted from page 2 survives; malformed/empty answers give an empty summary; conftest makes an unfaked `chat_json` raise.
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass).
- [ ] **Step 5: Commit** `"Ask the model for notes with a fixed JSON shape"`.

### Task 5: Document and share summaries, saved

**Files:** `reading.py`; Test `test_reading.py`

**Interfaces:**
- Tables `readings (doc_id TEXT, model TEXT, at TEXT, summary TEXT, PRIMARY KEY (doc_id, model))`, `share_readings (symbol TEXT, model TEXT, at TEXT, summary TEXT, docs TEXT, PRIMARY KEY (symbol, model))`.
- `read_document(doc: dict, ask=..., progress=None) -> dict`: chunk notes → one combine call (`COMBINE` prompt, same schema, given only the chunk points) → checked against all the document's pages → saved. A saved reading for the same model is returned without asking.
- `read_headlines(symbol: str, ask=...) -> dict`: the stored headlines (deduped as `research.headlines` does) as one document, each headline a "page", `doc` = "news".
- `read_share(symbol: str, ask=..., progress=None) -> dict`: every official document of the share plus the headlines → one combine call over the documents' points → checked → saved with the list of doc ids; `{"good": [], …, "tone": {"word": "unclear", "line": "nothing found"}}` when there is nothing to read.
- `latest(symbol: str) -> dict | None`: the saved share summary with `at` and `docs`.

- [ ] **Step 1:** Failing tests with a fake `ask` counting calls: a 2-chunk document makes 3 calls (2 chunks + combine), a second `read_document` makes 0; changing `config.ASK_MODEL` makes it read again; a share with nothing stored returns the empty summary; a combine answer quoting a page the document lacks is dropped.
- [ ] **Step 2–4:** Run (FAIL), implement, run file + suite (pass).
- [ ] **Step 5: Commit** `"Combine notes into a summary per document and per share, saved"`.

### Task 6: Reading in the background

**Files:** `reading.py`; Modify `sidebar_tools.py` (a "Read news and filings" button and its progress line); Test `test_reading.py`

**Interfaces:** `followed() -> list[str]` (symbols from `holdings.lots()`, `journal.entries()`, and listed-share searches in `storage.recent()`, de-duplicated, holdings first); `start(symbols: list[str], ask=None) -> bool` (False if a job is running); `status() -> {"running", "done", "total", "current", "step", "started"}`; one thread, one share at a time; each share fetches its filings first (`news.fetch_official(symbol)`) then `read_share`. Opening a share calls `start([symbol])` unless it is already read for this model and no new documents arrived.

- [ ] **Step 1:** Failing tests: `start` twice → second returns False; a job over two fake shares ends with `done == 2` and both summaries saved; a job stopped after share 1 and started again reads only share 2 (fake `ask` call count); `followed()` orders holdings first and drops duplicates.
- [ ] **Step 2–4:** Run (FAIL), implement (sidebar button tested with AppTest: it shows "Read news and filings" and, while a fake job runs, a progress line), run file + suite (pass).
- [ ] **Step 5: Commit** `"Read news and filings in the background, share by share"`.

### Task 7: On the card

**Files:** Modify `research.py`; Test `test_reading.py`

**Interfaces:** `card["reading"] = reading.latest(symbol)` (None if not read yet) and `card["reading_running"] = reading.status()["current"] == symbol`; `analyse_listed` calls `reading.start([symbol])` for company kinds after the calls are made. The verdict is identical with reading failing.

- [ ] **Step 1–4:** Failing test (fake `latest`/`start`), implement, run suite (pass).
- [ ] **Step 5: Commit** `"Put the news and filings summary on the share card"`.

### Task 8: Live check, review, clean-up

- [ ] **Step 1:** With Ollama running, read ITC end to end (`news.refetch_unmarked`, `fetch_official(force=True)`, `read_share`), timing each document; check three kept points by opening the cited page of the PDF; record times and any dropped-point reasons in the ledger.
- [ ] **Step 2:** Clean `query_log`/`decisions` rows if any were written (back up, exact ids).
- [ ] **Step 3:** Fresh whole-branch review; fix Critical/Important test-first; ask "Merge into main?".
