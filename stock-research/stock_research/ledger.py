"""Ledger: every decision the app makes is written down with its price and date, checked when it falls due, and the same rules are
replayed on past prices. This is how much to trust a decision, as numbers instead of a feeling.

Parts (each section below keeps its own notes):
  record: one row per share decision (per time frame) and per plan, in research.db (table decisions).
  check: when a decision's time is up, what really happened: the price then, the return, and whether the call was right.
  backtest: the decision panel's rules run on every 5th trading day of a share's past, and what followed each kind of call.
  scorecard: all checked decisions summed up: how often each kind of call was right.
"""

import json
from contextlib import closing
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from stock_research import market_data, portfolio, storage, technicals

_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY, ts TEXT, kind TEXT, subject TEXT, horizon TEXT, made_on TEXT, due TEXT, price REAL, decision TEXT,
    level INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS outcomes (
    id TEXT PRIMARY KEY, checked_at TEXT, price REAL, ret REAL, verdict TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS backtests (symbol TEXT, as_of TEXT, result TEXT, PRIMARY KEY (symbol, as_of));
"""


def _connect():
    conn = storage.connect()
    conn.executescript(_SCHEMA)
    return conn


# ====================================================================================================
# record
# One row per share decision per time frame, and one per plan style. The same share on the same day is written once, so looking it
# up again (or pressing Analyse with other money) does not count the same call twice.
# ====================================================================================================

HORIZON_DAYS = {"short": 30, "medium": 91, "long": 365}           # calendar days until a share decision is checked
TRADING_DAYS = {"short": 21, "medium": 63, "long": 252}           # the same, in trading days, for the backtest


def record_share(setup: dict) -> int:
    """Write the decision panel's call for each time frame. Returns how many new rows were written."""
    if not setup or not setup.get("horizons"):
        return 0
    made = str(setup["as_of"])[:10]
    n = 0
    with closing(_connect()) as conn, conn:
        for h, d in setup["horizons"].items():
            row_id = storage.make_id("share", setup["symbol"], h, made)
            due = (date.fromisoformat(made) + timedelta(days=HORIZON_DAYS[h])).isoformat()
            n += conn.execute("INSERT OR IGNORE INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                              (row_id, datetime.now().isoformat(timespec="seconds"), "share", setup["symbol"], h, made, due,
                               float(setup["price"]), d["decision"], int(d["level"]),
                               json.dumps({"stop": d.get("stop"), "target": d.get("target")}))).rowcount
    return n


def record_plan(amount: float, years: float, plans: list[dict], made: date | None = None) -> int:
    """Write each of the three plans with its predicted range, to be checked when its years are up."""
    made = made or date.today()
    due = (made + timedelta(days=round(years * 365.25))).isoformat()
    n = 0
    with closing(_connect()) as conn, conn:
        for pl in plans:
            f = pl["sim"]["final"]
            detail = {"amount": amount, "years": years, "p10": f["p10"], "p50": f["p50"], "p90": f["p90"], "equity": pl["equity"],
                      "fixed": [{"amount": x["amount"], "rate": x["rate"], "years": x["years"], "after_tax_interest": x["after_tax_interest"]}
                                for x in pl["parts"]],
                      "funds": [{"code": x["code"], "name": x["name"], "amount": x["amount"]} for x in pl["funds"]]}
            row_id = storage.make_id("plan", f"{amount:.0f}", f"{years:g}", pl["style"], made.isoformat())
            n += conn.execute("INSERT OR IGNORE INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                              (row_id, datetime.now().isoformat(timespec="seconds"), "plan", f"₹{amount:,.0f} for {years:g} years",
                               pl["style"], made.isoformat(), due, amount, pl["label"], None, json.dumps(detail))).rowcount
    return n


# ====================================================================================================
# check
# A buy call is right if the price was higher when it fell due; an avoid call is right if it was not. A wait call is not scored
# (it says neither). A plan is checked against its own range: below the bad case, inside the range, or above the good case.
# ====================================================================================================

def verdict(level: int, ret: float) -> str:
    if level >= 1:
        return "right" if ret > 0 else "wrong"
    if level <= -1:
        return "right" if ret <= 0 else "wrong"
    return "not scored"


