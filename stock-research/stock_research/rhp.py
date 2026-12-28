"""The key pages of an IPO's offer document (the red herring prospectus, RHP), found from its table of contents.

An RHP runs to 300-600 pages; reading it all would take hours on a laptop. Every RHP follows SEBI's layout, so the table of
contents names the sections and their printed pages. We keep:
  - every risk factor's numbered bold headline (each states one risk in a sentence; the paragraphs under it add detail),
  - the first pages of: summary of financial information, objects of the offer (what the money is for), our business, and
    outstanding litigation.
Pages are stored with their PRINTED page numbers, so a point's citation can be found in the RHP. Shown only; never used in a call.
"""

import io
import re
import zipfile

# (name, title pattern in the contents, pages read); risk factors are read as headlines, so their budget is None
SECTIONS = [
    ("Risk factors", re.compile(r"risk factors", re.I), None),
    ("Summary of financial information", re.compile(r"summary of (the )?(restated )?financial information", re.I), 2),
    ("Objects of the offer", re.compile(r"objects? of the (offer|issue)", re.I), 3),
    ("Our business", re.compile(r"our business", re.I), 2),
    ("Outstanding litigation", re.compile(r"outstanding litigation", re.I), 2),
]
RISK_FALLBACK_PAGES = 8        # a PDF without bold fonts: read the first pages of risk factors instead
MIN_HEADLINES = 5
_ENTRY = re.compile(r"^(.*?)\s*(?:\.{3,}|…+)[.…\s]*(\d{1,4})\s*$")
_SECTION_PREFIX = re.compile(r"^section\s+[ivxlc]+\s*[-–—:]?\s*", re.I)
_GID = re.compile(r"(^|[^a-z])gid([^a-z]|$)|general information", re.I)
_RISK_START = re.compile(r"^\d{1,3}\.\s?\S")


def _clean_title(t: str) -> str:
    t = t.replace("’", "'").replace("‘", "'")
    return " ".join(_SECTION_PREFIX.sub("", t.strip()).split())


def toc(texts) -> list[tuple[str, int]]:
    """[(title, printed page)] from the table of contents among the first 15 pages (it may run over two). A title split over two
    lines is joined. Empty if there is no contents page."""
    start = next((i for i in range(min(15, len(texts)))           # the page that looks like one, not a cover that says "contents"
                  if sum(bool(_ENTRY.match(ln.strip())) for ln in (texts[i] or "").splitlines()) >= 5), None)
    if start is None:
        return []
    out = []
    for i in range(start, min(start + 3, len(texts))):
        page, carry, found = texts[i] or "", "", 0
        for line in page.splitlines():
            m = _ENTRY.match(line.strip())
            if m:
                out.append((_clean_title(f"{carry} {m.group(1)}"), int(m.group(2))))
                carry, found = "", found + 1
            elif _SECTION_PREFIX.match(line.strip()):           # "SECTION III: INTRODUCTION" heads a group; it is not part of the next title
                carry = ""
            elif line.strip() and "CONTENTS" not in line.upper():
                carry = f"{carry} {line.strip()}" if carry else line.strip()
            else:
                carry = ""
        if i > start and not found:
            break
    return out


def contents(texts) -> dict[str, int]:
    """Our section name -> its printed start page, the first contents entry matching each section."""
    out = {}
    for title, page in toc(texts):
        for name, rx, _ in SECTIONS:
            if name not in out and rx.match(title):
                out[name] = page
    return out


def printed_number(text: str) -> int | None:
    """The printed page number: the page's last line when it is a bare number."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return int(lines[-1]) if lines and re.fullmatch(r"\d{1,4}", lines[-1]) else None


def _pdf_index(texts, printed: int, rx: re.Pattern) -> int | None:
    """The PDF page holding a printed page: the page whose footer says so (front matter makes the PDF run ahead by a few pages);
    else the first page after the contents that opens with the section's title; else None (never a guessed page)."""
    for off in range(0, 40):
        j = printed - 1 + off
        if 0 <= j < len(texts) and printed_number(texts[j]) == printed:
            return j
    for j in range(max(printed - 1, 5), min(printed + 60, len(texts))):
        if rx.search((texts[j] or "")[:300]):
            return j
    return None


def _spans(texts) -> list[tuple[str, int, int, int | None]]:
    """[(section name, pdf index of its start, printed start, printed start of the next contents entry)] for the sections found."""
    entries = toc(texts)
    starts = sorted({p for _, p in entries})
    out = []
    for name, page in contents(texts).items():
        rx = next(r for n, r, _ in SECTIONS if n == name)
        j = _pdf_index(texts, page, rx)
        if j is not None:
            out.append((name, j, page, next((p for p in starts if p > page), None)))
    return out


