"""Reading the news and filings: the local model reads every page, Python keeps only what it can prove.

Each official filing is stored page by page ([p. N] markers). It is split into chunks that fit the model's context; the model
gives notes on each chunk in a fixed JSON shape (good, bad, notice, watch, tone), every point with a verbatim quote and its page.
Python drops any point whose quote is not on that page, any number not inside its quote, and any advice or prediction. The notes
are combined into one summary per document and one per share, checked again and saved, so nothing is read twice.
Shown in the report only; never used in a call.
"""

import re

CHUNK_CHARS = 14_000          # up to about 6,700 tokens of dense filing text: room for the prompt and the answer within config.NUM_CTX (8192)
_MARK = re.compile(r"^\[p\. (\d+)\]\s*$", re.M)


def pages(text: str) -> list[tuple[int, str]]:
    """[(page number, text)] from [p. N] markers; text with no markers is page 1."""
    marks = list(_MARK.finditer(text or ""))
    if not marks:
        return [(1, (text or "").strip())]
    out = []
    for m, nxt in zip(marks, marks[1:] + [None]):
        out.append((int(m.group(1)), text[m.end():nxt.start() if nxt else len(text)].strip()))
    return out


def chunk_pages(pgs: list[tuple[int, str]], max_chars: int = CHUNK_CHARS) -> list[list[tuple[int, str]]]:
    """Pages grouped into chunks of at most max_chars, whole pages together where they fit; a longer page is split into parts
    that keep its page number."""
    parts = [(n, t[i:i + max_chars]) for n, t in pgs for i in range(0, max(len(t), 1), max_chars)]
    chunks, cur, size = [], [], 0
    for n, t in parts:
        if cur and size + len(t) > max_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append((n, t))
        size += len(t)
    if cur:
        chunks.append(cur)
    return chunks


# Annual-report pages that never carry a point worth keeping: voting and proxy instructions, the auditor's report, the BRSR,
# statutory annexures and the notes to the accounts (Python already has the figures). Measured on the saved readings: these pages
# are 14% of all text read and lost 6 minor points (e-voting dates, an EV charger). Only annual reports: quarterly results put
# acquisitions and exceptional items on pages that also say "Ind AS" and "Chartered Accountants", so those are read in full.
BOILERPLATE = re.compile(
    r"login method|evoting\.nsdl|remote e-?voting|proxy form|attendance slip|none of the directors or key managerial|"
    r"key audit matters?|business responsibility and sustainability|essential indicators|leadership indicators|"
    r"secretarial audit report|form (no\.? )?mr-?3|form aoc|report on corporate governance|corporate governance report|"
    r"notes to (the )?(standalone |consolidated )?financial statements|statement of changes in equity|"
    r"particulars of employees|conservation of energy", re.I)


def useful_pages(pgs: list[tuple[int, str]], kind: str) -> list[tuple[int, str]]:
    """The pages worth sending to the model: an annual report without its boilerplate pages; any other filing whole.
    If every page looks like boilerplate the report is kept whole, so a document is never read as empty."""
    if kind != "annual_report":
        return pgs
    keep = [(n, t) for n, t in pgs if not BOILERPLATE.search(t)]
    return keep or pgs


FIELDS = ("good", "bad", "notice", "watch")
TONES = ("confident", "steady", "cautious", "defensive", "unclear")
MAX_POINTS, MAX_TEXT = 3, 160
ADVICE = re.compile(r"\b(should|recommend\w*|target price|price target|will (rise|fall|go up|go down)|undervalued|overvalued|"
                    r"(good|right|bad) time to (buy|sell|invest)|worth buying|(buy|sell|hold|accumulate) (the|this) (stock|share)s?|"
                    r"investors (should|must|can)|upside|multibagger)\b", re.I)    # advice and price predictions, not company facts
_NUM = re.compile(r"\d+(?:\.\d+)?")


