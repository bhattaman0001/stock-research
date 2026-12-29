"""The past test of Coffee Can: on 1 September of each start year, which index members passed it, using only the yearly results
NSE had broadcast by then, and how they did over the next 3 years against the members that failed and against Nifty, after
0.5% costs. Kept on (verdict.INVESTOR_ADJUST) only if the passes' median beat the rest's in most start years.

Buffett is not tested here: its cash, margin and debt rules cannot be rebuilt from NSE's filings before 2018 (no borrowings or
cash flows), so it rides on Coffee Can's result. A share that stopped trading is held at its last price.
"""

import json
import sqlite3
from contextlib import closing
from datetime import datetime

import pandas as pd

from stock_research import checklists, config

COST, HOLD_YEARS = 0.005, 3
_SCHEMA = "CREATE TABLE IF NOT EXISTS investor_backtest (id INTEGER PRIMARY KEY CHECK (id = 1), at TEXT, result TEXT)"


def _price_on(series: pd.Series, day: pd.Timestamp) -> float | None:
    s = series.loc[:day].dropna()
    return float(s.iloc[-1]) if len(s) else None


def run(start_years, universe_fn, history_fn, prices: pd.DataFrame, nifty: pd.Series) -> dict:
    """{'years': [{year, passes, rest, unknown, passes_median, rest_median, nifty}], 'kept': bool}."""
    out = []
    for year in start_years:
        start = pd.Timestamp(f"{year}-09-01")
        end = start + pd.DateOffset(years=HOLD_YEARS)
        if prices.index.max() < end:
            continue
        groups = {"pass": [], "fail": [], "unknown": []}
        for symbol in universe_fn(start):
            if symbol not in prices:
                continue
            p0, p1 = _price_on(prices[symbol], start), _price_on(prices[symbol], end)
            if not p0 or p1 is None:
                continue
            hist = history_fn(symbol, start.date().isoformat())
            lender = hist is not None and len(hist) > 0 and hist["sales"].isna().all()
            c = checklists.coffee_can(hist, lender)
            key = "unknown" if c["pass"] is None else "pass" if c["pass"] else "fail"
            groups[key].append(p1 / p0 - 1 - COST)
        n0, n1 = _price_on(nifty, start), _price_on(nifty, end)
        med = lambda xs: float(pd.Series(xs).median()) if xs else None
        out.append({"year": year, "passes": len(groups["pass"]), "rest": len(groups["fail"]), "unknown": len(groups["unknown"]),
                    "passes_median": med(groups["pass"]), "rest_median": med(groups["fail"]),
                    "nifty": n1 / n0 - 1 if n0 and n1 else None})
    judged = [y for y in out if y["passes_median"] is not None and y["rest_median"] is not None]
    wins = sum(y["passes_median"] > y["rest_median"] for y in judged)
    return {"years": out, "wins": wins, "judged": len(judged), "kept": bool(judged) and wins > len(judged) / 2}


def save(result: dict) -> None:
    with closing(sqlite3.connect(config.RESEARCH_DB)) as conn, conn:
        conn.execute(_SCHEMA)
        conn.execute("INSERT OR REPLACE INTO investor_backtest VALUES (1, ?, ?)",
                     (datetime.now().isoformat(timespec="seconds"), json.dumps(result)))


def load() -> dict | None:
    with closing(sqlite3.connect(config.RESEARCH_DB)) as conn:
        conn.execute(_SCHEMA)
        row = conn.execute("SELECT at, result FROM investor_backtest WHERE id = 1").fetchone()
    return None if not row else json.loads(row[1]) | {"at": row[0]}


def summary(r: dict | None) -> str:
    """One line for the card: the past test's result, or that it has not been run."""
    if not r:
        return "Not tested on past data yet."
    return (f"Past test ({r['at'][:10]}): Coffee Can passes beat the rest in {r['wins']} of {r['judged']} start years "
            f"(2015 onward, next 3 years, after costs), so the adjustment is {'on' if r['kept'] else 'off'}.")
