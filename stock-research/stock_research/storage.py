"""Storage: the research database, the query log and per-stock log files.

Parts (each section below keeps its own notes):
  db: Research database (SQLite): documents, chunks, local-model call log and fetch log (vectors live in LanceDB).
  querylog: Every query and its full response, saved the moment it is answered: one row in research.db (table query_log) and one JSON line in
  stocklog: One append-only log file per stock: data/logs/stocks/<SYMBOL>.log.
"""

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

from stock_research import config


# ====================================================================================================
# db
# Research database (SQLite): documents, chunks, local-model call log and fetch log (vectors live in LanceDB).
# ====================================================================================================

# ---------------------------------------------------------------- research database

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY, symbol TEXT, doc_type TEXT, title TEXT, published TEXT,
    url TEXT, source TEXT, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS doc_text (doc_id TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY, doc_id TEXT, idx INTEGER, text TEXT);
CREATE TABLE IF NOT EXISTS fetch_log (
    source TEXT, key TEXT, fetched_at TEXT, PRIMARY KEY (source, key));
"""


def connect(*schemas: str) -> sqlite3.Connection:
    """The research database, with the base tables and any module's own (each a CREATE ... IF NOT EXISTS script)."""
    config.DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(config.RESEARCH_DB)
    for script in (_SCHEMA, *schemas):
        conn.executescript(script)
    return conn


