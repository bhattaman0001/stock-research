"""Paper trading: the swing picks saved as paper trades the evening they appear, and settled with real daily prices after each
close. Never mixed with your real holdings (its own tables), never places an order, and a saved trade is never edited or deleted:
only settlement fills and closes it. Settling again gives the same result.

Rules (the same ones the strategy records use; ideas from vectorbt, backtrader, StoxSim and freqtrade, no code copied):
  fill  : the next trading day's open, 0.05% worse; an open already at or past the stop or the target is GAP_SKIP (no trade)
  exits : low at or below the stop -> STOP at the stop (or the open, if it opened below it), 0.05% worse; high at or above the
          target -> TARGET at the target; both on one day -> STOP; the close of the last day of the time limit -> TIME
  costs : the app's delivery charges (technicals.charges_rupees: STT, stamp duty, exchange, SEBI, GST, brokerage, DP charge)
  splits: if the signal day's close in today's (adjusted) prices differs from the saved one by over 2%, the trade's levels and
          quantity are scaled by that ratio, so a split or bonus is not read as a stop-out
"""

from contextlib import closing
from datetime import datetime, time

import pandas as pd

from stock_research import storage, technicals

SLIPPAGE = 0.0005
CLOSE = time(15, 30)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_account (id INTEGER PRIMARY KEY CHECK (id = 1), start_cash REAL, started TEXT);
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, symbol TEXT, strategy TEXT, entry_ref REAL, stop REAL, target REAL, qty INTEGER,
    hold INTEGER, source TEXT, status TEXT, fill_day TEXT, fill_price REAL, exit_day TEXT, exit_price REAL, reason TEXT,
    costs REAL, pnl REAL, last_close REAL, UNIQUE (day, symbol, strategy));
"""
COLS = ("id", "day", "symbol", "strategy", "entry_ref", "stop", "target", "qty", "hold", "source", "status", "fill_day", "fill_price",
        "exit_day", "exit_price", "reason", "costs", "pnl", "last_close")


def _connect():
    return storage.connect(_SCHEMA)


def start(cash: float) -> None:
    """Set the paper account's starting money (₹1 lakh unless you change it); trades already saved stay."""
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO paper_account VALUES (1, ?, COALESCE((SELECT started FROM paper_account WHERE id = 1), ?))",
                     (cash, datetime.now().isoformat(timespec="seconds")))


def trades() -> list[dict]:
    with closing(_connect()) as conn:
        return [dict(zip(COLS, r)) for r in conn.execute(f"SELECT {', '.join(COLS)} FROM paper_trades ORDER BY id")]


def record(picks: list[dict], source: str = "auto") -> int:
    """Save picks as paper trades. One per share, strategy and day; none while the same share is still waiting or open in that
    strategy. Returns how many were added."""
    added = 0
    with closing(_connect()) as conn, conn:
        for p in picks:
            busy = conn.execute("SELECT 1 FROM paper_trades WHERE symbol = ? AND strategy = ? AND status IN ('pending', 'open')",
                                (p["symbol"], p["strategy"])).fetchone()
            if busy or not p.get("quantity"):
                continue
            cur = conn.execute("INSERT OR IGNORE INTO paper_trades (day, symbol, strategy, entry_ref, stop, target, qty, hold, source, status)"
                               " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
                               (p["day"], p["symbol"], p["strategy"], p["entry_ref"], p["stop"], p["target"], p["quantity"], p["hold"], source))
            added += cur.rowcount
    return added


def _cash(conn) -> float:
    start_cash = (conn.execute("SELECT start_cash FROM paper_account WHERE id = 1").fetchone() or (100_000.0,))[0]
    realised = conn.execute("SELECT COALESCE(SUM(pnl), 0) FROM paper_trades WHERE status = 'closed'").fetchone()[0]
    tied = conn.execute("SELECT COALESCE(SUM(qty * fill_price), 0) FROM paper_trades WHERE status = 'open'").fetchone()[0]
    return start_cash + realised - tied


def _walk(t: dict, days: pd.DataFrame) -> dict:
    """From the fill day on: the first stop, target or time exit, or still open."""
    for n, (day, r) in enumerate(days.iterrows(), 1):
        if r["low"] <= t["stop"]:
            return {"exit_day": day.date().isoformat(), "exit_price": min(t["stop"], r["open"]) * (1 - SLIPPAGE), "reason": "STOP"}
        if r["high"] >= t["target"]:
            return {"exit_day": day.date().isoformat(), "exit_price": t["target"], "reason": "TARGET"}
        if n >= t["hold"]:
            return {"exit_day": day.date().isoformat(), "exit_price": r["close"] * (1 - SLIPPAGE), "reason": "TIME"}
    return {}


