"""Reading the news and filings: the local model reads every page, Python keeps only what it can prove.

Each official filing is stored page by page ([p. N] markers). It is split into chunks that fit the model's context; the model
gives notes on each chunk in a fixed JSON shape (good, bad, notice, watch, tone), every point with a verbatim quote and its page.
Python drops any point whose quote is not on that page, any number not inside its quote, and any advice or prediction. The notes
are combined into one summary per document and one per share, checked again and saved, so nothing is read twice.
Shown in the report only; never used in a call.
"""

import re

CHUNK_CHARS = 14_000          # about 3,500 tokens: room for the prompt and the answer within config.NUM_CTX (8192)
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


def _ok(p: dict, page_text: dict) -> bool:
    if not isinstance(p, dict):
        return False
    text, quote = str(p.get("text", "")), str(p.get("quote", ""))
    if not text or not quote or len(text) > MAX_TEXT or ADVICE.search(text):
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