def enable_wal() -> None:
    """Both databases in WAL mode: readers no longer wait for a writer, so the checker, the reading loop and the jobs can
    write while pages read. The mode is stored in the file, so once is enough; every later connection uses it. Back up a
    database with its -wal and -shm files, or with sqlite's .backup, never by copying the .db file alone."""
    config.DATA_DIR.mkdir(exist_ok=True)
    for path in (config.RESEARCH_DB, config.DB_PATH, config.BARS_DB):
        with closing(sqlite3.connect(path)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")


def make_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def chunk_text(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    """Split on paragraph boundaries into ~size-char chunks with a small overlap for context."""
    paras = [p.strip() for p in text.replace("\r", "").split("\n\n") if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        while len(p) > size:                       # one giant paragraph: hard-split it
            if cur:
                chunks.append(cur); cur = ""
            chunks.append(p[:size]); p = p[size - overlap:]
        if len(cur) + len(p) + 2 > size and cur:
            chunks.append(cur)
            cur = cur[-overlap:] + "\n\n" + p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return chunks


def add_document(symbol: str, doc_type: str, title: str, published: str, url: str, source: str, body: str) -> bool:
    """Insert a document + its chunks. Returns False if we already had it (dedupe by symbol+url/title)."""
    doc_id = make_id(symbol, doc_type, url or title)
    with closing(connect()) as conn, conn:
        if conn.execute("SELECT 1 FROM documents WHERE doc_id=?", (doc_id,)).fetchone():
            return False
        conn.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)",
                     (doc_id, symbol, doc_type, title, published, url, source, datetime.now().isoformat(timespec="seconds")))
        for i, c in enumerate(chunk_text(body or title)):
            conn.execute("INSERT INTO chunks VALUES (?,?,?,?)", (f"{doc_id}:{i}", doc_id, i, c))
        conn.execute("INSERT OR REPLACE INTO doc_text VALUES (?, ?)", (doc_id, body or title))       # the whole text, for reading
    return True


def document_text(doc_id: str) -> str | None:
    """A document's whole text as stored (filings carry [p. N] page markers), or None for documents stored before it was kept."""
    with closing(connect()) as conn:
        row = conn.execute("SELECT body FROM doc_text WHERE doc_id = ?", (doc_id,)).fetchone()
    return row[0] if row else None


def delete_document(doc_id: str) -> None:
    """Remove a document, its chunks, its text and its search vectors."""
    with closing(connect()) as conn, conn:
        for table in ("documents", "chunks", "doc_text"):
            conn.execute(f"DELETE FROM {table} WHERE doc_id = ?", (doc_id,))
    try:
        from stock_research import llm
        llm._vector_table().delete(f"id LIKE '{doc_id}:%'")
    except Exception:
        pass


# ====================================================================================================
# querylog
# Every query and its full response, saved the moment it is answered: one row in research.db (table query_log) and one JSON line in
# data/logs/queries.log. Nothing depends on the browser, so refreshing or closing the page loses nothing.
#
# Kinds:
#   lookup   : a search in "Look up any investment": the query and every match offered
#   analysis : the investment the person picked and Python's full result (as the fact lines the model would get)
#   ask      : a question in "Ask a question": the answer, the model, the seconds taken, the fact sheet it was given and the number check
# ====================================================================================================

LOG_FILE = config.DATA_DIR / "logs" / "queries.log"
_SCHEMA_querylog = """CREATE TABLE IF NOT EXISTS query_log (
    id TEXT PRIMARY KEY, ts TEXT, session TEXT, kind TEXT, query TEXT, response TEXT, meta TEXT);
CREATE INDEX IF NOT EXISTS query_log_ts ON query_log (ts);"""


def _connect() -> sqlite3.Connection:
    return connect(_SCHEMA_querylog)


def record(kind: str, query: str, response: str, session: str = "", **meta) -> dict:
    """Save one entry to both places and return it. A failure to write one place never stops the other, nor the app."""
    row = {"id": uuid.uuid4().hex, "ts": datetime.now().isoformat(timespec="seconds"), "session": session, "kind": kind,
           "query": query, "response": response, "meta": meta}
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    except OSError as exc:
        row["file_error"] = str(exc)
    try:
        with closing(_connect()) as conn, conn:
            conn.execute("INSERT INTO query_log VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (row["id"], row["ts"], session, kind, query, response, json.dumps(meta, ensure_ascii=False, default=str)))
    except sqlite3.Error as exc:
        row["db_error"] = str(exc)
    return row


def clear_history() -> int:
    """Delete every saved query and answer: the query_log table and the JSON log file. Returns how many rows were removed."""
    with closing(_connect()) as conn:
        n = conn.execute("DELETE FROM query_log").rowcount
        conn.commit()
    if LOG_FILE.exists():
        LOG_FILE.write_text("")
    return n


def recent(limit: int = 50, kind: str | None = None) -> list[dict]:
    """Latest entries first, from the database."""
    sql = "SELECT id, ts, session, kind, query, response, meta FROM query_log" + (" WHERE kind = ?" if kind else "") + " ORDER BY ts DESC, rowid DESC LIMIT ?"
    with closing(_connect()) as conn:
        rows = conn.execute(sql, ((kind, limit) if kind else (limit,))).fetchall()
    return [{"id": r[0], "ts": r[1], "session": r[2], "kind": r[3], "query": r[4], "response": r[5], "meta": json.loads(r[6] or "{}")} for r in rows]


# ====================================================================================================
# stocklog
# One append-only log file per stock: data/logs/stocks/<SYMBOL>.log.
#
# Every place that works on a stock writes here: adding it, each data pull, sector changes. One line per event:
#   2026-12-13 16:55:03 | OK   | news       | 17 headlines
#   2026-12-13 16:55:04 | FAIL | fundamentals | HTTPError 503: Service Unavailable
# Logging never raises: a full disk or a read-only folder must not break the work being logged.
# ====================================================================================================

STATUSES = ("OK", "FAIL", "WARN", "INFO")


def log_dir() -> Path:
    return config.DATA_DIR / "logs" / "stocks"


def path(symbol: str) -> Path:
    return log_dir() / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', symbol.strip().upper())}.log"


def write(symbol: str, action: str, status: str = "OK", detail: object = "") -> None:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    text = " ".join(str(detail).split())[:400]
    try:
        p = path(symbol)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} | {status:<4} | {action} | {text}\n")
    except OSError:
        pass


def attempt(symbol: str, action: str, fn, *args):
    """Run fn(*args), log OK with a short result or FAIL with the error, then return the result or re-raise the error."""
    try:
        result = fn(*args)
    except Exception as exc:
        write(symbol, action, "FAIL", f"{type(exc).__name__}: {exc}")
        raise
    write(symbol, action, "OK", result if isinstance(result, (int, float, str)) else "")
    return result


def read(symbol: str, last: int = 50) -> list[str]:
    try:
        return path(symbol).read_text(encoding="utf-8").splitlines()[-last:]
    except OSError:
        return []
