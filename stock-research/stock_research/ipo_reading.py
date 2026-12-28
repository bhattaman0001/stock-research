"""Reading open and upcoming IPOs: the key pages of each offer document (rhp.py) and its recent news, read by the local model
with the same checks as a share's filings (reading.py), in the same one-at-a-time background job. Saved under IPO:<SYMBOL> so it
never mixes with the share's own reading once it lists. Shown in the IPO window only; never used in the apply/skip call."""

import re

_SUFFIX = re.compile(r"\s+(limited|ltd\.?)$", re.I)


def targets() -> list[dict]:
    """[{key, symbol, series, company}] for the IPOs open now or opening soon, from NSE's list."""
    from stock_research import ipo, rhp
    return [{"key": rhp.key(r["symbol"]), "symbol": r["symbol"], "series": r["series"], "company": r["company"]}
            for r in ipo.issues() if r.get("status") in ("Open", "Upcoming")]


def short_name(company: str) -> str:
    """'Oswal Cables Limited' -> 'Oswal Cables': how the news writes it."""
    return _SUFFIX.sub("", (company or "").strip())


def read_one(key: str, ask=None, progress=None) -> None:
    """Fetch this IPO's offer document (once) and news, read both, and save the checked summary under its key.
    Nothing is saved when there was nothing to read. A failed download is raised after the news is fetched, so the job notes it."""
    import json
    from contextlib import closing
    from datetime import datetime
    from stock_research import ipo, llm, news, reading, rhp, storage
    ask = ask or llm.chat_json
    symbol = key.removeprefix("IPO:")
    t = next((x for x in targets() if x["key"] == key), {"symbol": symbol, "series": "EQ", "company": symbol})
    failed = None
    doc_id = rhp.stored(symbol)
    if not doc_id:
        if progress:
            progress("Downloading the offer document from NSE")
        url = (ipo.detail(symbol, t["series"]) or {}).get("rhp")
        try:
            doc_id = rhp.fetch(symbol, t["company"], url) if url else None
        except Exception as exc:
            failed = exc
        if not doc_id and not failed:
            failed = RuntimeError("no offer document could be read" + ("" if url else " (NSE lists none)"))
    try:
        news.google_news(key, short_name(t["company"]))
    except Exception:
        pass
    summaries, page_text = [], {}
    if doc_id:
        doc = {"doc_id": doc_id, "kind": "rhp", "label": "RHP"}
        summaries.append(reading.read_document(doc, ask=ask, progress=progress))
        page_text |= reading._page_text("RHP", reading.pages(storage.document_text(doc_id) or ""))
    heads, head_pages = reading.read_headlines(key, ask=ask)
    if head_pages:
        summaries.append(heads)
        page_text |= head_pages
    if summaries:
        out = reading._combine(summaries, page_text, ask)
        with closing(reading._connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO share_readings VALUES (?, ?, ?, ?, ?)",
                         (key, reading._model(), datetime.now().isoformat(timespec="seconds"), json.dumps(out), json.dumps([doc_id] if doc_id else [])))
    if failed:
        raise failed


def start(ask=None) -> bool:
    """Read every open and upcoming IPO in the background. False if a reading job (shares or IPOs) is already running."""
    from stock_research import reading
    if reading.status()["running"]:                    # checked before asking NSE for the list
        return False
    return reading.start([t["key"] for t in targets()], ask=ask, one=read_one)
