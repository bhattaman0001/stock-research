"""Can the intraday rules be fixed? Where today's 6 long rules lose, seven fixed changes and four new strategies, judged on days
they were never chosen on: the first half chooses, the next quarter checks, the last quarter is the final check. Everything
here was fixed before the first run (Plan 18). Research only: the app never places orders."""

import json
from contextlib import closing
from datetime import date, datetime

import numpy as np
import pandas as pd

from stock_research import history, intraday, practice, reversals

CHANGES = ("rr3", "morning", "orb30", "breakeven", "nifty_dir", "vix_skip", "best_only")
NEW = ("boll", "rsi", "candle", "pairs")
PAIRS = (("HDFCBANK", "ICICIBANK"), ("TCS", "INFY"), ("RELIANCE", "ONGC"), ("TATASTEEL", "JSWSTEEL"), ("MARUTI", "M&M"),
         ("SUNPHARMA", "CIPLA"))
MIN_TRADES, MIN_DAYS, HELP = 100, 40, 0.0
MORNING_END, ORB30 = "11:00", "09:45"
CLOSED = ("target", "stop", "time", "rule_exit")
WINDOWS = (("09:15–10:30", "09:15", "10:30"), ("10:30–13:00", "10:30", "13:00"), ("after 13:00", "13:00", "99:99"))
_SCHEMA = "CREATE TABLE IF NOT EXISTS rules_search (key TEXT PRIMARY KEY, at TEXT, stats TEXT)"
_TWEAKED = ("rr3", "morning", "orb30", "breakeven", "nifty_dir")          # replayed; vix_skip and best_only filter the base


