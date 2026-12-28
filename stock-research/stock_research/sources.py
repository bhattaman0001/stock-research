"""The outside data sources, in one place, and how each one's last fetch went this session.

Each fetcher is tagged with @track("<source>"): a fetch that works marks the source as working; one that fails marks it failed with
the error, and the error still goes to the caller as before. The Settings panel shows the list, so a failing source shows up on
screen instead of quietly turning into "Not enough data".
"""

import functools
from datetime import datetime

SOURCES = {
    "nse": "NSE: ETF values, bank results, IPOs, index members, filings",
    "yahoo": "Yahoo Finance: share prices and company statements",
    "amfi": "AMFI and mfapi: mutual fund NAVs",
    "agencies": "Rating agencies (CARE, ICRA, CRISIL, India Ratings): bond ratings",
    "news": "Google News and company documents",
    "web": "Web search (DuckDuckGo): bond research",
}
_last: dict = {}
_route: dict = {}          # name -> (route, at): which way the last good answer came ("own", "library", "saved")


def record(name: str, route: str, at: str = "") -> None:
    """Note which route gave the last good answer for a source (the NSE gateway calls this)."""
    _route[name] = (route, at)
    if route in ("own", "library"):
        _last[name] = (True, datetime.now(), "")


def track(name: str):
    if name not in SOURCES:
        raise ValueError(f"Unknown source {name!r}")

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*a, **kw):
            try:
                out = fn(*a, **kw)
            except Exception as e:
                _last[name] = (False, datetime.now(), f"{type(e).__name__}: {e}"[:200])
                raise
            _last[name] = (True, datetime.now(), "")
            return out
        inner.source = name
        return inner
    return wrap


def status() -> list[dict]:
    """[{'name', 'what', 'ok' (True/False, None if not tried), 'when', 'error'}] for every source."""
    out = []
    for name, what in SOURCES.items():
        ok, when, err = _last.get(name, (None, None, ""))
        out.append({"name": name, "what": what, "ok": ok, "when": when, "error": err, "route": _route.get(name, ("", ""))[0]})
    return out


def _route_note(name: str) -> str:
    route, at = _route.get(name, ("", ""))
    if route == "library":
        from stock_research import config
        return f" (backup: {config.NSE_LIBRARY})"
    if route == "saved" and at:
        return f" (saved copy from {datetime.fromisoformat(at):%-d %b})"
    return ""


def lines() -> list[str]:
    """One markdown line per source for the Settings panel: worked / failed (why) / not used yet this session."""
    out = []
    for r in status():
        label = r["what"].split(":")[0].split(" (")[0]
        if r["ok"] is None:
            out.append(f":gray[●] **{label}**: not used yet")
        elif r["ok"]:
            out.append(f":green[●] **{label}**: worked at {r['when']:%H:%M}{_route_note(r['name'])}")
        else:
            out.append(f":red[●] **{label}**: failed at {r['when']:%H:%M} ({r['error']})")
    return out