def normalise(text: str) -> str:
    """Lower case, plain quotes and dashes, one space: so a quote matches its page despite PDF spacing."""
    t = (text or "").lower().translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", " ": " "}))
    return " ".join(t.replace('"', "").split())


def _numbers(text: str) -> set[str]:
    return set(_NUM.findall((text or "").replace(",", "")))


def _table_row(quote: str) -> bool:
    """A bare row of a table ('PROFIT BEFORE TAX 10241.16 13390.83'): two or more numbers and only a few words, so it does not
    say which number is which period."""
    numbers = len(_NUM.findall(quote.replace(",", "")))
    few_words = len(re.findall(r"[A-Za-z]{2,}", quote)) <= 6
    capitals = not re.search(r"[a-z]", quote)                # statement rows are printed in capitals
    return numbers >= 2 and (few_words or capitals)


def _ok(p: dict, page_text: dict) -> bool:
    if not isinstance(p, dict):
        return False
    text, quote = str(p.get("text", "")), str(p.get("quote", ""))
    if not text or not quote or len(text) > MAX_TEXT or ADVICE.search(text) or _table_row(quote):
        return False
    try:
        page = page_text.get((str(p.get("doc", "")), int(p.get("page"))))
    except (TypeError, ValueError):
        return False
    if page is None or normalise(quote) not in normalise(page):
        return False
    return _numbers(text) <= _numbers(quote)


def check_points(summary: dict, page_text: dict) -> dict:
    """Only the fixed fields; every point whose quote is on its cited page, with no number beyond its quote and no advice or
    prediction; at most 3 per field. A tone word outside the five allowed becomes 'unclear'."""
    summary = summary if isinstance(summary, dict) else {}
    out = {}
    for f in FIELDS:
        pts = summary.get(f) if isinstance(summary.get(f), list) else []
        out[f] = [{k: p[k] for k in ("text", "quote", "doc", "page")} for p in pts if _ok(p, page_text)][:MAX_POINTS]
    tone = summary.get("tone") if isinstance(summary.get("tone"), dict) else {}
    word = str(tone.get("word", "")).lower()
    line = str(tone.get("line", ""))[:MAX_TEXT]
    out["tone"] = {"word": word if word in TONES else "unclear", "line": "" if ADVICE.search(line) else line}
    return out


