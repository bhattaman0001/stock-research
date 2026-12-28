"""The NSE gateway: every request to NSE goes through here.

Order for each piece of data: the app's own request first, then the pinned library (config.NSE_LIBRARY) where it covers that
data, then the last saved copy if it is young enough. A good answer is saved with the time it was fetched, so the screen can
always say where a figure came from and how old it is. Requests are spaced out (config.NSE_MIN_GAP) across every route, so a
backup does not double the load on NSE.
"""

import json
import time
from contextlib import closing
from datetime import datetime, timedelta

from stock_research import config, sources, storage

_SCHEMA = "CREATE TABLE IF NOT EXISTS nse_saved (key TEXT PRIMARY KEY, at TEXT, data TEXT);"
_sleep, _clock = time.sleep, time.monotonic
_last_call: float | None = None
last_route: str | None = None


def space() -> None:
    """Wait until config.NSE_MIN_GAP seconds have passed since the last NSE request."""
    global _last_call
    now = _clock()
    if _last_call is not None and now - _last_call < config.NSE_MIN_GAP:
        _sleep(config.NSE_MIN_GAP - (now - _last_call))
        now = _clock()
    _last_call = now


def _connect():
    conn = storage.connect()
    conn.executescript(_SCHEMA)
    return conn


def _good(data) -> bool:
    """An answer worth keeping: not None, not empty, and not an error page sent back as text."""
    if data is None or isinstance(data, (str, bytes)):
        return False
    try:
        return len(data) > 0
    except TypeError:
        return True


def saved(key: str) -> tuple[object, str] | None:
    """(data, ISO time fetched) of the last good answer for this key, or None."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT data, at FROM nse_saved WHERE key = ?", (key,)).fetchone()
    return (json.loads(row[0]), row[1]) if row else None


def _save(key: str, data, at: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO nse_saved (key, at, data) VALUES (?, ?, ?)", (key, at, json.dumps(data, default=str)))


def fetch(key: str, own=None, library=None, max_age_days: float = 7, now: datetime | None = None, valid=None) -> dict:
    """{'data', 'route': 'own' | 'library' | 'saved' | 'none', 'at'} for one piece of NSE data. `own` and `library` take no arguments.
    `valid(data)` says whether an answer has the expected shape: an error object from NSE must not replace a good saved copy."""
    global last_route
    now = now or datetime.now()
    for route, fn in (("own", own), ("library", library)):
        if fn is None:
            continue
        try:
            space()
            data = fn()
        except Exception:
            continue
        if _good(data) and (valid is None or valid(data)):
            at = now.isoformat(timespec="seconds")
            _save(key, data, at)
            last_route = route
            sources.record("nse", route)
            return {"data": data, "route": route, "at": at}
    copy = saved(key)
    if copy and now - datetime.fromisoformat(copy[1]) <= timedelta(days=max_age_days):
        last_route = "saved"
        sources.record("nse", "saved", copy[1])
        return {"data": copy[0], "route": "saved", "at": copy[1]}
    last_route = "none"
    return {"data": None, "route": "none", "at": ""}


def get_json(path: str, get=None) -> object:
    """The app's own request for an NSE API path (e.g. '/api/etf'), parsed; raises on failure as before."""
    from stock_research import news
    return json.loads((get or news._nse)(news.NSE + path))