def key_pages(texts) -> list[tuple[int, str]]:
    """(printed page, text) for the budgeted sections, in page order: each within its budget and before the next section."""
    budget = {n: b for n, _, b in SECTIONS}
    seen, out = set(), []
    for name, j, page, nxt in _spans(texts):
        if budget[name] is None:
            continue
        for k in range(budget[name]):
            n = page + k
            if (nxt is not None and n >= nxt) or j + k >= len(texts) or n in seen:
                break
            seen.add(n)
            out.append((n, (texts[j + k] or "").strip()))
    return sorted(out)


def _bold_lines(page) -> list[tuple[float, str]]:
    rows: dict[int, list] = {}
    for ch in getattr(page, "chars", []) or []:
        if "bold" in (ch.get("fontname") or "").lower():
            rows.setdefault(round(ch["top"]), []).append(ch)
    return [(top, "".join(c["text"] for c in sorted(cs, key=lambda c: c["x0"])).strip()) for top, cs in sorted(rows.items())]


def risk_headlines(pages: list[tuple[int, object]]) -> list[tuple[int, str]]:
    """(printed page, that page's risk headlines, one per line) from the risk-factor pages. A headline starts with its number
    ("12. ...") and continues on the bold lines just below it; other bold text (table headers) is left out. With fewer than
    MIN_HEADLINES found (no bold fonts), the first RISK_FALLBACK_PAGES pages' text instead."""
    out, count = [], 0
    for n, page in pages:
        heads, cur, prev = [], None, None
        for top, s in _bold_lines(page):
            if _RISK_START.match(s):
                cur = [s]
                heads.append(cur)
            elif cur is not None and prev is not None and top - prev < 16 and len(s) > 20 and not s.lower().startswith("particulars"):
                cur.append(s)
            else:
                cur = None
            prev = top
        if heads:
            count += len(heads)
            out.append((n, "\n".join(" ".join(h) for h in heads)))
    if count >= MIN_HEADLINES:
        return out
    return [(n, (page.extract_text() or "").strip()) for n, page in pages[:RISK_FALLBACK_PAGES]]


def pick_pdf(data: bytes) -> bytes | None:
    """The RHP from NSE's download: a zip's largest PDF that is not the General Information Document (GID), or a bare PDF."""
    if data[:5] == b"%PDF-":
        return data
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            pdfs = [i for i in z.infolist() if i.filename.lower().endswith(".pdf")]
            if len(pdfs) > 1:                                  # NSE adds its General Information Document (GID) beside the RHP
                pdfs = [i for i in pdfs if not _GID.search(i.filename)] or pdfs
            if not pdfs:
                return None
            return z.read(max(pdfs, key=lambda i: i.file_size))
    except zipfile.BadZipFile:
        return None


class _Texts:
    """Page texts extracted only when asked for: a 549-page RHP is only partly needed."""

    def __init__(self, pdf):
        self.pdf, self.cache = pdf, {}

    def __len__(self):
        return len(self.pdf.pages)

    def __getitem__(self, i):
        if i not in self.cache:
            self.cache[i] = self.pdf.pages[i].extract_text() or ""
        return self.cache[i]


def _open(data: bytes):
    """(page texts, page objects) of a PDF."""
    import pdfplumber
    pdf = pdfplumber.open(io.BytesIO(data))
    return _Texts(pdf), pdf.pages


def _get(url: str) -> bytes:
    from stock_research import news
    return news._nse(url, False)


def key(symbol: str) -> str:
    return f"IPO:{symbol.upper()}"


def stored(symbol: str) -> str | None:
    from contextlib import closing
    from stock_research import storage
    with closing(storage.connect()) as conn:
        row = conn.execute("SELECT doc_id FROM documents WHERE symbol = ? AND doc_type = 'rhp'", (key(symbol),)).fetchone()
    return row[0] if row else None


def fetch(symbol: str, company: str, url: str, get=None) -> str | None:
    """The stored key pages of this IPO's RHP (doc id), downloading it the first time. None if nothing could be read."""
    from stock_research import storage
    have = stored(symbol)
    if have:
        return have
    data = pick_pdf((get or _get)(url))
    if not data:
        return None
    texts, pages = _open(data)
    spans = _spans(texts)
    parts = list(key_pages(texts))
    risk = next(((j, page, nxt) for name, j, page, nxt in spans if name == "Risk factors"), None)
    if risk:
        j, page, nxt = risk
        end = (nxt - page) if nxt else 60
        parts += risk_headlines([(page + k, pages[j + k]) for k in range(end) if j + k < len(pages)])
    if not parts:
        return None
    body = "\n\n".join(f"[p. {n}]\n{t}" for n, t in sorted(parts) if t)
    storage.add_document(key(symbol), "rhp", "RHP", "", url, "NSE", body)
    return stored(symbol)


