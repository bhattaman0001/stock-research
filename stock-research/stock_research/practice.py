"""The daily practice plan: each morning 3 intraday and 3 swing shares with every strategy's plan, paper-traded by the app
itself (the swing part: RSI(2) pullback signals), scored after the close, and a 20-30 day scoreboard and month review. Practice only; never places orders."""


import json
from contextlib import closing
from datetime import date, datetime, time

import pandas as pd

from stock_research import config, intraday, storage

OPEN, CLOSE = time(9, 15), time(15, 30)
MONTH_DAYS, MIN_JUDGE, SENSIBLE_TRADES = 30, 20, 15
KEPT_MIN = 0.95                  # under 95% of trades sold at their stop or better: losses beyond plan (gaps through the stop)
FINAL = ("target", "stop", "time", "not_triggered", "gap_skip", "no_setup", "no_prices", "rule_exit", "too_dear", "skipped_level")
# Experiments: the course ideas that lost money in their 60-day test, practised live as paper trades, kept apart from the main plans
EXPERIMENTS = tuple(f"{b}+{f}" for b in intraday.STRATEGIES for f in ("vol", "trend", "skip")) + intraday.SHORTS
EXP_LABEL = {"vol": "volume filter", "trend": "trend filter", "skip": "skip under 1:1"}
CLOSED = ("target", "stop", "time", "rule_exit")      # trades that were bought and sold
NO_PRICES_AFTER = 2              # days: a day still without 1-minute prices after this (a holiday, a Yahoo gap) is given up
_SCHEMA = """
CREATE TABLE IF NOT EXISTS practice_days (day TEXT PRIMARY KEY, made_at TEXT, shares TEXT);
CREATE TABLE IF NOT EXISTS practice_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, kind TEXT, symbol TEXT, strategy TEXT,
    plan TEXT, status TEXT, result TEXT, UNIQUE (day, kind, symbol, strategy));
"""


def _connect():
    return storage.connect(_SCHEMA)


def _before(df: pd.DataFrame, day: date) -> pd.DataFrame:
    return df[df.index.date < day]


def plan_day(day: date, intraday_syms: list[str], swing_syms: list[str], daily_fn, capital: float, now: datetime,
             late_ok: bool = False) -> dict:
    """Save and lock the day's plans: every intraday strategy for each intraday share and every swing strategy for each swing
    share, from daily prices up to the previous close. Refused if the day is already planned, or after 9:15 without late_ok."""
    from stock_research import swing_setups as ss
    if now.date() == day and now.time() >= OPEN and not late_ok:
        raise ValueError("The market has opened: plans are made before 9:15.")
    rows = []
    try:
        nifty = _before(daily_fn("^NSEI"), day)["close"]
    except Exception:
        nifty = pd.Series(dtype=float)                     # no Nifty prices: the trend is 'mixed', trend experiments sit out
    for sym in intraday_syms:
        prior = _before(daily_fn(sym), day)
        for p in intraday.plans(sym, prior, capital, rr=config.PRACTICE_RR):     # new practice plans aim for 3R (Door 2)
            rows.append(("intraday", sym, p["strategy"], p))
        try:                                                # an experiment can never stop the main plans
            rows += [("experiment", sym, key, p) for key, p in _experiments(sym, prior, nifty, capital)]
        except Exception:
            pass
    held = {p["symbol"] for p in plans() if p["kind"] == "swing" and p["strategy"] == "rsi2" and p["status"] not in FINAL}
    for sym in swing_syms:
        if sym not in held:
            rows.append(("swing", sym, "rsi2", _rsi2_plan(_before(daily_fn(sym), day), capital)))
    with closing(_connect()) as conn, conn:
        if conn.execute("SELECT 1 FROM practice_days WHERE day = ?", (day.isoformat(),)).fetchone():
            raise ValueError("This day is already planned: plans are locked.")
        conn.execute("INSERT INTO practice_days VALUES (?, ?, ?)", (day.isoformat(), now.isoformat(timespec="seconds"),
                                                                     json.dumps({"intraday": intraday_syms, "swing": swing_syms})))
        conn.executemany("INSERT INTO practice_plans (day, kind, symbol, strategy, plan, status) VALUES (?, ?, ?, ?, ?, ?)",
                         [(day.isoformat(), k, s, st, json.dumps(p, default=float), _first_status(p)) for k, s, st, p in rows])
    return {"day": day.isoformat(), "plans": len(rows)}


