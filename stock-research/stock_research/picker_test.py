"""Is the intraday picker any good? Its 3 shares against random draws, all shares, and itself with one rule off, on the saved
5-minute prices. Each share-day is replayed once; every group is only a choice of shares per day. Research only."""

import json
import random
import statistics
from contextlib import closing
from datetime import date, datetime, time

import pandas as pd

from stock_research import history, intraday, practice

SEED, DRAWS, PICKS = 17, 200, 3
MIN_DAYS, MIN_TRADES, BEAT, HURT = 40, 100, 0.8, 0.02
CLOSED = ("target", "stop", "time")
_SCHEMA = "CREATE TABLE IF NOT EXISTS picker_test (key TEXT PRIMARY KEY, at TEXT, stats TEXT)"


def _load(symbols, bars_fn, daily_fn) -> list[tuple]:
    """(symbol, 5-minute bars, daily prices), 6 at a time, in the given order; a share that fails is left out."""
    from concurrent.futures import ThreadPoolExecutor

    def fetch(sym):
        try:
            b, d = bars_fn(sym), daily_fn(sym)
        except Exception:
            return None
        if b is None or b.empty or d is None or d.empty:
            return None
        return sym, b, d.set_axis(pd.to_datetime(d.index))
    with ThreadPoolExecutor(practice.DOWNLOADS) as ex:
        return [x for x in ex.map(fetch, symbols) if x is not None]


def results(loaded: list[tuple], capital: float) -> dict[tuple, list[float]]:
    """The R of every closed trade of the 6 long rules, per (day, share), plans from daily prices before the day."""
    out = {}
    for sym, bars, daily in loaded:
        for day, b in bars.groupby(bars.index.date):
            prior = practice._before(daily, day)
            if len(prior) < 20:
                continue
            rs = []
            for p in intraday.plans(sym, prior, capital):
                res = intraday.replay(p, b, p["prev_close"])
                if res["status"] in CLOSED and res["r"] is not None:
                    rs.append(float(res["r"]))
            out[(day, sym)] = rs
    return out


def choose(frames: dict[str, pd.DataFrame], sectors: dict[str, str], days: list[date], n: int = PICKS,
           off: str | None = None, avail: dict | None = None) -> dict[date, list[str]]:
    """What the picker would have chosen each morning, from daily prices before that day only; with `avail`, only among
    the shares that have 5-minute bars that day (the list of that time, not today's)."""
    def pool(d):
        keep = set(avail.get(d, [])) if avail is not None else None
        return {s: practice._before(f, d) for s, f in frames.items() if keep is None or s in keep}
    return {d: intraday.pick(pool(d), sectors, n=n, now=datetime.combine(d, time(9, 0)), off=off) for d in days}


def draws(avail: dict[date, list[str]], sectors: dict[str, str], n_draws: int = DRAWS, k: int = PICKS) -> list[dict]:
    """n_draws random choices of k shares a day, one per sector, from the shares with prices that day; fixed seed."""
    rng = random.Random(SEED)
    out = []
    for _ in range(n_draws):
        one = {}
        for d in sorted(avail):
            pool = sorted(avail[d])
            rng.shuffle(pool)
            got, seen = [], set()
            for s in pool:
                sec = sectors.get(s) or s
                if sec not in seen:
                    seen.add(sec)
                    got.append(s)
                if len(got) == k:
                    break
            one[d] = got
        out.append(one)
    return out


def gather(res: dict[tuple, list[float]], choice: dict[date, list[str]]) -> list[tuple]:
    """(day, R) of every trade of the chosen shares; a chosen share without prices that day adds nothing."""
    return [(d, r) for d, syms in choice.items() for s in syms for r in res.get((d, s), [])]


def _avg(rows) -> float | None:
    return sum(r for _, r in rows) / len(rows) if rows else None


def stats(rows: list[tuple]) -> dict:
    return {"avg_r": _avg(rows), "trades": len(rows), "win_rate": sum(r > 0 for _, r in rows) / len(rows) if rows else None}


def judge(picker: list[tuple], draw_rows: list[list[tuple]], days: list[date]) -> dict:
    """Passed only with enough data, beating the median draw in both halves and at least 80% of draws overall."""
    days = sorted(days)
    split = days[len(days) // 2] if days else None

    def med(vals):
        vals = [v for v in vals if v is not None]
        return statistics.median(vals) if vals else None
    halves = {}
    for name, keep in (("first", lambda d: d < split), ("second", lambda d: d >= split)):
        halves[name] = {"picker": _avg([x for x in picker if keep(x[0])]),
                        "median": med([_avg([x for x in rows if keep(x[0])]) for rows in draw_rows])}
    mine = _avg(picker)
    beats = (sum(mine is not None and (a := _avg(rows)) is not None and mine > a for rows in draw_rows) / len(draw_rows)
             if draw_rows else 0.0)
    if len(days) < MIN_DAYS or len(picker) < MIN_TRADES:
        verdict = "not enough days yet"
    elif beats >= BEAT and all(h["picker"] is not None and h["median"] is not None and h["picker"] > h["median"]
                               for h in halves.values()):
        verdict = "passed"
    else:
        verdict = "no better than random"
    return {"verdict": verdict, "beats": beats, "halves": halves, "split_day": split.isoformat() if split else None}


def hurts(avgs: dict[str, float | None]) -> list[str]:
    """Rules whose removal raises the picker's average R by more than 0.02 R."""
    base = avgs.get("picker")
    return [r for r in intraday.PICK_RULES
            if base is not None and avgs.get(f"off_{r}") is not None and avgs[f"off_{r}"] - base > HURT]


def run(symbols: list[str], sectors: dict[str, str], bars_fn=None, daily_fn=None, capital: float | None = None,
        n_draws: int = DRAWS) -> dict:
    from stock_research import market_data, paper
    loaded = _load(symbols, bars_fn or intraday.load_5m, daily_fn or market_data.load_prices)
    res = results(loaded, capital or paper.account()["start"])
    frames = {s: d for s, _, d in loaded}
    avail: dict[date, list[str]] = {}
    for d, s in res:
        avail.setdefault(d, []).append(s)
    days = sorted(avail)
    picked = gather(res, choose(frames, sectors, days, avail=avail))
    draw_rows = [gather(res, c) for c in draws(avail, sectors, n_draws)]
    groups = {"picker": stats(picked), "all": stats(gather(res, avail))}
    draw_stats = [stats(rows) for rows in draw_rows]
    groups["random"] = {k: statistics.median(v) if (v := [s[k] for s in draw_stats if s[k] is not None]) else None
                        for k in ("avg_r", "trades", "win_rate")}
    for r in intraday.PICK_RULES:
        groups[f"off_{r}"] = stats(gather(res, choose(frames, sectors, days, off=r, avail=avail)))
    out = judge(picked, draw_rows, days) | {
        "groups": groups, "days": len(days), "periods": history.periods(days), "draws": n_draws, "at": datetime.now().isoformat(timespec="seconds"),
        "hurts": hurts({k: v["avg_r"] for k, v in groups.items()})}
    with closing(practice._connect()) as conn, conn:
        conn.execute(_SCHEMA)
        conn.execute("INSERT OR REPLACE INTO picker_test VALUES ('last', ?, ?)", (out["at"], json.dumps(out)))
    return out


def record() -> dict | None:
    with closing(practice._connect()) as conn:
        conn.execute(_SCHEMA)
        row = conn.execute("SELECT stats FROM picker_test WHERE key = 'last'").fetchone()
    return json.loads(row[0]) if row else None
