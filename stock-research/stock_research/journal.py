"""Decision journal: your own decisions, recorded with the app's call at that moment, and scored 6 and 12 months later.

  note        : Bought / Skipped / Sold, today's price, the amount and your reason, plus the app's call and hold then
  check_due   : once 6 or 12 months have passed, the price then and the return since (shares, ETFs, REITs: daily close; funds: NAV)
  scorecard   : how often your decisions were right, against how often the app's call on the same entries was
Bonds and schemes are recorded but not scored: their return is fixed unless the borrower fails, and there is no reliable price.
"""

import sqlite3
from contextlib import closing
from datetime import date, timedelta

from stock_research import config

PRICED = ("share", "etf", "reit", "fund")
HORIZONS = {"6 months": 182, "12 months": 365}
ACTIONS = ("Bought", "Skipped", "Sold")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY AUTOINCREMENT, made TEXT, kind TEXT, ident TEXT, name TEXT, action TEXT,
    price REAL, amount REAL, reason TEXT, app_call TEXT, app_hold TEXT);
CREATE TABLE IF NOT EXISTS journal_checks (entry_id INTEGER, horizon TEXT, checked TEXT, price REAL, ret REAL, PRIMARY KEY (entry_id, horizon));
"""


def _connect():
    conn = sqlite3.connect(config.RESEARCH_DB)
    conn.executescript(_SCHEMA)
    return conn


def note(kind: str, ident: str, name: str, action: str, price: float | None, amount: float | None = None, reason: str = "",
         app_call: str = "", app_hold: str = "", made: date | None = None) -> int:
    if action not in ACTIONS:
        raise ValueError(f"Pick one of {', '.join(ACTIONS)}.")
    with closing(_connect()) as conn, conn:
        cur = conn.execute("INSERT INTO journal (made, kind, ident, name, action, price, amount, reason, app_call, app_hold) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           ((made or date.today()).isoformat(), kind, str(ident), name, action, price, amount, reason.strip(), app_call, app_hold))
        return cur.lastrowid


def entries() -> list[dict]:
    with closing(_connect()) as conn:
        cols = ["id", "made", "kind", "ident", "name", "action", "price", "amount", "reason", "app_call", "app_hold"]
        return [dict(zip(cols, r)) for r in conn.execute(f"SELECT {', '.join(cols)} FROM journal ORDER BY made DESC, id DESC")]


def right(action: str, ret: float) -> bool:
    """Was your decision right? Bought: the price rose. Sold: it fell. Skipped: it did not rise."""
    return ret > 0 if action == "Bought" else ret < 0 if action == "Sold" else ret <= 0


def app_right(call: str, ret: float) -> bool | None:
    """Was the app's call right? A buy call (Invest, Buy...): the price rose. Avoid / Don't invest: it did not. Wait: neither."""
    c = (call or "").lower()
    if c.startswith(("buy", "invest", "short-term")):
        return ret > 0
    if c.startswith(("avoid", "don't", "do not")):
        return ret <= 0
    return None


def _price_series(kind: str, ident: str):
    if kind == "fund":
        from stock_research import fund_rank
        return fund_rank.history(int(ident))
    from stock_research import market_data
    df = market_data.load_prices(ident)
    return df["close"] if len(df) else None


def check_due(today: date | None = None, price_fn=None) -> int:
    """Score every priced entry whose 6 or 12 months are up and not yet checked. Returns how many checks were written."""
    today, fn, n = today or date.today(), price_fn or _price_series, 0
    with closing(_connect()) as conn:
        done = set(conn.execute("SELECT entry_id, horizon FROM journal_checks").fetchall())
    for e in entries():
        if e["kind"] not in PRICED or not e["price"]:
            continue
        for h, days in HORIZONS.items():
            due = date.fromisoformat(e["made"]) + timedelta(days=days)
            if (e["id"], h) in done or due > today:
                continue
            try:
                series = fn(e["kind"], e["ident"])
            except Exception:
                series = None
            if series is None or not len(series):
                continue
            import pandas as pd
            after = series[series.index >= pd.Timestamp(due)]
            if after.empty:
                continue
            p = float(after.iloc[0])
            with closing(_connect()) as conn, conn:
                conn.execute("INSERT OR IGNORE INTO journal_checks VALUES (?,?,?,?,?)", (e["id"], h, today.isoformat(), p, p / e["price"] - 1))
            n += 1
    return n


def scorecard() -> dict:
    """{'you': {'right', 'of'}, 'app': {'right', 'of'}, 'unscored': n, 'waiting': n, 'recent': [...]}."""
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT j.name, j.action, j.app_call, c.horizon, c.ret FROM journal_checks c JOIN journal j ON j.id = c.entry_id "
                            "ORDER BY j.made DESC").fetchall()
    signed = lambda a, r: r if a == "Bought" else -r                # what the decision earned (or avoided): a sale or skip gains a fall
    you = {"right": sum(right(a, r) for _, a, _, _, r in rows), "of": len(rows),
           "avg": sum(signed(a, r) for _, a, _, _, r in rows) / len(rows) if rows else None}
    app_rows = [(c, r) for _, _, c, _, r in rows if app_right(c, r) is not None]
    app_scored = [app_right(c, r) for c, r in app_rows]
    is_buy = lambda c: (c or "").lower().startswith(("buy", "invest", "short-term"))
    app_avg = sum(r if is_buy(c) else -r for c, r in app_rows) / len(app_rows) if app_rows else None
    all_entries = entries()
    with closing(_connect()) as conn:
        fully = {i for (i,) in conn.execute("SELECT entry_id FROM journal_checks GROUP BY entry_id HAVING COUNT(*) = ?", (len(HORIZONS),))}
    return {"you": you, "app": {"right": sum(app_scored), "of": len(app_scored), "avg": app_avg},
            "unscored": sum(e["kind"] not in PRICED for e in all_entries),
            "waiting": sum(e["kind"] in PRICED and e["id"] not in fully for e in all_entries),
            "recent": [{"name": n, "action": a, "app_call": c, "horizon": h, "ret": r} for n, a, c, h, r in rows[:5]]}
