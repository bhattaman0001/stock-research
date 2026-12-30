"""Paper trading: the swing picks saved as paper trades the evening they appear, and settled with real daily prices after each
close. Never mixed with your real holdings (its own tables), never places an order, and a saved trade is never edited or deleted:
only settlement fills and closes it. Settling again gives the same result.

Rules (the same ones the strategy records use; ideas from vectorbt, backtrader, StoxSim and freqtrade, no code copied):
  fill  : the next trading day's open, 0.05% worse; an open already at or past the stop or the target is GAP_SKIP (no trade)
  exits : low at or below the stop -> STOP at the stop (or the open, if it opened below it), 0.05% worse; high at or above the
          target -> TARGET at the target; both on one day -> STOP; the close of the last day of the time limit -> TIME
  money : every pick is its own trade (1% risk, at most 20% of the account), with no shared cash limit, so none is skipped for
          money and the record tests every strategy, not the first few picks of the day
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
    """Set the paper account's starting money (₹1 lakh unless you change it). Fixed once trades exist: changing it would rewrite
    past results and the size of trades already saved."""
    with closing(_connect()) as conn, conn:
        if conn.execute("SELECT 1 FROM paper_trades LIMIT 1").fetchone():
            raise ValueError("The starting money is fixed once paper trades exist.")
        conn.execute("INSERT OR REPLACE INTO paper_account VALUES (1, ?, COALESCE((SELECT started FROM paper_account WHERE id = 1), ?))",
                     (cash, datetime.now().isoformat(timespec="seconds")))


def trades() -> list[dict]:
    with closing(_connect()) as conn:
        return [dict(zip(COLS, r)) for r in conn.execute(f"SELECT {', '.join(COLS)} FROM paper_trades ORDER BY id")]


def latest_session(now: datetime) -> str:
    """The last trading day whose close has passed (today after 3:30 pm on a trading day, else the one before)."""
    from datetime import timedelta
    from stock_research import market_data
    d = now.date() if now.time() >= CLOSE else now.date() - timedelta(days=1)
    while not market_data._is_trading_day(d):
        d -= timedelta(days=1)
    return d.isoformat()


def record(picks: list[dict], source: str = "auto", now: datetime | None = None) -> int:
    """Save picks as paper trades. One per share, strategy and day; none while the same share is still waiting or open in that
    strategy. With `now`, only picks from the latest finished session: a pick saved after the next session has closed could be
    settled on days already past, a trade nobody could have taken. Returns how many were added."""
    added = 0
    fresh = latest_session(now) if now else None
    with closing(_connect()) as conn, conn:
        for p in picks:
            if fresh and p["day"] < fresh:
                continue
            busy = conn.execute("SELECT 1 FROM paper_trades WHERE symbol = ? AND strategy = ? AND status IN ('pending', 'open')",
                                (p["symbol"], p["strategy"])).fetchone()
            if busy or not p.get("quantity"):
                continue
            cur = conn.execute("INSERT OR IGNORE INTO paper_trades (day, symbol, strategy, entry_ref, stop, target, qty, hold, source, status)"
                               " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
                               (p["day"], p["symbol"], p["strategy"], p["entry_ref"], p["stop"], p["target"], p["quantity"], p["hold"], source))
            added += cur.rowcount
    return added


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


def settle(prices_fn=None, now: datetime | None = None, refresh_fn=None) -> dict:
    """Fill waiting trades and close open ones with the daily prices known now (today's bar only after 3:30 pm). Safe to run
    again: closed and skipped trades are never touched, and open ones are re-read from their fill day. {'filled', 'closed', 'skipped'}."""
    from stock_research import market_data
    prices_fn = prices_fn or market_data.load_prices
    refresh_fn = refresh_fn or market_data.refresh_prices
    now = now or datetime.now()
    done = {"filled": 0, "closed": 0, "skipped": 0}
    with closing(_connect()) as conn, conn:
        rows = [dict(zip(COLS, r)) for r in conn.execute(f"SELECT {', '.join(COLS)} FROM paper_trades WHERE status IN ('pending', 'open') ORDER BY id")]
        for t in rows:
            px = prices_fn(t["symbol"])
            if px is None or px.empty:
                continue
            since = px[px.index >= pd.Timestamp(t["day"])]
            jump = (since["open"] / since["close"].shift(1)).dropna()
            if len(jump) and ((jump < 0.55) | (jump > 1.8)).any():      # a split in prices added day by day: fetch them adjusted
                refresh_fn(t["symbol"])
                px = prices_fn(t["symbol"])
            px = px[(px.index.date < now.date()) | ((px.index.date == now.date()) & (now.time() >= CLOSE))]
            signal = pd.Timestamp(t["day"])
            if signal in px.index and t["entry_ref"]:
                k = float(px.loc[signal, "close"]) / t["entry_ref"]
                if abs(k - 1) > 0.02:                   # a split or bonus since the signal: scale the plan with the prices
                    t.update(entry_ref=t["entry_ref"] * k, stop=t["stop"] * k, target=t["target"] * k, qty=round(t["qty"] / k))
                    if t["fill_price"]:
                        t["fill_price"] *= k
            after = px[px.index > signal]
            change = {"entry_ref": t["entry_ref"], "stop": t["stop"], "target": t["target"], "qty": t["qty"], "fill_price": t["fill_price"],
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
    """{'start', 'realised', 'open_gain', 'total', 'in_trades', 'costs', 'closed', 'open'}. Every pick is its own trade sized for 1%
    risk, with no shared cash limit (so none is skipped for money and every strategy is tested fairly): the account is the
    starting money plus the profit of every closed trade and the unrealised gain of the open ones."""
    with closing(_connect()) as conn:
        start_cash = (conn.execute("SELECT start_cash FROM paper_account WHERE id = 1").fetchone() or (100_000.0,))[0]
        realised, costs, closed = conn.execute("SELECT COALESCE(SUM(pnl), 0), COALESCE(SUM(costs), 0), COUNT(*) FROM paper_trades "
                                               "WHERE status = 'closed'").fetchone()
        in_trades, open_gain, n_open = conn.execute(
            "SELECT COALESCE(SUM(qty * fill_price), 0), COALESCE(SUM(qty * (COALESCE(last_close, fill_price) - fill_price)), 0), COUNT(*) "
            "FROM paper_trades WHERE status = 'open'").fetchone()
    return {"start": start_cash, "realised": realised, "open_gain": open_gain, "total": start_cash + realised + open_gain,
            "in_trades": in_trades, "costs": costs, "closed": closed, "open": n_open}