def settle(prices_fn=None, now: datetime | None = None) -> dict:
    """Fill waiting trades and close open ones with the daily prices known now (today's bar only after 3:30 pm). Safe to run
    again: closed and skipped trades are never touched, and open ones are re-read from their fill day. {'filled', 'closed', 'skipped'}."""
    if prices_fn is None:
        from stock_research import market_data
        prices_fn = market_data.load_prices
    now = now or datetime.now()
    done = {"filled": 0, "closed": 0, "skipped": 0}
    with closing(_connect()) as conn, conn:
        rows = [dict(zip(COLS, r)) for r in conn.execute(f"SELECT {', '.join(COLS)} FROM paper_trades WHERE status IN ('pending', 'open') ORDER BY id")]
        for t in rows:
            px = prices_fn(t["symbol"])
            if px is None or px.empty:
                continue
            px = px[(px.index.date < now.date()) | ((px.index.date == now.date()) & (now.time() >= CLOSE))]
            signal = pd.Timestamp(t["day"])
            if signal in px.index and t["entry_ref"]:
                k = float(px.loc[signal, "close"]) / t["entry_ref"]
                if abs(k - 1) > 0.02:                   # a split or bonus since the signal: scale the plan with the prices
                    t.update(entry_ref=t["entry_ref"] * k, stop=t["stop"] * k, target=t["target"] * k, qty=round(t["qty"] / k))
            after = px[px.index > signal]
            change = {"entry_ref": t["entry_ref"], "stop": t["stop"], "target": t["target"], "qty": t["qty"],
                      "last_close": float(px["close"].iloc[-1]) if len(px) else t["last_close"]}
            if t["status"] == "pending":
                if after.empty:
                    _update(conn, t["id"], change)
                    continue
                first = after.iloc[0]
                if first["open"] <= t["stop"] or first["open"] >= t["target"]:
                    _update(conn, t["id"], change | {"status": "skipped", "reason": "GAP_SKIP", "costs": 0.0, "pnl": 0.0})
                    done["skipped"] += 1
                    continue
                fill = float(first["open"]) * (1 + SLIPPAGE)
                if t["qty"] * fill > _cash(conn):
                    _update(conn, t["id"], change | {"status": "skipped", "reason": "NO_CASH", "costs": 0.0, "pnl": 0.0})
                    done["skipped"] += 1
                    continue
                change |= {"status": "open", "fill_day": after.index[0].date().isoformat(), "fill_price": fill}
                t |= change
                done["filled"] += 1
            exit_ = _walk(t, after[after.index >= pd.Timestamp(t["fill_day"])])
            if exit_:
                costs = technicals.charges_rupees(t["qty"] * t["fill_price"], t["qty"] * exit_["exit_price"])
                change |= exit_ | {"status": "closed", "costs": costs,
                                   "pnl": t["qty"] * (exit_["exit_price"] - t["fill_price"]) - costs}
                done["closed"] += 1
            _update(conn, t["id"], change)
    return done


def _update(conn, trade_id: int, change: dict) -> None:
    conn.execute(f"UPDATE paper_trades SET {', '.join(f'{k} = ?' for k in change)} WHERE id = ?", (*change.values(), trade_id))


def account() -> dict:
    """{'start', 'cash', 'open_value', 'total', 'realised', 'costs', 'closed', 'open'}: money in the paper account now."""
    with closing(_connect()) as conn:
        start_cash = (conn.execute("SELECT start_cash FROM paper_account WHERE id = 1").fetchone() or (100_000.0,))[0]
        cash = _cash(conn)
        open_value = conn.execute("SELECT COALESCE(SUM(qty * COALESCE(last_close, fill_price)), 0) FROM paper_trades WHERE status = 'open'").fetchone()[0]
        realised, costs, closed = conn.execute("SELECT COALESCE(SUM(pnl), 0), COALESCE(SUM(costs), 0), COUNT(*) FROM paper_trades "
                                               "WHERE status = 'closed'").fetchone()
        n_open = conn.execute("SELECT COUNT(*) FROM paper_trades WHERE status = 'open'").fetchone()[0]
    return {"start": start_cash, "cash": cash, "open_value": open_value, "total": cash + open_value, "realised": realised, "costs": costs,
            "closed": closed, "open": n_open}