def _price_on(symbol: str, day: str, prices_fn=None) -> float | None:
    """The close on `day`, or the first trading day after it. Downloads newer prices when the stored ones stop short."""
    df = (prices_fn or market_data.load_prices)(symbol)
    if (df.empty or df.index[-1] < pd.Timestamp(day)) and prices_fn is None:
        try:
            market_data.update_prices(symbol)
            df = market_data.load_prices(symbol)
        except Exception:
            pass
    after = df[df.index >= pd.Timestamp(day)]
    return float(after["close"].iloc[0]) if len(after) else None


def _plan_value(detail: dict, made: str, due: str, nav_fn=None) -> float | None:
    from stock_research import fund_rank, simulate
    nav_fn = nav_fn or fund_rank.history
    value = sum(x["amount"] * (1 + simulate.fixed_rate(x)) ** detail["years"] for x in detail["fixed"])     # fixed parts: their known rate
    for f in detail["funds"]:
        nav = nav_fn(f["code"])
        start, end = nav[nav.index >= pd.Timestamp(made)], nav[nav.index >= pd.Timestamp(due)]
        if start.empty or end.empty:
            return None
        value += f["amount"] * end.iloc[0] / start.iloc[0]
    return value


def check_due(today: date | None = None, prices_fn=None, nav_fn=None) -> int:
    """Check every decision whose time is up and has no outcome yet. Returns how many were checked."""
    today = (today or date.today()).isoformat()
    with closing(_connect()) as conn:
        due = conn.execute("SELECT d.id, d.kind, d.subject, d.made_on, d.due, d.price, d.level, d.detail FROM decisions d "
                           "LEFT JOIN outcomes o ON o.id = d.id WHERE o.id IS NULL AND d.due <= ?", (today,)).fetchall()
    done = 0
    for row_id, kind, subject, made, due_day, price, level, detail in due:
        if kind == "share":
            now = _price_on(subject, due_day, prices_fn)
            if now is None:
                continue
            ret = now / price - 1
            out = (now, ret, verdict(level, ret), "")
        else:
            d = json.loads(detail)
            value = _plan_value(d, made, due_day, nav_fn)
            if value is None:
                continue
            where = "below the bad case" if value < d["p10"] else "above the good case" if value > d["p90"] else "inside the range"
            out = (value, value / d["amount"] - 1, where, f"range ₹{d['p10']:,.0f} to ₹{d['p90']:,.0f}")
        with closing(_connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO outcomes VALUES (?,?,?,?,?,?)", (row_id, datetime.now().isoformat(timespec="seconds"), *out))
        done += 1
    return done


# ====================================================================================================
# backtest
# The rules are replayed as if the app had run on every 5th trading day of the last few years, each time seeing only the prices up
# to that day. The business-health score cannot be replayed (the app only knows today's figures), so this tests the price rules.
# ====================================================================================================

STEP = 5
WARMUP = 220              # trading days of history the snapshot needs (200-day average + a little)
LOOKBACK_DAYS = 400       # rows given to the snapshot each step


def backtest_share(symbol: str, df: pd.DataFrame | None = None, step: int = STEP, years: float = 5) -> dict | None:
    """{'horizons': {h: {'calls': {'buy'|'wait'|'avoid': {n, up_share, avg_ret}}, 'all': {...}, 'edge'}}, 'days', 'from', 'to'}.
    None with too little history. 'edge' is how much more often a buy call was followed by a rise than any day picked at random."""
    df = df if df is not None else market_data.load_prices(symbol)
    df = df[df.index >= df.index[-1] - pd.Timedelta(days=round((years + 1.2) * 365.25))] if len(df) else df   # + warm-up
    if len(df) < WARMUP + TRADING_DAYS["short"] + 20:
        return None
    close = df["close"].to_numpy()
    calls = {h: [] for h in TRADING_DAYS}
    for t in range(WARMUP, len(df) - TRADING_DAYS["short"], step):
        past = df.iloc[: t + 1]
        try:
            snap = technicals.snapshot(past.tail(LOOKBACK_DAYS))
            setup = portfolio.share_setup({"symbol": symbol, "snap": snap, "facts": {}, "quality": None, "flags": []}, df=past)
        except Exception:
            continue
        if not setup or not setup.get("horizons"):
            continue
        for h, days in TRADING_DAYS.items():
            if t + days < len(df):
                calls[h].append((setup["horizons"][h]["level"], close[t + days] / close[t] - 1))
    out = {}
    for h, rows in calls.items():
        if not rows:
            continue
        lv, ret = np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
        def stats(mask):
            return {"n": int(mask.sum()), "up_share": float((ret[mask] > 0).mean()) if mask.any() else None,
                    "avg_ret": float(ret[mask].mean()) if mask.any() else None}
        buckets = {"buy": stats(lv >= 1), "wait": stats(lv == 0), "avoid": stats(lv <= -1)}
        base = stats(np.ones_like(lv, dtype=bool))
        edge = (buckets["buy"]["up_share"] - base["up_share"]) if buckets["buy"]["up_share"] is not None else None
        out[h] = {"calls": buckets, "all": base, "edge": edge}
    return {"symbol": symbol, "horizons": out, "days": len(calls["short"]), "from": str(df.index[WARMUP].date()), "to": str(df.index[-1].date())}


def backtest_cached(symbol: str, df: pd.DataFrame | None = None) -> dict | None:
    """The backtest for this share, worked out at most once per day of prices."""
    df = df if df is not None else market_data.load_prices(symbol)
    if df.empty:
        return None
    as_of = str(df.index[-1].date())
    with closing(_connect()) as conn:
        row = conn.execute("SELECT result FROM backtests WHERE symbol=? AND as_of=?", (symbol, as_of)).fetchone()
    if row:
        return json.loads(row[0])
    res = backtest_share(symbol, df)
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO backtests VALUES (?,?,?)", (symbol, as_of, json.dumps(res)))
    return res


def backtest_lines(bt: dict | None) -> list[str]:
    """The backtest as fact lines for the chat model."""
    if not bt:
        return []
    out = [f"Track record of these price rules on {bt['symbol']} (replayed on every {STEP}th trading day, {bt['from']} to {bt['to']}; "
           "the business-health part cannot be replayed):"]
    for h, r in bt["horizons"].items():
        b, a, av = r["calls"]["buy"], r["all"], r["calls"]["avoid"]
        if b["n"]:
            out.append(f"Track record, {portfolio.HORIZONS[h].lower()}: after a buy call the price was higher {b['up_share']:.0%} of the time ({b['n']} calls, average "
                       f"{b['avg_ret']:+.1%}); on any day {a['up_share']:.0%} (average {a['avg_ret']:+.1%})"
                       + (f"; after an avoid call {av['up_share']:.0%} ({av['n']} calls)." if av["n"] else "."))
    return out


# ====================================================================================================
# scorecard
# ====================================================================================================

def scorecard() -> dict:
    """{'open': n not yet due, 'shares': {horizon: {calls, right, wrong, right_share, avg_ret}}, 'plans': {where: n}, 'recent': [...]}."""
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT d.kind, d.subject, d.horizon, d.made_on, d.due, d.price, d.decision, d.level, o.price, o.ret, o.verdict "
                            "FROM decisions d LEFT JOIN outcomes o ON o.id = d.id ORDER BY d.made_on DESC").fetchall()
    shares, plans, recent, open_ = {}, {}, [], 0
    for kind, subject, h, made, due, price, decision, level, now, ret, verdict_ in rows:
        if verdict_ is None:
            open_ += 1
            continue
        recent.append({"kind": kind, "subject": subject, "horizon": h, "made": made, "due": due, "decision": decision, "ret": ret, "verdict": verdict_})
        if kind == "share":
            s = shares.setdefault(h, {"calls": 0, "right": 0, "wrong": 0, "rets": []})
            if verdict_ in ("right", "wrong"):
                s["calls"] += 1
                s[verdict_] += 1
                s["rets"].append(ret)
        else:
            plans[verdict_] = plans.get(verdict_, 0) + 1
    for s in shares.values():
        rets = s.pop("rets")
        s["right_share"] = s["right"] / s["calls"] if s["calls"] else None
        s["avg_ret"] = float(np.mean(rets)) if rets else None
    shares = {h: s for h, s in shares.items() if s["calls"]}          # a time frame with only 'wait' calls has nothing to score
    return {"open": open_, "total": len(rows), "shares": shares, "plans": plans, "recent": recent[:20]}
