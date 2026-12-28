"""Local models: the Ollama client (start it, list models, JSON and streamed chat, embeddings) and retrieval (RAG) over LanceDB."""

import json
import os
import re
import time
import urllib.request
from contextlib import closing
from datetime import date

from stock_research import config, storage


# ====================================================================================================
# llm
# The local model through Ollama. It never calculates: Python builds every fact sheet, the model writes it up or sorts a message.
# ====================================================================================================

# ---------------------------------------------------------------- Ollama client

def _call(path: str, payload: dict | None = None, timeout: int = 600) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(config.OLLAMA_URL + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


# Two parallel slots: the short "what is this message?" call and the answer each keep their own prompt cache, so the answer does not
# re-read its ~1,500-token fact sheet every time (that alone took ~9 s per question on an M1 Pro).
OLLAMA_ENV = {"OLLAMA_NUM_PARALLEL": "2", "OLLAMA_KEEP_ALIVE": "30m"}
OLLAMA_PLACES = ("~/.local/ollama/ollama", "/usr/local/bin/ollama", "/opt/homebrew/bin/ollama", "/Applications/Ollama.app/Contents/Resources/ollama",
                 "~/Applications/Ollama.app/Contents/Resources/ollama")


def ensure_ollama(wait: int = 45) -> str:
    """Start the local Ollama server if it is not running (the app's "Start the local model" button)."""
    import os
    import shutil
    import subprocess
    try:
        available_models()
        return "already running"
    except Exception:
        pass
    exe = shutil.which("ollama") or next((os.path.expanduser(p) for p in OLLAMA_PLACES if os.path.exists(os.path.expanduser(p))), None)
    if not exe:
        raise RuntimeError("Ollama is not installed (looked on the PATH and in " + ", ".join(OLLAMA_PLACES) + ")")
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=os.environ | OLLAMA_ENV)
    for _ in range(wait):
        time.sleep(1)
        try:
            available_models()
            return "started"
        except Exception:
            continue
    raise RuntimeError("Ollama did not start within 45 seconds")


def available_models() -> list[str]:
    return [m["name"] for m in _call("/api/tags", timeout=5).get("models", [])]


def warm_up(model: str) -> None:
    """Load the model into memory now (an empty request), so the first real question does not wait for it to load."""
    _call("/api/generate", {"model": model, "prompt": "", "keep_alive": config.KEEP_ALIVE, "options": {"num_ctx": config.NUM_CTX}}, timeout=180)




def embed(model: str, texts: list[str]) -> list[list[float]]:
    return _call("/api/embed", {"model": model, "input": texts})["embeddings"]