_POINT = {"type": "object", "additionalProperties": False, "required": ["text", "quote", "doc", "page"],
          "properties": {"text": {"type": "string", "maxLength": MAX_TEXT}, "quote": {"type": "string"},
                         "doc": {"type": "string"}, "page": {"type": "integer"}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": [*FIELDS, "tone"],
          "properties": {**{f: {"type": "array", "maxItems": MAX_POINTS, "items": _POINT} for f in FIELDS},
                         "tone": {"type": "object", "additionalProperties": False, "required": ["word", "line"],
                                  "properties": {"word": {"type": "string", "enum": list(TONES)},
                                                 "line": {"type": "string", "maxLength": MAX_TEXT}}}}}

SYSTEM = """You read pages of a company's documents and fill in a fixed form. Answer only with the JSON form. Rules:
- Use only what these pages say. No outside knowledge, no guesses, nothing about the share price.
- good: facts that help the business. bad: facts that hurt it. notice: changes worth knowing (rating, auditor, management,
  deals, guidance). watch: what these pages say could change sales, margins, debt or risk.
- Every point: one short plain line (under 160 characters), a quote copied word for word from one page, the document name
  you were given, and that page's number from its [p. N] marker. Use only numbers that appear in your quote.
- Quote sentences, not rows of a table: a row of numbers does not say which period each number is.
- At most 3 points per list. If a list has nothing, leave it empty.
- tone: how management sounds in these pages, one of confident, steady, cautious, defensive, unclear, and one line why.
- Never give advice, opinions on the stock, price targets or predictions. Never use the words should, recommend, upside."""


def _prompt(chunk: list[tuple[int, str]], doc: str) -> str:
    return f"Document: {doc}\n\n" + "\n\n".join(f"[p. {n}]\n{t}" for n, t in chunk)


def read_chunk(chunk: list[tuple[int, str]], doc: str, ask=None, model: str | None = None) -> dict:
    """The model's notes on one chunk, checked: only points whose quote is on the cited page of this chunk survive."""
    from stock_research import config, llm
    ask = ask or llm.chat_json
    answer = ask(model or config.ASK_MODEL, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": _prompt(chunk, doc)}], SCHEMA)
    page_text = {}
    for n, t in chunk:
        page_text[(doc, n)] = page_text.get((doc, n), "") + " " + t
    return check_points(answer, page_text)


COMBINE = """Below are points already taken from one or more documents, as JSON. Pick the most important points for the form:
at most 3 per list, the clearest first, no repeats. Copy each chosen point's text, quote, doc and page exactly as given;
do not write new points or change quotes. For tone, choose one word and one line from what the points show.
Answer only with the JSON form."""

_SCHEMA_SQL = """CREATE TABLE IF NOT EXISTS readings (doc_id TEXT, model TEXT, at TEXT, summary TEXT, PRIMARY KEY (doc_id, model));
CREATE TABLE IF NOT EXISTS share_readings (symbol TEXT, model TEXT, at TEXT, summary TEXT, docs TEXT, PRIMARY KEY (symbol, model));"""
NOTHING = {"good": [], "bad": [], "notice": [], "watch": [], "tone": {"word": "unclear", "line": "nothing found"}}


def _connect():
    from stock_research import storage
    return storage.connect(_SCHEMA_SQL)


READER_VERSION = 3          # raise when the prompt or the checks change, so saved readings are read again under the new rules


def _model() -> str:
    """The key saved readings are kept under: the model and the version of the reading rules."""
    from stock_research import config
    return f"{config.ASK_MODEL}#v{READER_VERSION}"


def official(symbol: str) -> list[dict]:
    """The share's stored official documents with their ids, newest first: [{'doc_id', 'kind', 'title', 'date', 'label'}]."""
    from contextlib import closing
    from stock_research import news, storage
    with closing(storage.connect()) as conn:
        rows = conn.execute(f"SELECT doc_id, doc_type, title, published FROM documents WHERE symbol = ? AND doc_type IN "
                            f"({','.join('?' * len(news.OFFICIAL_KINDS))}) ORDER BY published DESC", (symbol, *news.OFFICIAL_KINDS)).fetchall()
    out, seen = [], {}
    rows = [r for r in rows if not news.SKIP.search(r[2] or "")]      # notices stored before they were skipped at download
    for d, k, t, p in rows:
        label = f"{k.replace('_', ' ')} {p}".strip()
        seen[label] = seen.get(label, 0) + 1
        out.append({"doc_id": d, "kind": k, "title": t, "date": p, "label": label if seen[label] == 1 else f"{label} ({seen[label]})"})
    return out             # labels are unique, so two documents' pages never overwrite each other


def _saved(doc_id: str) -> dict | None:
    import json
    from contextlib import closing
    with closing(_connect()) as conn:
        row = conn.execute("SELECT summary FROM readings WHERE doc_id = ? AND model = ?", (doc_id, _model())).fetchone()
    return json.loads(row[0]) if row else None


def _save(doc_id: str, summary: dict) -> None:
    import json
    from contextlib import closing
    from datetime import datetime
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO readings VALUES (?, ?, ?, ?)", (doc_id, _model(), datetime.now().isoformat(timespec="seconds"), json.dumps(summary)))


def _combine(summaries: list[dict], page_text: dict, ask) -> dict:
    """One tightly held call choosing the best points from several summaries; checked against every page they came from."""
    import json
    useful = [s for s in summaries if any(s.get(f) for f in FIELDS)]
    if not useful:
        tones = [s["tone"] for s in summaries if s.get("tone", {}).get("word") not in (None, "unclear")]
        return {**NOTHING, "tone": tones[0] if tones else NOTHING["tone"]}
    if len(useful) == 1:
        return check_points(useful[0], page_text)
    points = {f: [p for s in useful for p in s[f]] for f in FIELDS} | {"tones": [s["tone"] for s in useful]}
    from stock_research import config
    answer = ask(config.ASK_MODEL, [{"role": "system", "content": SYSTEM + "\n\n" + COMBINE},
                            {"role": "user", "content": "Points:" + json.dumps(points, ensure_ascii=False)}], SCHEMA)
    return check_points(answer, page_text)


def _page_text(label: str, pgs: list[tuple[int, str]]) -> dict:
    out = {}
    for n, t in pgs:
        out[(label, n)] = out.get((label, n), "") + " " + t
    return out


def read_document(doc: dict, ask=None, progress=None) -> dict:
    """One document's checked summary: each chunk read, then combined. Saved per model; a saved one is returned as it is."""
    from stock_research import llm, storage
    ask = ask or llm.chat_json
    have = _saved(doc["doc_id"])
    if have is not None:
        return have
    text = storage.document_text(doc["doc_id"])
    if not text or not text.strip():                  # stored before whole texts were kept: nothing to read, and nothing saved
        return NOTHING
    pgs = pages(text)
    chunks = chunk_pages(useful_pages(pgs, doc.get("kind", "")), CHUNK_CHARS)    # quotes are still checked against every page
    notes = []
    for i, c in enumerate(chunks, 1):
        if progress:
            progress(f"Reading {doc['label']}: part {i} of {len(chunks)}")
        notes.append(read_chunk(c, doc["label"], ask=ask))
    summary = _combine(notes, _page_text(doc["label"], pgs), ask)
    _save(doc["doc_id"], summary)
    return summary


def _headlines(symbol: str) -> list[dict]:
    from stock_research import research
    return research.headlines(symbol, limit=20)


def read_headlines(symbol: str, ask=None) -> tuple[dict, dict]:
    """(summary, page text) for the recent headlines, read as one document called 'news', each headline a page.
    Saved under the set of headlines, so new headlines are read again."""
    from stock_research import llm, storage
    heads = _headlines(symbol)
    if not heads:
        return NOTHING, {}
    pgs = [(i, f"{h['title']} ({h.get('source', '')}, {h.get('published', '')})") for i, h in enumerate(heads, 1)]
    key = "news:" + storage.make_id(symbol, *[h["title"] for h in heads])
    have = _saved(key)
    if have is None:
        notes = [read_chunk(c, "news", ask=ask or llm.chat_json) for c in chunk_pages(pgs, CHUNK_CHARS)]
        have = _combine(notes, _page_text("news", pgs), ask or llm.chat_json)
        _save(key, have)
    return have, _page_text("news", pgs)


def read_share(symbol: str, ask=None, progress=None) -> dict:
    """The share's checked summary over every stored official document and the recent headlines, saved with the documents used."""
    import json
    from contextlib import closing
    from datetime import datetime
    from stock_research import llm, storage
    ask = ask or llm.chat_json
    docs, texts = [], set()
    for d in official(symbol):                     # the same file filed twice under two titles is read once
        body = " ".join((storage.document_text(d["doc_id"]) or "").split())
        if body in texts:
            continue
        texts.add(body)
        docs.append(d)
    summaries, page_text = [], {}
    for d in docs:
        summaries.append(read_document(d, ask=ask, progress=progress))
        page_text |= _page_text(d["label"], pages(storage.document_text(d["doc_id"]) or ""))
    news_summary, news_pages = read_headlines(symbol, ask=ask)
    summaries.append(news_summary)
    page_text |= news_pages
    out = _combine(summaries, page_text, ask)
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO share_readings VALUES (?, ?, ?, ?, ?)",
                     (symbol, _model(), datetime.now().isoformat(timespec="seconds"), json.dumps(out), json.dumps([d["doc_id"] for d in official(symbol)])))
    return out


def latest(symbol: str) -> dict | None:
    """{'summary', 'at', 'docs'}: the share's last saved reading for the current model, or None."""
    import json
    from contextlib import closing
    with closing(_connect()) as conn:
        row = conn.execute("SELECT summary, at, docs FROM share_readings WHERE symbol = ? AND model = ?", (symbol, _model())).fetchone()
    return {"summary": json.loads(row[0]), "at": row[1], "docs": json.loads(row[2])} if row else None


# ---------------------------------------------------------------- reading in the background, one share at a time

import threading

_lock = threading.Lock()
_job: dict = {"running": False, "done": 0, "total": 0, "current": "", "step": "", "errors": [], "started": ""}


def followed() -> list[str]:
    """The listed shares you follow: My holdings first, then My journal, then shares you looked up; no repeats."""
    from stock_research import holdings, journal, storage
    out = []
    add = lambda s: s and s not in out and out.append(str(s).upper())
    for lot in holdings.lots():
        if lot.get("kind") == "share":
            add(lot.get("ident"))
    for e in journal.entries():
        if e.get("kind") == "share":
            add(e.get("ident"))
    for r in storage.recent(200, kind="analysis"):
        if (r.get("meta") or {}).get("type") == "share":
            add((r.get("meta") or {}).get("symbol"))
    return out


def _done_today(symbol: str) -> bool:
    from datetime import date
    have = latest(symbol)
    return bool(have) and have["at"][:10] == date.today().isoformat() and have["docs"] == [d["doc_id"] for d in official(symbol)]


def _read_one(symbol: str, ask=None, progress=None) -> None:
    """Fetch the share's newest filings (once a day), then read whatever is not read yet."""
    from stock_research import news
    if progress:
        progress("Fetching filings from NSE")
    news.fetch_official(symbol)
    if _done_today(symbol):
        return
    read_share(symbol, ask=ask, progress=progress)


def start(symbols: list[str], ask=None, one=None) -> bool:
    """Read these in the background, one at a time, with one(symbol, ask, progress) (a share's filings by default; IPOs pass
    their own reader). One job at a time for the one model: False if a reading job is already running."""
    one = one or _read_one
    from datetime import datetime
    with _lock:
        if _job["running"]:
            return False
        _job.update(running=True, done=0, total=len(symbols), current="", step="", errors=[], started=datetime.now().isoformat(timespec="seconds"))

    def work():
        try:
            for sym in symbols:
                _job.update(current=sym, step="")
                try:
                    one(sym, ask=ask, progress=lambda m: _job.update(step=m))
                except Exception as exc:
                    _job["errors"].append(f"{sym}: {type(exc).__name__}: {str(exc)[:100]}")
                _job["done"] += 1
        finally:
            _job.update(running=False, current="", step="")
    threading.Thread(target=work, name="reading", daemon=True).start()
    return True


AUTO_EVERY = 180                # seconds: how often the app checks for anything new to read while it runs
_auto: dict = {"started": False}


def auto_tick() -> None:
    """Start reading the followed shares unless a reading job is already running. Shares already read today with no new
    filings are skipped inside the job, so after the first pass a tick only fetches NSE's filing list."""
    if not status()["running"] and (shares := followed()):
        start(shares)


def ensure_auto() -> None:
    """Once per app process: a background loop that calls auto_tick every AUTO_EVERY seconds while the app is running."""
    import time
    with _lock:
        if _auto["started"]:
            return
        _auto["started"] = True

    def loop():
        while True:
            try:
                auto_tick()
            except Exception:
                pass
            time.sleep(AUTO_EVERY)
    threading.Thread(target=loop, name="auto-reading", daemon=True).start()


def status() -> dict:
    """{'running', 'done', 'total', 'current', 'step', 'errors', 'started'} of the reading job."""
    return {**_job, "errors": list(_job["errors"])}