def _experiments(sym: str, prior: pd.DataFrame, nifty: pd.Series, capital: float) -> list[tuple[str, dict]]:
    """The 24 experiment plans for one share: each buy strategy with the volume filter, the trend filter or the 1:1 skip, and
    the six shorts on down-trend days, with exactly the rules of the course-ideas test."""
    tr, lv = intraday.trend(prior, nifty), intraday.levels(prior)
    all_plans = {p["strategy"]: p for p in intraday.plans(sym, prior, capital, shorts=True)}
    out = []
    for base in intraday.STRATEGIES:
        for f in ("vol", "trend", "skip"):
            p = all_plans[base] | {"exp": f, "levels": lv, "trend": tr}
            if f == "trend" and tr != "up":
                p = p | {"no_setup": True}
            out.append((f"{base}+{f}", p))
    for key in intraday.SHORTS:
        p = all_plans[key] | {"exp": "short", "levels": lv, "trend": tr}
        if tr != "down":
            p = p | {"no_setup": True}
        out.append((key, p))
    return out


def _rsi2_plan(daily: pd.DataFrame, capital: float) -> dict:
    """RSI(2) pullback: bought at the close the signal fired, 10% of the account, no stop and no target."""
    from stock_research import paper, tested
    close = float(daily["close"].iat[-1])
    return {"entry_ref": close, "signal_day": daily.index[-1].date().isoformat(), "prev_close": close, "capital": capital,
            "quantity": int(capital * tested.RSI2_SHARE // (close * (1 + paper.SLIPPAGE)))}


def _first_status(plan: dict) -> str:
    if plan.get("no_setup"):
        return "no_setup"
    if "signal_day" in plan:
        return "open" if plan["quantity"] > 0 else "too_dear"
    return "waiting"


def rsi2_pick(frames: dict[str, pd.DataFrame]) -> list[str]:
    """Every share whose last close fired the RSI(2) pullback signal."""
    from stock_research import tested
    return sorted(s for s, df in frames.items() if len(df) and bool(tested.rsi2_signals(df).iat[-1]))


def strategy_name(kind: str, key: str) -> str:
    from stock_research import swing_setups as ss
    if kind == "experiment":
        base, _, f = key.partition("+")
        return f"{intraday.NAMES[base]} · {EXP_LABEL[f]}" if f else intraday.NAMES[key]
    return intraday.NAMES[key] if kind == "intraday" else "RSI(2) pullback" if key == "rsi2" else ss.NAMES[key]


def plans(day: date | None = None) -> list[dict]:
    q = "SELECT id, day, kind, symbol, strategy, plan, status, result FROM practice_plans"
    args = ()
    if day:
        q, args = q + " WHERE day = ?", (day.isoformat(),)
    with closing(_connect()) as conn:
        rows = conn.execute(q + " ORDER BY id", args).fetchall()
    return [{"id": i, "day": d, "kind": k, "symbol": s, "strategy": st, "plan": json.loads(p), "status": status,
             "result": json.loads(r) if r else None} for i, d, k, s, st, p, status, r in rows]


def log_plan(plan_id: int, now: datetime) -> None:
    """Mark a saved practice plan as logged by you (Door 2), only before 09:15 on its day: after that the trade could have
    started, and logging would let hindsight pick the winners."""
    with closing(_connect()) as conn, conn:
        row = conn.execute("SELECT day, plan FROM practice_plans WHERE id = ?", (plan_id,)).fetchone()
        if row is None:
            raise ValueError("No such plan.")
        day, plan = date.fromisoformat(row[0]), json.loads(row[1])
        if now >= datetime.combine(day, OPEN):
            raise ValueError("Logging closed at 09:15: the trade could already have started.")
        if plan.get("logged"):
            raise ValueError("Already logged.")
        conn.execute("UPDATE practice_plans SET plan = ? WHERE id = ?", (json.dumps(plan | {"logged": now.isoformat(timespec="seconds")}), plan_id))


def logged() -> list[dict]:
    """The plans you logged from Door 2, oldest first."""
    return [p for p in plans() if p["plan"].get("logged")]


def days() -> list[dict]:
    with closing(_connect()) as conn:
        return [{"day": d, "made_at": m, "shares": json.loads(s)} for d, m, s in conn.execute("SELECT * FROM practice_days ORDER BY day")]


def _swing(plan: dict, day: date, daily: pd.DataFrame, now: datetime) -> dict:
    """A swing plan with the paper-trading rules on daily bars from its day: fill at that day's open (0.05% worse), GAP_SKIP if
    the open is past a level, then stop first, target, or the close of the 10th day; delivery charges."""
    from stock_research import paper, technicals
    if "signal_day" in plan:
        return _rsi2(plan, daily, now)
    d = daily[(daily.index.date >= day) & ((daily.index.date < now.date()) | (now.time() >= CLOSE))]
    if d.empty:
        return {"status": "waiting"}
    first = d.iloc[0]
    if first["open"] <= plan["stop"] or first["open"] >= plan["target"]:
        return {"status": "gap_skip", "entry": None, "pnl": 0.0, "costs": 0.0, "r": None}
    fill = float(first["open"]) * (1 + paper.SLIPPAGE)
    ex = paper._walk(plan, d)
    base = {"entry": fill, "entry_day": d.index[0].date().isoformat(), "qty": plan["quantity"]}
    if not ex:
        return base | {"status": "open"}
    q = plan["quantity"]
    c = technicals.charges_rupees(q * fill, q * ex["exit_price"])
    pnl = q * (ex["exit_price"] - fill) - c
    r = pnl / (q * (fill - plan["stop"])) if fill > plan["stop"] and q else None
    return base | {"status": ex["reason"].lower(), "exit": ex["exit_price"], "exit_day": ex["exit_day"], "costs": c, "pnl": pnl, "r": r,
                   "kept_plan": ex["reason"] != "STOP" or ex["exit_price"] >= plan["stop"] * (1 - paper.SLIPPAGE) - 1e-9}


def _rsi2(plan: dict, daily: pd.DataFrame, now: datetime) -> dict:
    """Held from the signal close until the first finished day that closes above its 5-day average, sold at that close."""
    from stock_research import paper, technicals, tested
    if plan["quantity"] <= 0:
        return {"status": "too_dear", "entry": None, "pnl": 0.0, "costs": 0.0, "r": None}
    q, fill = plan["quantity"], plan["entry_ref"] * (1 + paper.SLIPPAGE)
    c = daily["close"].astype(float)
    above = c > c.rolling(5, min_periods=5).mean()
    done = (daily.index.date < now.date()) | ((daily.index.date == now.date()) & (now.time() >= CLOSE))
    after = (daily.index.date > date.fromisoformat(plan["signal_day"])) & done
    base = {"entry": fill, "entry_day": plan["signal_day"], "qty": q}
    sold = c[after & above]
    held = c[after]
    if sold.empty:
        return base | {"status": "open", "worst": float(min(held.min(), plan["entry_ref"]) / fill - 1) if len(held) else plan["entry_ref"] / fill - 1}
    day = sold.index[0]
    exit_ = float(sold.iat[0]) * (1 - paper.SLIPPAGE)
    cost = technicals.charges_rupees(q * fill, q * exit_)
    pnl = q * (exit_ - fill) - cost
    return base | {"status": "rule_exit", "exit": exit_, "exit_day": day.date().isoformat(), "costs": cost, "pnl": pnl,
                   "r": pnl / (plan["capital"] * 0.01), "worst": float(min(held[held.index <= day].min(), plan["entry_ref"]) / fill - 1),
                   "kept_plan": True}


def _refresh(symbol: str) -> None:
    from stock_research import market_data
    _quiet(market_data.update_prices, symbol)


def settle(now: datetime | None = None, bars_fn=None, daily_fn=None, refresh_fn=None) -> dict:
    """Move every unfinished plan with the prices known now: intraday plans replay their day's 1-minute bars, swing plans run
    on daily bars. Running it again, or long after the day, gives the same results. {'checked', 'finished'}."""
    from stock_research import market_data
    now = now or datetime.now()
    fetch = bars_fn or intraday.bars
    seen: dict = {}

    def bars_fn(sym, d):                                   # one download per share and day in a pass, however many plans
        if (sym, d) not in seen:
            seen[(sym, d)] = fetch(sym, d)
        return seen[(sym, d)]
    daily_fn = daily_fn or market_data.load_prices
    refresh_fn = refresh_fn or _refresh
    if now.time() >= CLOSE:                            # a price saved in market hours is part of the day: fetch the final close first
        for s in sorted({p["symbol"] for p in plans() if p["strategy"] == "rsi2" and p["status"] not in FINAL}):
            refresh_fn(s)
    done = {"checked": 0, "finished": 0}
    for p in sorted(plans(), key=lambda p: p["kind"] == "experiment"):     # main plans first, experiments after
        if p["status"] in FINAL:
            continue
        day = date.fromisoformat(p["day"])
        if day > now.date() or (day == now.date() and now.time() < OPEN):
            continue
        if p["kind"] in ("intraday", "experiment"):
            b = bars_fn(p["symbol"], day)
            if day == now.date() and b is not None and not b.empty:      # the current minute is still forming: leave it out
                b = b[b.index + pd.Timedelta(minutes=1) <= pd.Timestamp(now)]
            if p["kind"] == "experiment":
                res = _replay_experiment(p, b, day, bars_fn)
            else:
                res = intraday.replay(p["plan"], b, p["plan"]["prev_close"], tweak={"rr": p["plan"].get("rr", intraday.RR)})
            if res["status"] == "no_data" and (now.date() - day).days > NO_PRICES_AFTER:
                res["status"] = "no_prices"
        else:
            df = daily_fn(p["symbol"])
            df.index = pd.to_datetime(df.index)
            res = _swing(p["plan"], day, df, now)
            if res["status"] in ("waiting", "open") and now.weekday() < 5 and OPEN <= now.time() < CLOSE:
                b = bars_fn(p["symbol"], now.date())                         # today's latest price, for the page only
                if b is not None and not b.empty:
                    b = b[b.index + pd.Timedelta(minutes=1) <= pd.Timestamp(now)]
                if b is not None and not b.empty:
                    res |= {"last": float(b["close"].iat[-1]), "last_time": b.index[-1].strftime("%H:%M")}
        done["checked"] += 1
        done["finished"] += res["status"] in FINAL
        with closing(_connect()) as conn, conn:
            conn.execute("UPDATE practice_plans SET status = ?, result = ? WHERE id = ?", (res["status"], json.dumps(res, default=float), p["id"]))
    return done


def _replay_experiment(p: dict, b: pd.DataFrame, day: date, bars_fn) -> dict:
    """An experiment plan on its day's bars with its filter: volume (yesterday's bars start the average) or the 1:1 skip."""
    from datetime import timedelta
    pl = p["plan"]
    if pl.get("no_setup") or b is None or b.empty:
        return intraday.replay(pl, b, pl["prev_close"])
    ok = None
    if pl["exp"] == "vol":
        prev = day - timedelta(days=1)
        while prev.weekday() >= 5:
            prev -= timedelta(days=1)
        try:
            hist = bars_fn(p["symbol"], prev)
        except Exception:
            hist = None
        ok = intraday.volume_ok(b, hist if hist is not None and not hist.empty else None)
    return intraday.replay(pl, b, pl["prev_close"], vol_ok=ok, skip_levels=pl["levels"] if pl["exp"] == "skip" else None)


def scoreboard() -> list[dict]:
    """Per kind and strategy: plans, triggered, closed trades, win %, average and worst R, kept-to-plan %, total profit."""
    from stock_research import swing_setups as ss
    out = []
    every = plans()
    for kind, keys in (("intraday", intraday.STRATEGIES), ("swing", ("rsi2",) + tuple(ss.STRATEGIES)), ("experiment", EXPERIMENTS)):
        for key, rr in ((k, r) for k in keys for r in sorted({p["plan"].get("rr", intraday.RR) for p in every
                                                              if p["kind"] == kind and p["strategy"] == k} or {intraday.RR})):
            ps = [p for p in every if p["kind"] == kind and p["strategy"] == key and p["plan"].get("rr", intraday.RR) == rr]
            if (kind == "swing" and key != "rsi2" or kind == "experiment") and not ps:
                continue                                 # the old six show only where they have practice history
            closed = [p["result"] for p in ps if p["status"] in CLOSED]
            rs = [r["r"] for r in closed if r.get("r") is not None]
            out.append({"kind": kind, "strategy": key, "rr": rr, "plans": len(ps),
                        "triggered": sum(1 for p in ps if (p["result"] or {}).get("entry") is not None),
                        "trades": len(closed), "win_pct": sum(r["pnl"] > 0 for r in closed) / len(closed) if closed else None,
                        "avg_r": sum(rs) / len(rs) if rs else None, "worst_r": min(rs) if rs else None,
                        "kept_pct": sum(bool(r.get("kept_plan")) for r in closed) / len(closed) if closed else None,
                        "pnl": sum(r["pnl"] for r in closed),
                        "judge": "too few trades to judge" if len(closed) < MIN_JUDGE else "enough to judge"})
    return out


def verdict(row: dict, replay_avg_r: float | None) -> str:
    """Worked sensibly: 15+ trades, positive average R, at least 95% of trades kept to plan (sold at their stop or better; charges
    are not a broken plan), and its longer test positive. Did not work: average R at or below zero, or fewer kept to plan.
    Otherwise promising."""
    if row["avg_r"] is None:
        return "Promising, keep testing"
    if row["avg_r"] <= 0 or (row.get("kept_pct") is not None and row["kept_pct"] < KEPT_MIN):
        return "Did not work"
    if row["trades"] >= SENSIBLE_TRADES and replay_avg_r is not None and replay_avg_r > 0:
        return "Worked sensibly"
    return "Promising, keep testing"


def month() -> dict:
    """{'planned_days', 'of': 30, 'first', 'last'}."""
    ds = days()
    return {"planned_days": len(ds), "of": MONTH_DAYS, "first": ds[0]["day"] if ds else None, "last": ds[-1]["day"] if ds else None}


# ---- the background checker: every 10 seconds in market hours, every 10 minutes otherwise, while the app runs

import threading

CHECK_OPEN, CHECK_CLOSED = 10, 600
_checker: dict = {"started": False}
_checker_lock = threading.Lock()


def wait_seconds(now: datetime) -> int:
    return CHECK_OPEN if now.weekday() < 5 and OPEN <= now.time() < CLOSE else CHECK_CLOSED


COLLECT_AFTER = time(15, 45)
DOWNLOADS = 6                    # parallel Yahoo downloads (the same as the price updates in Plan a trade)     # Yahoo has the whole day's 5-minute bars by then


def _collect_day(now: datetime) -> date:
    """The session whose bars should be saved: today after 15:45 on a weekday, else the last weekday before."""
    from datetime import timedelta
    d = now.date() if now.weekday() < 5 and now.time() >= COLLECT_AFTER else now.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def collect_5m(now: datetime, members_fn=None, save_fn=None) -> dict | None:
    """Once per session: save the Nifty 100's complete 5-minute days (Yahoo's 60-day window fills any days missed while the app
    was closed). None when already done. {'day', 'saved', 'failed'}."""
    from stock_research import scanner
    day = _collect_day(now).isoformat()
    with closing(storage.connect(_COLLECT_SCHEMA)) as conn:
        if conn.execute("SELECT 1 FROM bars_5m_runs WHERE day = ?", (day,)).fetchone():
            return None
    members_fn = members_fn or (lambda: [m["symbol"] for m in scanner.members("nifty100")])
    names = list(members_fn()) + ["^NSEI"]                        # the Nifty index too, for the options test
    save_fn = save_fn or intraday.save_5m
    from concurrent.futures import ThreadPoolExecutor

    def one(sym):
        try:
            return bool(save_fn(sym)), None
        except Exception as e:
            return False, e
    with ThreadPoolExecutor(DOWNLOADS) as ex:                  # Yahoo downloads 6 at a time; results kept in the names' order
        results = list(ex.map(one, names))
    saved = sum(ok for ok, _ in results)
    failed = [sym for sym, (_, err) in zip(names, results) if err is not None]
    with closing(storage.connect(_COLLECT_SCHEMA)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO bars_5m_runs VALUES (?, ?, ?)", (day, now.isoformat(timespec="seconds"), saved))
    return {"day": day, "saved": saved, "failed": failed}


_COLLECT_SCHEMA = "CREATE TABLE IF NOT EXISTS bars_5m_runs (day TEXT PRIMARY KEY, at TEXT, saved INTEGER)"


def _options_tick(now: datetime) -> None:
    from stock_research import options
    _quiet(options.tick, now)


def _collect_daily(now: datetime) -> None:
    _quiet(collect_5m, now)


def checker_tick(now: datetime | None = None, bars_fn=None, daily_fn=None) -> dict | None:
    """Save the Nifty 100's 5-minute day once after the close, then settle the unfinished plans, if any. Intraday bars are
    fetched fresh until the day is complete, then read from the saved copy."""
    _collect_daily(now or datetime.now())
    _options_tick(now or datetime.now())
    if any(p["status"] not in FINAL for p in plans()):
        return settle(now, bars_fn, daily_fn)
    return None


def ensure_checker(spawn=None) -> None:
    """Once per app process: start the background loop that keeps the practice plans moving."""
    import time
    with _checker_lock:
        if _checker["started"]:
            return
        _checker["started"] = True

    def loop():
        while True:
            try:
                checker_tick()
            except Exception:
                pass
            time.sleep(wait_seconds(datetime.now()))
    (spawn or (lambda fn: threading.Thread(target=fn, name="practice-checker", daemon=True).start()))(loop)


# ---- the 60-day test: each intraday strategy on Yahoo's last 60 days of 5-minute bars, the scoreboard's starting record

_REPLAY_SCHEMA = "CREATE TABLE IF NOT EXISTS practice_replay (strategy TEXT PRIMARY KEY, stats TEXT)"


def _yahoo_5m(symbol: str) -> pd.DataFrame:
    """Every saved 5-minute day plus whatever Yahoo has now (saved as it is read)."""
    return intraday.history_5m(symbol)


def replay_test(symbols: list[str], bars_fn=None, daily_fn=None, capital: float | None = None) -> dict:
    """{strategy: {trades, wins, avg_r, worst_r, days}} over every day in the bars, plans made from the daily prices before each
    day. Saved, replacing the previous record."""
    from stock_research import market_data
    from stock_research import paper
    bars_fn, daily_fn = bars_fn or _yahoo_5m, daily_fn or market_data.load_prices
    capital = capital or paper.account()["start"]              # the same account size as the daily practice, so R compares
    rs: dict[str, list[float]] = {k: [] for k in intraday.STRATEGIES}
    n_days = 0
    for sym in symbols:
        b, daily = bars_fn(sym), daily_fn(sym)
        if b is None or b.empty or daily is None or daily.empty:
            continue
        daily.index = pd.to_datetime(daily.index)
        for day, bars in b.groupby(b.index.date):
            prior = _before(daily, day)
            if len(prior) < 20:
                continue
            n_days += 1
            for p in intraday.plans(sym, prior, capital):
                res = intraday.replay(p, bars, p["prev_close"])
                if res["status"] in ("target", "stop", "time") and res["r"] is not None:
                    rs[p["strategy"]].append(res["r"])
    out = {k: {"trades": len(v), "wins": sum(r > 0 for r in v), "avg_r": sum(v) / len(v) if v else None,
               "worst_r": min(v) if v else None, "days": n_days} for k, v in rs.items()}
    with closing(storage.connect(_REPLAY_SCHEMA)) as conn, conn:
        conn.execute("DELETE FROM practice_replay")
        conn.executemany("INSERT INTO practice_replay VALUES (?, ?)", [(k, json.dumps(v)) for k, v in out.items()])
    return out


def replay_record() -> dict:
    with closing(storage.connect(_REPLAY_SCHEMA)) as conn:
        return {k: json.loads(v) for k, v in conn.execute("SELECT strategy, stats FROM practice_replay")}


# ---- Plan a trade: the morning click

def next_session(now: datetime) -> date:
    """The session a click plans: today until 3:30 pm on a weekday (after 9:15 the plans are marked late), else the next weekday. (NSE holidays are not known here: a
    holiday's plans simply find no bars and stay waiting.)"""
    from datetime import timedelta
    d = now.date() if now.time() < CLOSE else now.date() + timedelta(days=1)      # until the close, today (late if after 9:15)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _plan_inputs(now: datetime):
    """Update prices and pick the day's shares: (intraday shares, RSI(2) shares, daily price function)."""
    from concurrent.futures import ThreadPoolExecutor
    from stock_research import market_data, scanner
    members = {m["symbol"]: m["industry"] for m in scanner.members("nifty200")}
    top100 = {m["symbol"] for m in scanner.members("nifty100")}
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda s: _quiet(market_data.update_prices, s), list(members) + ["^NSEI", "^INDIAVIX"]))
    frames = {s: market_data.load_prices(s) for s in members}
    frames = {s: d.set_axis(pd.to_datetime(d.index)) for s, d in frames.items() if d is not None and not d.empty}
    day = next_session(now)
    intra = intraday.pick({s: d for s, d in frames.items() if s in top100}, members, n=3, now=now)
    swing = rsi2_pick({s: _before(d, day) for s, d in frames.items()})

    def daily(s):
        d = market_data.load_prices(s)
        return d.set_axis(pd.to_datetime(d.index))
    return intra, swing, daily


def plan_today(now: datetime, late_ok: bool = False) -> dict:
    """Bring prices up to date, pick 3 intraday shares and the RSI(2) shares, and lock every strategy's plan for the next
    session; the Nifty options plans too (only once their estimated test has passed)."""
    from stock_research import options, paper
    intra, swing, daily = _plan_inputs(now)
    day = next_session(now)
    out = plan_day(day, intra, swing, daily_fn=daily, capital=paper.account()["start"], now=now, late_ok=late_ok)
    return out | {"options": _quiet(options.plan_day, day, now)}


def _quiet(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


# ---- the course-ideas test (Plan 14): four ideas from a beginner course, judged on the same 60 days in two halves

RUNS = ("baseline", "volume", "trend", "skip", "shorts", "long_all", "all")
JUDGED = ("volume", "trend", "skip", "shorts", "long_all", "all")
MIN_COURSE_TRADES = 30
_BASE = {"orb_s": "orb", "pdl_s": "pdh", "vwap_s": "vwap", "gap_s": "gap", "nr7_s": "nr7", "pivot_s": "pivot"}
_COURSE_SCHEMA = "CREATE TABLE IF NOT EXISTS practice_course_test (key TEXT PRIMARY KEY, at TEXT, stats TEXT)"
# run -> (longs on, shorts on, volume filter, trend filter, 1:1 skip)
_CONFIG = {"baseline": (True, False, False, False, False), "volume": (True, False, True, False, False),
           "trend": (True, False, False, True, False), "skip": (True, False, False, False, True),
           "shorts": (False, True, False, True, False), "long_all": (True, False, True, True, True),
           "all": (True, True, True, True, True)}


def _judge(run: dict, base: dict | None) -> str:
    """Passed: at least 30 trades over the 60 days, an average R above the baseline's in both halves (shorts, which have no
    baseline: above zero) and above zero in both halves. Better than the baseline but still below zero in a half: 'better than
    today's rules, still losing'."""
    if run["trades"] < MIN_COURSE_TRADES:
        return "too few to judge"
    for half in ("first", "second"):
        r = run[half]["avg_r"]
        ref = 0.0 if base is None else base[half]["avg_r"]
        if r is None or ref is None or r <= ref:
            return "did not help"
    if any(run[half]["avg_r"] <= 0 for half in ("first", "second")):
        return "better than today's rules, still losing"     # less bad is not good: still loses money after charges
    return "passed"


def _stats(rows: list[tuple], split) -> dict:
    def part(rs):
        return {"trades": len(rs), "avg_r": sum(rs) / len(rs) if rs else None}
    rs = [r for _, r in rows]
    return {"trades": len(rs), "wins": sum(r > 0 for r in rs), "avg_r": sum(rs) / len(rs) if rs else None,
            "worst_r": min(rs) if rs else None, "first": part([r for d, r in rows if d < split]),
            "second": part([r for d, r in rows if d >= split])}


def course_test(symbols: list[str], bars_fn=None, daily_fn=None, nifty=None, capital: float | None = None) -> dict:
    """The seven runs over every day in the bars, plans made from daily prices before each day, each trade's R kept per run and
    strategy (a short counted under the strategy it mirrors), split at the middle day, judged and saved."""
    from stock_research import market_data, paper
    bars_fn, daily_fn = bars_fn or _yahoo_5m, daily_fn or market_data.load_prices
    capital = capital or paper.account()["start"]
    if nifty is None:
        n = market_data.load_prices("^NSEI")
        nifty = n.set_axis(pd.to_datetime(n.index))["close"]
    nifty = nifty.sort_index()
    found: dict[str, dict[str, list]] = {run: {k: [] for k in intraday.STRATEGIES} for run in RUNS}
    all_days: set = set()
    failed = []
    from concurrent.futures import ThreadPoolExecutor

    def fetch(sym):
        try:
            return bars_fn(sym), daily_fn(sym)
        except Exception:
            return None
    with ThreadPoolExecutor(DOWNLOADS) as ex:                  # download first, 6 at a time; replay below in the same order
        fetched = list(ex.map(fetch, symbols))
    for sym, got in zip(symbols, fetched):
        if got is None:                               # one share Yahoo won't serve must not lose the others' work
            failed.append(sym)
            continue
        b, daily = got
        if b is None or b.empty or daily is None or daily.empty:
            continue
        daily.index = pd.to_datetime(daily.index)
        prev = None
        for day, bars in b.groupby(b.index.date):
            prior = _before(daily, day)
            if len(prior) < 20:
                prev = bars
                continue
            all_days.add(day)
            tr = intraday.trend(prior, nifty[nifty.index.date < day])
            lv, ok = intraday.levels(prior), intraday.volume_ok(bars, prev)
            cache: dict = {}
            for p in intraday.plans(sym, prior, capital, shorts=True):
                short = p["side"] == "short"
                for run, (longs, shorts, vol, trd, skip) in _CONFIG.items():
                    if (short and not shorts) or (not short and not longs):
                        continue
                    if trd and tr != ("down" if short else "up"):
                        continue
                    key = (p["strategy"], vol, skip)
                    if key not in cache:
                        cache[key] = intraday.replay(p, bars, p["prev_close"], vol_ok=ok if vol else None,
                                                     skip_levels=lv if skip else None)
                    res = cache[key]
                    if res["status"] in ("target", "stop", "time") and res["r"] is not None:
                        found[run][_BASE.get(p["strategy"], p["strategy"])].append((day, res["r"]))
            prev = bars
    days = sorted(all_days)
    split = days[len(days) // 2] if days else None
    runs = {run: {k: _stats(v, split) for k, v in per.items()} for run, per in found.items()}
    verdict = {run: {k: _judge(runs[run][k], None if run == "shorts" else runs["baseline"][k]) for k in intraday.STRATEGIES}
               for run in JUDGED}
    from stock_research import history
    out = {"runs": runs, "verdict": verdict, "days": len(days), "periods": history.periods(days), "split_day": split.isoformat() if split else None,
           "symbols": len(symbols), "failed": failed}
    with closing(storage.connect(_COURSE_SCHEMA)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO practice_course_test VALUES ('result', ?, ?)",
                     (datetime.now().isoformat(timespec="seconds"), json.dumps(out, default=float)))
    return out


def course_record() -> dict:
    """The saved course-ideas test with 'at', or {} before the first run."""
    with closing(storage.connect(_COURSE_SCHEMA)) as conn:
        row = conn.execute("SELECT at, stats FROM practice_course_test WHERE key = 'result'").fetchone()
    return json.loads(row[1]) | {"at": row[0]} if row else {}