def chat_json(model: str, messages: list[dict], schema: dict, timeout: int = 600) -> dict:
    """One answer held to a JSON schema (Ollama structured output), temperature 0, no hidden reasoning. {} if the answer is not JSON."""
    payload = {"model": model, "stream": False, "think": False, "messages": messages, "format": schema,
               "options": {"temperature": 0, "num_ctx": config.NUM_CTX}, "keep_alive": config.KEEP_ALIVE}
    req = urllib.request.Request(config.OLLAMA_URL + "/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read())
    if body.get("error"):
        raise RuntimeError(body["error"])
    try:
        out = json.loads(body.get("message", {}).get("content", "") or "{}")
    except json.JSONDecodeError:
        return {}
    return out if isinstance(out, dict) else {}


def chat_stream(model: str, messages: list[dict], temperature: float = 0.3, num_ctx: int | None = None, timeout: int = 600, think: bool = False,
                num_predict: int | None = None):
    """Free-text chat turn, streamed: yields the reply piece by piece (the hidden reasoning, when `think`, is not yielded).
    Used by the question agent."""
    options = {"temperature": temperature, "num_ctx": num_ctx or config.NUM_CTX} | ({"num_predict": num_predict} if num_predict else {})
    payload = {"model": model, "stream": True, "think": think, "messages": messages, "options": options, "keep_alive": config.KEEP_ALIVE}
    req = urllib.request.Request(config.OLLAMA_URL + "/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for line in resp:
            if not line.strip():
                continue
            part = json.loads(line)
            if part.get("error"):
                raise RuntimeError(part["error"])
            if text := part.get("message", {}).get("content", ""):
                yield text
            if part.get("done"):
                return


# ====================================================================================================
# rag
# Embeddings and retrieval: embed text chunks locally, search them by meaning plus a keyword bonus.
# ====================================================================================================

# ---------------------------------------------------------------- vector store (LanceDB)
# Documents and their text chunks live in SQLite (research.db); each chunk's embedding lives in LanceDB (data/vectors), an embedded,
# file-based vector database: free, no server. One table, "chunks": id, vector, and the chunk's text and metadata for filtering.

VECTOR_TABLE = "chunks"


def _vector_db():
    import lancedb
    config.VECTOR_DIR.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(str(config.VECTOR_DIR))


def _vector_table(db=None):
    db = db or _vector_db()
    return db.open_table(VECTOR_TABLE) if db.table_exists([VECTOR_TABLE]) else None


def _indexed_ids(table) -> set[str]:
    return set(table.to_arrow().column("id").to_pylist()) if table is not None else set()


def _sql_quote(v: str) -> str:
    return "'" + str(v).replace("'", "''") + "'"


def embed_pending(batch: int = 32, embed=None) -> int:
    """Embed every chunk not yet in the vector store, with the local embedding model. Returns how many were added."""
    embed_fn = embed or globals()["embed"]
    db = _vector_db()
    table = _vector_table(db)
    done = _indexed_ids(table)
    with closing(storage.connect()) as conn:
        rows = conn.execute("SELECT c.chunk_id, c.text, d.doc_id, d.symbol, d.doc_type, d.title, d.source, d.published, d.url "
                            "FROM chunks c JOIN documents d ON d.doc_id = c.doc_id").fetchall()
    todo = [r for r in rows if r[0] not in done]
    data = []
    for i in range(0, len(todo), batch):                  # embed in batches, but save once: each save is a new file on disk
        part = todo[i:i + batch]
        vecs = embed_fn(config.EMBED_MODEL, [config.EMBED_DOC_PREFIX + r[1] for r in part])
        data += [{"id": r[0], "vector": [float(x) for x in v], "text": r[1], "doc_id": r[2], "symbol": r[3] or "", "doc_type": r[4] or "",
                  "title": r[5] or "", "source": r[6] or "", "published": r[7] or "", "url": r[8] or ""} for r, v in zip(part, vecs)]
    if data:
        if table is None:
            table = db.create_table(VECTOR_TABLE, data=data)
        else:
            table.add(data)
            _compact(table)
    return len(todo)


MAX_FRAGMENTS = 20         # beyond this many small files LanceDB searches slow down (and it prints a warning): merge them


def _compact(table) -> None:
    """Merge the store's small files into a few large ones. Old versions over 7 days are cleaned up (LanceDB's default)."""
    try:
        if table.stats()["fragment_stats"]["num_fragments"] > MAX_FRAGMENTS:
            table.optimize()
    except Exception:
        pass                                               # compaction is housekeeping: never let it break a lookup


# ---------------------------------------------------------------- retrieval

STOP = {"the", "a", "an", "of", "is", "are", "what", "which", "who", "how", "for", "and", "or", "to", "in", "on",
        "per", "does", "did", "was", "were", "with", "its", "their", "this", "that", "year"}
KEYWORD_WEIGHT = 0.25      # hybrid search: embeddings catch meaning, keywords catch exact terms and numbers
CANDIDATES = 8             # nearest neighbours fetched per result wanted, then re-ranked with the keyword bonus


def _terms(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 1}


def search(query: str, symbol: str | None = None, k: int = 5, doc_types: tuple[str, ...] | None = None,
           embed=None) -> list[dict]:
    """The chunks closest in meaning to the query (vector search in LanceDB, filtered by share and document type), re-ranked with a
    bonus for shared keywords. Each result: score, text, title, source, published, age_days, url, doc_type, symbol."""
    embed_fn = embed or globals()["embed"]
    table = _vector_table()
    if table is None:
        return []
    q = [float(x) for x in embed_fn(config.EMBED_MODEL, [config.EMBED_QUERY_PREFIX + query])[0]]
    where = []
    if symbol:
        where.append(f"symbol = {_sql_quote(symbol)}")
    if doc_types:
        where.append(f"doc_type IN ({', '.join(_sql_quote(t) for t in doc_types)})")
    hits = table.search(q).metric("cosine").limit(k * CANDIDATES)
    if where:
        hits = hits.where(" AND ".join(where), prefilter=True)
    rows = hits.to_list()
    qt = _terms(query)
    for r in rows:
        r["score"] = (1 - float(r.get("_distance", 1))) + (KEYWORD_WEIGHT * len(qt & _terms(r["text"])) / len(qt) if qt else 0)
    out = []
    for r in sorted(rows, key=lambda r: -r["score"])[:k]:
        age = (date.today() - date.fromisoformat(r["published"])).days if len(r["published"]) == 10 else None
        out.append({"score": round(r["score"], 3), "text": r["text"], "title": r["title"], "source": r["source"], "published": r["published"],
                    "age_days": age, "url": r["url"], "doc_type": r["doc_type"], "symbol": r["symbol"]})
    return out
