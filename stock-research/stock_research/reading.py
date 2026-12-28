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
