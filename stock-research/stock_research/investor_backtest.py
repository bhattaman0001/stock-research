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
MIN_GROUP = 5               # a start year is judged only with at least 5 passes and 5 others: one share cannot decide a year
FRESH_DAYS = 10             # a start price older than this (suspended, delisted, missing data) leaves the share out
MIN_PRICED = 0.5            # a start year is judged only when at least half its members have prices (else survivorship decides it)
_SCHEMA = "CREATE TABLE IF NOT EXISTS investor_backtest (id INTEGER PRIMARY KEY CHECK (id = 1), at TEXT, result TEXT)"


def _price_on(series: pd.Series, day: pd.Timestamp, fresh_days: int | None = None) -> float | None:
    """The last price on or before the day; None when there is none, or it is older than fresh_days."""
    s = series.loc[:day].dropna()
    if not len(s) or (fresh_days is not None and (day - s.index[-1]).days > fresh_days):
        return None
    return float(s.iloc[-1])


def run(start_years, universe_fn, history_fn, prices: pd.DataFrame, nifty: pd.Series, min_group: int = MIN_GROUP,
        lender_fn=None) -> dict:
    """{'years': [{year, members, unpriced, passes, rest, unknown, passes_median, rest_median, nifty, judged}], 'wins',
    'judged', 'kept': bool, or None when no year could be judged}."""
    out = []
    for year in start_years:
        start = pd.Timestamp(f"{year}-09-01")
        end = start + pd.DateOffset(years=HOLD_YEARS)
        if prices.index.max() < end:
            continue
        groups, unpriced = {"pass": [], "fail": [], "unknown": []}, 0
        members = universe_fn(start)
        for symbol in members:
            p0 = _price_on(prices[symbol], start, FRESH_DAYS) if symbol in prices else None
            p1 = _price_on(prices[symbol], end) if symbol in prices else None
            if not p0 or p1 is None:
                unpriced += 1
                continue
            hist = history_fn(symbol, start.date().isoformat())
            no_sales = hist is not None and len(hist) > 0 and hist["sales"].isna().all()     # banks file no sales figure
            lender = bool(lender_fn and lender_fn(symbol)) or no_sales
            c = checklists.coffee_can(hist, lender)
            key = "unknown" if c["pass"] is None else "pass" if c["pass"] else "fail"
            groups[key].append(p1 / p0 - 1 - COST)
        n0, n1 = _price_on(nifty, start), _price_on(nifty, end)
        med = lambda xs: float(pd.Series(xs).median()) if xs else None
        row = {"year": year, "members": len(members), "unpriced": unpriced, "passes": len(groups["pass"]), "rest": len(groups["fail"]),
               "unknown": len(groups["unknown"]), "passes_median": med(groups["pass"]), "rest_median": med(groups["fail"]),
               "nifty": n1 / n0 - 1 if n0 and n1 else None}
        row["judged"] = (bool(members) and unpriced <= len(members) * (1 - MIN_PRICED)
                         and row["passes"] >= max(min_group, 1) and row["rest"] >= max(min_group, 1))
        out.append(row)
    judged = [y for y in out if y["judged"]]
    wins = sum(y["passes_median"] > y["rest_median"] for y in judged)
    return {"years": out, "wins": wins, "judged": len(judged), "kept": (wins > len(judged) / 2) if judged else None}


def universe_from(pit_dir) -> callable:
    """Members of Nifty 100 + Midcap 150 on a day, from the point-in-time interval files (marketcalls/india-index-pit-universe,
    MIT): broad/intervals/<INDEX>.csv with current_symbol, start, end."""
    from pathlib import Path
    iv = pd.concat([pd.read_csv(Path(pit_dir) / "broad" / "intervals" / f"{i}.csv") for i in ("NIFTY100", "NIFTYMIDCAP150")])
    iv["end"] = iv["end"].fillna("2099-01-01")
    def members(day) -> list[str]:
        d = str(pd.Timestamp(day).date())
        return sorted(set(iv.loc[(iv["start"] <= d) & (iv["end"] > d), "current_symbol"]))
    return members