def parts(days: list[date]) -> dict[str, list[date]]:
    """In day order: the first half chooses, the next quarter checks, the rest is the final check."""
    d, n = sorted(days), len(days)
    return {"choose": d[: n // 2], "check": d[n // 2: 3 * n // 4], "final": d[3 * n // 4:]}


def _avg(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def _in(trades, days):
    keep = set(days)
    return [t for t in trades if t["day"] in keep]


def breakdown(trades: list[dict]) -> dict:
    """Per rule: average R after and before charges, the exits, and the average R by entry window."""
    out = {}
    for rule in sorted({t["rule"] for t in trades}):
        tr = [t for t in trades if t["rule"] == rule]
        out[rule] = {"trades": len(tr), "avg_r": _avg(t["r"] for t in tr), "avg_r_gross": _avg(t["r_gross"] for t in tr),
                     "exits": {k: sum(t["status"] == k for t in tr) for k in ("target", "stop", "time")},
                     "windows": {name: _avg(t["r"] for t in tr if lo <= t["entry_time"] < hi) for name, lo, hi in WINDOWS}}
    return out


def select(versions: dict[str, list[dict]], p: dict) -> list[str]:
    """The changes whose average R on the choosing days beats today's rules there, in the fixed order. Only choosing days are
    read, so the later parts can never change the recipe."""
    base = _avg(t["r"] for t in _in(versions["base"], p["choose"]))
    out = []
    for name in CHANGES:
        a = _avg(t["r"] for t in _in(versions.get(name, []), p["choose"]))
        if a is not None and base is not None and a - base > HELP:
            out.append(name)
    return out


def _part_stats(trades, days):
    tr = _in(trades, days)
    return {"avg_r": _avg(t["r"] for t in tr), "trades": len(tr)}


def judge(trades: list[dict], p: dict, base: list[dict] | None = None) -> dict:
    """Passed: 100+ trades on the choosing days, average R above zero on both the check and the final part, and (with `base`)
    above today's rules on both."""
    st = {k: _part_stats(trades, p[k]) for k in ("choose", "check", "final")}
    n_days = sum(len(v) for v in p.values())
    if n_days < MIN_DAYS:
        return st | {"verdict": "not enough days yet"}
    ok = st["choose"]["trades"] >= MIN_TRADES
    for k in ("check", "final"):
        a = st[k]["avg_r"]
        ok = ok and a is not None and a > 0
        if base is not None:
            b = _part_stats(base, p[k])["avg_r"]
            ok = ok and (b is None or a > b)
    return st | {"verdict": "passed" if ok else "did not pass"}


def vix_quiet(vix: pd.DataFrame, day: date) -> bool:
    """True when India VIX's last close before the day is below the average of its last 20 closes."""
    prior = practice._before(vix, day)["close"].dropna()
    if len(prior) < 20:
        return False
    return float(prior.iloc[-1]) < float(prior.iloc[-20:].mean())


def _nifty_up(nifty: pd.DataFrame | None, b: pd.DataFrame) -> np.ndarray:
    """One bool per share bar: the Nifty's previous 5-minute bar closed above its open of the day. The previous bar, because a
    breakout fills inside its bar, before that bar's Nifty close is known."""
    if nifty is None or nifty.empty:
        return np.zeros(len(b), dtype=bool)
    day = b.index[0].date()
    n = nifty[nifty.index.date == day]
    if n.empty:
        return np.zeros(len(b), dtype=bool)
    above = (n["close"] > float(n["open"].iloc[0])).shift(1).reindex(b.index).ffill()
    return above.fillna(False).to_numpy(dtype=bool)


def _trade(day, rule, res):
    return {"day": day, "rule": rule, "r": float(res["r"]), "r_gross": float(res["r_gross"]), "status": res["status"],
            "entry_time": res["entry_time"]}


def _recipe_tweak(recipe, b, nifty):
    tw = {}
    if "rr3" in recipe:
        tw["rr"] = 3.0
    if "morning" in recipe:
        tw["last_entry"] = MORNING_END
    if "breakeven" in recipe:
        tw["breakeven"] = True
    if "nifty_dir" in recipe:
        tw["ok"] = _nifty_up(nifty, b)
    return tw


def _replay_days(loaded, nifty, capital, versions: dict[str, list[str]]) -> dict[str, list[dict]]:
    """Replay today's 6 long rules for each named recipe (a list of changes) on every share-day."""
    out = {name: [] for name in versions}
    for sym, bars, daily in loaded:
        for day, b in bars.groupby(bars.index.date):
            prior = practice._before(daily, day)
            if len(prior) < 20:
                continue
            for p in intraday.plans(sym, prior, capital):
                for name, recipe in versions.items():
                    q = p | {"not_before": ORB30} if "orb30" in recipe and p["kind"] in ("orb", "gap") else p
                    res = intraday.replay(q, b, q["prev_close"], tweak=_recipe_tweak(recipe, b, nifty))
                    if res["status"] in CLOSED and res.get("r") is not None:
                        out[name].append(_trade(day, p["strategy"], res))
    return out


def _new_strategies(loaded, capital) -> dict[str, list[dict]]:
    out = {k: [] for k in NEW}
    by_sym = {}
    for sym, bars, _ in loaded:
        days = {d: b for d, b in bars.groupby(bars.index.date)}
        by_sym[sym] = days
        order = sorted(days)
        for k, day in enumerate(order):
            prev = days[order[k - 1]] if k else None
            for name, fn in (("boll", reversals.boll), ("rsi", reversals.rsi), ("candle", reversals.candle)):
                for res in fn(days[day], prev, capital):
                    if res["status"] in CLOSED and res.get("r") is not None:
                        out[name].append(_trade(day, name, res))
    for a, b in PAIRS:
        if a not in by_sym or b not in by_sym:
            continue
        common = sorted(set(by_sym[a]) & set(by_sym[b]))
        for k, day in enumerate(common):
            back = common[max(0, k - reversals.PAIR_DAYS):k]
            if len(back) < reversals.PAIR_DAYS:
                continue
            res = reversals.pair(by_sym[a][day], by_sym[b][day], pd.concat([by_sym[a][d] for d in back]),
                                 pd.concat([by_sym[b][d] for d in back]), capital)
            if res and res["status"] in CLOSED and res.get("r") is not None:
                out["pairs"].append(_trade(day, f"{a}/{b}", res))
    return out


def run(symbols: list[str], bars_fn=None, daily_fn=None, capital: float | None = None) -> dict:
    from stock_research import market_data, paper, picker_test
    bars_fn, daily_fn = bars_fn or intraday.load_5m, daily_fn or market_data.load_prices
    capital = capital or paper.account()["start"]
    loaded = picker_test._load(symbols, bars_fn, daily_fn)
    nifty, vix = _safe(bars_fn, "^NSEI"), _safe(daily_fn, "^INDIAVIX")
    if vix is not None and not vix.empty:
        vix = vix.set_axis(pd.to_datetime(vix.index))
    versions = _replay_days(loaded, nifty, capital, {"base": []} | {c: [c] for c in _TWEAKED})
    base = versions["base"]
    days = sorted({d for _, bars, _ in loaded for d in set(bars.index.date)})
    p = parts(days)
    quiet = {d for d in days if vix is not None and not vix.empty and vix_quiet(vix, d)}
    versions["vix_skip"] = [t for t in base if t["day"] not in quiet]
    bd_choose = breakdown(_in(base, p["choose"]))
    good = {r for r, v in bd_choose.items() if v["avg_r_gross"] is not None and v["avg_r_gross"] > 0}
    versions["best_only"] = [t for t in base if t["rule"] in good]
    recipe = select(versions, p)
    changes = {c: _part_stats(versions[c], p["choose"]) | {"helped": c in recipe} for c in CHANGES}
    combined = None
    if recipe:
        tr = _replay_days(loaded, nifty, capital, {"combined": [c for c in recipe if c in _TWEAKED]})["combined"]
        if "vix_skip" in recipe:
            tr = [t for t in tr if t["day"] not in quiet]
        if "best_only" in recipe:
            tr = [t for t in tr if t["rule"] in good]
        combined = {"recipe": recipe} | judge(tr, p, base)
    new = {k: judge(v, p) for k, v in _new_strategies(loaded, capital).items()}
    passed = [k for k, v in new.items() if v["verdict"] == "passed"] + (["combined"] if combined and combined["verdict"] == "passed" else [])
    if len(days) < MIN_DAYS:
        verdict = "not enough days yet"
    else:
        verdict = "passed: " + ", ".join(passed) if passed else "nothing passed"
    out = {"breakdown": bd_choose, "base": {k: _part_stats(base, p[k]) for k in p}, "changes": changes, "combined": combined,
           "new": new, "verdict": verdict, "days": len(days), "periods": history.periods(days),
           "parts": {k: [v[0].isoformat(), v[-1].isoformat()] if v else None for k, v in p.items()},
           "at": datetime.now().isoformat(timespec="seconds")}
    with closing(practice._connect()) as conn, conn:
        conn.execute(_SCHEMA)
        conn.execute("INSERT OR REPLACE INTO rules_search VALUES ('last', ?, ?)", (out["at"], json.dumps(out)))
    return out


def _safe(fn, sym):
    try:
        return fn(sym)
    except Exception:
        return None


def record() -> dict | None:
    with closing(practice._connect()) as conn:
        conn.execute(_SCHEMA)
        row = conn.execute("SELECT stats FROM rules_search WHERE key = 'last'").fetchone()
    return json.loads(row[0]) if row else None