def main(pit_dir, prices_file, fetch: bool = False) -> dict:
    """The live run: optionally fetch every member's full yearly results, run 2015-2023, save, and return the result.
    prices_file: a parquet of daily closes, one column per NSE symbol (index members of the day, delisted ones included)."""
    from stock_research import annual_results, market_data
    members = universe_from(pit_dir)
    if fetch:
        for s in sorted({m for y in range(2015, 2024) for m in members(pd.Timestamp(f"{y}-09-01"))}):
            annual_results.fetch(s)
    prices = pd.read_parquet(prices_file).sort_index()
    n = market_data.load_prices("^NSEI")
    nifty = n["close"]
    nifty.index = pd.to_datetime(nifty.index)
    result = run(range(2015, 2024), members, lambda s, before: annual_results.history(s, before=before), prices, nifty,
                 lender_fn=lambda s: checklists.is_lender(s))
    save(result)
    return result


def save(result: dict) -> None:
    with closing(sqlite3.connect(config.RESEARCH_DB)) as conn, conn:
        conn.execute(_SCHEMA)
        conn.execute("INSERT OR REPLACE INTO investor_backtest VALUES (1, ?, ?)",
                     (datetime.now().isoformat(timespec="seconds"), json.dumps(result)))


def _read() -> dict | None:
    with closing(sqlite3.connect(config.RESEARCH_DB)) as conn:
        conn.execute(_SCHEMA)
        row = conn.execute("SELECT at, result FROM investor_backtest WHERE id = 1").fetchone()
    return None if not row else json.loads(row[1]) | {"at": row[0]}


_cache: dict = {}


def load() -> dict | None:
    """The saved result, read again only when the database file changes (a save here or by the runner in another process),
    so the verdict does not open the database on every call."""
    import os
    try:
        key = (str(config.RESEARCH_DB), os.stat(config.RESEARCH_DB).st_mtime_ns)
    except OSError:
        key = (str(config.RESEARCH_DB), None)
    if _cache.get("key") != key:
        _cache.update(key=key, value=_read())
    return _cache["value"]


def summary(r: dict | None, short: bool = False) -> str:
    """One line for the card: the past test's result, or that it has not been run. short: a few words, for the report."""
    if short:
        from stock_research import verdict
        if not r:
            return "Not yet tested on past data."
        if r.get("kept") is None:
            return "Past test undecided: adjustment on."
        on = "on" if r.get("kept") else "on by your choice" if verdict.OWNER_KEEPS_ON else "off"
        return f"Past test {r.get('wins', 0)} of {r.get('judged', 0)} years: adjustment {on}."
    if not r:
        return "Not tested on past data yet."
    if r.get("kept") is None:
        return (f"Past test ({r['at'][:10]}): no start year could be judged (under 5 passes or under 5 others, or too few members "
                "with prices), so it decided nothing and the adjustment stays on.")
    from stock_research import verdict
    state = ("on" if r["kept"] else "on by your choice (the test alone would turn it off)" if verdict.OWNER_KEEPS_ON
             else "off")
    return (f"Past test ({r['at'][:10]}): Coffee Can passes beat the rest in {r['wins']} of {r['judged']} judged start years "
            f"(2015 onward, next 3 years, after costs), so the adjustment is {state}.")


if __name__ == "__main__":
    import argparse
    a = argparse.ArgumentParser(description="Past test of Coffee Can (saves the result that turns the verdict adjustment on or off)")
    a.add_argument("pit_dir"); a.add_argument("prices_file"); a.add_argument("--fetch", action="store_true")
    x = a.parse_args()
    print(json.dumps(main(x.pit_dir, x.prices_file, x.fetch), indent=1))
