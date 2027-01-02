"""Tested strategies: two published rule sets copied exactly, with no tuning, and tested once on our prices with Indian costs.

RSI(2) pullback (Connors & Alvarez, Short Term Trading Strategies That Work, 2008): buy at the close when the close is above its
200-day average and the 2-day RSI is below 5; sell at the first close above the 5-day average. No stop, no target.

Momentum (NSE Nifty200 Momentum 30 method; Jegadeesh & Titman 1993): the 30 Nifty 200 shares with the best 6- and 12-month
returns per unit of yearly volatility, rebalanced on the last trading day of June and December (NSE's schedule), scored on prices up to the end of May and
November. Equal weight here (NSE uses
free-float weights). No stop, no target. Research only; never places orders.
"""

import numpy as np
import pandas as pd

from stock_research import paper, technicals

RSI2_ENTRY = 5
RSI2_SHARE = 0.10              # each trade: 10% of the account
RSI2_MIN_DAYS = 200


def rsi2(close: pd.Series) -> pd.Series:
    return technicals.rsi(close, 2)


def rsi2_signals(df: pd.DataFrame) -> pd.Series:
    """True on a day whose close is above its 200-day average with RSI(2) below 5."""
    c = df["close"]
    sma200 = c.rolling(RSI2_MIN_DAYS, min_periods=RSI2_MIN_DAYS).mean()
    return ((c > sma200) & (rsi2(c) < RSI2_ENTRY)).fillna(False).astype(bool)


def rsi2_trades(df: pd.DataFrame, capital: float = 100_000.0) -> list[dict]:
    """Every trade the rules made, one at a time: bought at the signal close, sold at the first later close above the 5-day
    average, slippage in both prices and delivery charges on 10% of `capital`. Rows in swing.stats's shape plus `worst` (the
    lowest close while held against the price paid). A trade still open when the data ends is left out."""
    c = df["close"].astype(float)
    above = (c > c.rolling(5, min_periods=5).mean()).to_numpy()
    days, closes = list(df.index), c.to_numpy()
    out, free_from = [], 0
    for i in np.flatnonzero(rsi2_signals(df).to_numpy()):
        if i < free_from:
            continue
        fill = closes[i] * (1 + paper.SLIPPAGE)
        qty = int(capital * RSI2_SHARE // fill)
        if qty <= 0:
            continue                                   # dearer than 10% of the account: no trade
        later = np.flatnonzero(above[i + 1:])
        if not len(later):
            break                                      # still open when the data ends
        k = i + 1 + int(later[0])
        exit_ = closes[k] * (1 - paper.SLIPPAGE)
        costs = technicals.charges_rupees(qty * fill, qty * exit_)
        out.append({"signal_date": days[i].date(), "entry_date": days[i].date(), "exit_date": days[k].date(), "entry": fill,
                    "exit": float(exit_), "days": int(k - i), "worst": float(closes[i:k + 1].min() / fill - 1),
                    "ret": float((exit_ - fill) / fill - costs / (qty * fill))})
        free_from = k + 1
    return out


# ---------------------------------------------------------------- momentum

MOM_TOP = 30
MOM_Z_CAP = 3.0
MOM_MIN_DAYS = 252             # a year of prices before a share can be scored
MOM_CAPITAL = 1_000_000.0      # the paper portfolio: ₹10 lakh, so ₹33,000 a share buys whole shares of nearly every member
_SIX, _YEAR = 126, 252


def momentum_scores(frames: dict[str, pd.DataFrame], asof: pd.Timestamp) -> pd.Series:
    """Each share's momentum score from closes strictly before `asof`, highest first: the 6- and 12-month returns, each divided
    by the yearly volatility of daily returns, turned into z-scores across the shares (capped at ±3) and averaged."""
    rows = {}
    for sym, df in frames.items():
        c = df["close"][df.index < asof].dropna()
        if len(c) <= MOM_MIN_DAYS:
            continue
        vol = c.pct_change().iloc[-_YEAR:].std() * np.sqrt(_YEAR)
        if not vol > 0:
            continue
        rows[sym] = (c.iat[-1] / c.iat[-1 - _SIX] - 1) / vol, (c.iat[-1] / c.iat[-1 - _YEAR] - 1) / vol
    if len(rows) < 2:
        return pd.Series(dtype=float)
    x = pd.DataFrame(rows, index=["r6", "r12"]).T
    z = ((x - x.mean()) / x.std(ddof=0)).clip(-MOM_Z_CAP, MOM_Z_CAP)
    return z.mean(axis=1).sort_values(ascending=False)


def _last_weekday(year: int, month: int) -> pd.Timestamp:
    d = (pd.Timestamp(year, month, 1) + pd.offsets.MonthEnd(0)).normalize()
    while d.weekday() >= 5:
        d -= pd.Timedelta(days=1)
    return d


def rebalance_days(index: pd.DatetimeIndex) -> list[pd.Timestamp]:
    """NSE's schedule for the Nifty200 Momentum 30: the last trading day of June and of December (the close). A month still in
    progress in `index` has no rebalance yet."""
    out = []
    for y in sorted(set(index.year)):
        for m in (6, 12):
            month = index[(index.year == y) & (index.month == m)]
            if len(month) and (index.max() > month[-1] or month[-1] >= _last_weekday(y, m)):
                out.append(month[-1])
    return out


def score_cutoff(rebalance_day: pd.Timestamp) -> pd.Timestamp:
    """Scores use prices up to the end of the month before the rebalance (May for June, November for December), as NSE announces
    the new list early in the rebalance month."""
    return pd.Timestamp(rebalance_day.year, rebalance_day.month, 1)


def rebalance(book: dict[str, int], cash: float, prices: dict[str, float], target: list[str]) -> tuple[dict[str, int], float]:
    """Sell the shares not in `target` and spend all the cash equally on the new ones, at `prices` with slippage and delivery
    charges. Shares that stay keep their quantity. Returns the new book and the cash left."""
    book = dict(book)
    for sym in [s for s in book if s not in target]:
        value = book.pop(sym) * prices[sym] * (1 - paper.SLIPPAGE)
        cash += value - technicals.charges_rupees(0, value)
    new = [s for s in target if s not in book and prices.get(s, 0) > 0]
    each = cash / len(new) if new else 0.0
    for sym in new:
        fill = prices[sym] * (1 + paper.SLIPPAGE)
        qty = int(each // fill)
        while qty > 0 and qty * fill + technicals.charges_rupees(qty * fill, 0) > each:
            qty -= 1                                   # leave room for the buy charges
        if qty > 0:
            book[sym] = qty
            cash -= qty * fill + technicals.charges_rupees(qty * fill, 0)
    return book, cash


def _period_stats(value: pd.Series, nifty: pd.Series) -> dict:
    v, n = value.dropna(), nifty.reindex(value.index).ffill().dropna()
    if len(v) < 2 or len(n) < 2:
        return {"ret": None, "nifty": None, "cagr": None, "nifty_cagr": None, "worst": None}
    years = max((v.index[-1] - v.index[0]).days / 365.25, 1 / 365.25)
    ret, nret = float(v.iat[-1] / v.iat[0] - 1), float(n.iat[-1] / n.iat[0] - 1)
    return {"ret": ret, "nifty": nret, "cagr": (1 + ret) ** (1 / years) - 1, "nifty_cagr": (1 + nret) ** (1 / years) - 1,
            "worst": float((v / v.cummax() - 1).min()), "start": v.index[0].date().isoformat(), "end": v.index[-1].date().isoformat()}


STOPPED_AFTER = 5              # trading days without a price before a held share counts as delisted (short Yahoo gaps are not)
COVERAGE_MIN = 0.95            # under 95% of a date's members priced: that period's result is unreliable


def momentum_backtest(frames: dict[str, pd.DataFrame], nifty: pd.Series, capital: float = 100_000.0, members_on=None) -> dict:
    """The 30-share portfolio rebalanced every June and December from the first day a full year of prices allows, valued daily.
    With `members_on(day) -> set`, each rebalance scores only that date's index members (no hindsight about who stayed in the
    index). A held share whose prices stop is sold at its last close once STOPPED_AFTER trading days pass without one.
    {'periods': {'2016–2022': {ret, nifty, cagr, nifty_cagr, worst, unreliable}, '2023–today': {...}}, 'passed', 'holdings',
    'value', 'coverage', 'held_ever', 'forced_sales'}."""
    from stock_research import swing
    raw = pd.DataFrame({s: df["close"] for s, df in frames.items()}).sort_index()
    closes = raw.ffill()
    last_seen = {s: raw[s].last_valid_index() for s in raw}
    pos = {d: i for i, d in enumerate(closes.index)}
    book, cash, values, coverage, held, forced = {}, capital, {}, [], set(), []
    todo = rebalance_days(closes.index)
    for day, row in closes.iterrows():
        for sym in [s for s in book if last_seen[s] is not None and pos[day] - pos[last_seen[s]] >= STOPPED_AFTER]:
            price = float(raw[sym].loc[last_seen[sym]])
            forced.append({"symbol": sym, "day": day.date().isoformat(), "price": price})
            book, cash = rebalance(book, cash, {sym: price}, [s for s in book if s != sym])
        if todo and day >= todo[0]:
            todo.pop(0)
            pool = frames
            if members_on is not None:
                names = members_on(day.date())
                pool = {s: f for s, f in frames.items() if s in names}
                priced = sum(1 for s in names if s in frames and last_seen.get(s) is not None and last_seen[s] >= day)
                coverage.append({"date": day.date().isoformat(), "members": len(names), "priced": priced})
            pool = {s: f for s, f in pool.items() if last_seen.get(s) is not None and last_seen[s] >= day}   # still trading
            scores = momentum_scores(pool, score_cutoff(day))
            if len(scores) >= MOM_TOP:
                book, cash = rebalance(book, cash, row.dropna().to_dict(), list(scores.index[:MOM_TOP]))
                held |= set(book)
        if book:
            values[day] = cash + sum(q * row[s] for s, q in book.items())
    value = pd.Series(values, index=pd.DatetimeIndex(list(values)), dtype=float)        # empty when under 30 shares could be scored
    nifty = nifty.sort_index()
    cut = pd.Timestamp(swing.SPLIT_YEAR + 1, 1, 1)
    early, late = value[value.index < cut], value[value.index >= (value.index[value.index < cut][-1] if (value.index < cut).any() else cut)]
    periods = {"2016–2022": _period_stats(early, nifty), "2023–today": _period_stats(late, nifty)}
    for name, keep in (("2016–2022", lambda d: d < "2023-01-01"), ("2023–today", lambda d: d >= "2023-01-01")):
        periods[name]["unreliable"] = any(c["members"] and c["priced"] / c["members"] < COVERAGE_MIN
                                          for c in coverage if keep(c["date"]))
    passed = all(p["ret"] is not None and p["ret"] > p["nifty"] for p in periods.values())
    return {"periods": periods, "passed": bool(passed), "holdings": len(book), "value": value, "coverage": coverage,
            "held_ever": sorted(held), "forced_sales": forced}


# ---------------------------------------------------------------- the one 10-year run, saved

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tested_stats (key TEXT PRIMARY KEY, at TEXT, stats TEXT);
CREATE TABLE IF NOT EXISTS momentum_book (symbol TEXT PRIMARY KEY, qty INTEGER, price REAL, day TEXT);
CREATE TABLE IF NOT EXISTS momentum_meta (id INTEGER PRIMARY KEY CHECK (id = 1), started TEXT, capital REAL, cash REAL,
    last_rebalance TEXT);
"""


def _connect():
    from stock_research import storage
    return storage.connect(_SCHEMA)


def _rsi2_passed(rec: dict) -> bool:
    """A positive average trade after costs in both periods, and better than the Nifty over the same days."""
    return all(p.get("mean") is not None and p.get("nifty_mean") is not None and p["mean"] > 0 and p["mean"] > p["nifty_mean"]
               for p in rec["periods"].values())


_RANKS: dict = {}                # score Series per (asof, shares scored): a lookup never rescores the same day twice


def _saved_universe() -> dict:
    from stock_research import market_data, scanner
    return market_data.load_prices_many(m["symbol"] for m in scanner.members("nifty200"))


def today_scores(frames: dict | None = None, asof=None) -> tuple[pd.Series, pd.Timestamp]:
    """Today's momentum scores over the Nifty 200's saved prices (no download), as of the newest day, scored once per day
    and set of shares: Door 1's rank and Door 3's picks read the same numbers."""
    frames = _saved_universe() if frames is None else frames
    frames = {s: (d if isinstance(d.index, pd.DatetimeIndex) else d.set_axis(pd.to_datetime(d.index))) for s, d in frames.items()
              if d is not None and not d.empty}
    if asof is None:
        newest = max((d.index.max() for d in frames.values()), default=pd.Timestamp.today().normalize())
        asof = newest + pd.Timedelta(days=1)
    key = (pd.Timestamp(asof), tuple(sorted(frames)))
    if key not in _RANKS:
        _RANKS[key] = momentum_scores(frames, pd.Timestamp(asof))
    return _RANKS[key], pd.Timestamp(asof)


def momentum_rank(symbol: str, frames: dict | None = None, asof=None) -> dict:
    """Where one share stands in today's momentum scores (Door 1): scored across the Nifty 200's saved prices (no download),
    using closes up to the newest day. Display only: never touches the paper momentum book."""
    frames = _saved_universe() if frames is None else frames
    frames = {s: d for s, d in frames.items() if d is not None and not d.empty}
    scores, asof = today_scores(frames, asof)
    out = {"rank": None, "of": len(scores), "in_top": False, "asof": pd.Timestamp(asof).date().isoformat()}
    if symbol not in frames:
        return out | {"status": "not_listed"}
    if scores.empty:
        return out | {"status": "not_scored"}
    if symbol not in scores.index:
        return out | {"status": "short_history"}
    rank = list(scores.index).index(symbol) + 1
    return out | {"status": "ranked", "rank": rank, "in_top": rank <= MOM_TOP}


def _load_universe() -> tuple[dict, pd.Series]:
    from concurrent.futures import ThreadPoolExecutor
    from stock_research import market_data, scanner
    syms = [m["symbol"] for m in scanner.members("nifty200")]
    quiet = lambda s: (lambda: market_data.update_prices(s))
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda s: _try(quiet(s)), syms + ["^NSEI"]))
    frames = {}
    for s in syms:
        df = market_data.load_prices(s)
        if df is not None and not df.empty:
            frames[s] = df.set_axis(pd.to_datetime(df.index))
    nifty = market_data.load_prices("^NSEI")
    return frames, nifty.set_axis(pd.to_datetime(nifty.index))["close"]


def _try(fn):
    try:
        return fn()
    except Exception:
        return None


OFFICIAL_GAP = 0.10            # a year more than 10 percentage points from the official index is flagged


def official_compare(value: pd.Series, official: dict[int, float]) -> list[dict]:
    """Our portfolio's calendar-year return beside the official Nifty200 Momentum 30 total return, for years both cover in full."""
    out = []
    for year, off in sorted(official.items()):
        prev = value[value.index < pd.Timestamp(year, 1, 1)]
        this = value[(value.index >= pd.Timestamp(year, 1, 1)) & (value.index < pd.Timestamp(year + 1, 1, 1))]
        start = prev.iat[-1] if len(prev) else (this.iat[0] if len(this) and this.index[0].month == 1 and this.index[0].day <= 7 else None)
        if start is None or this.empty or this.index[-1].month != 12:
            continue
        ours = float(this.iat[-1] / start - 1)
        gap = ours - off
        out.append({"year": year, "ours": ours, "official": off, "gap": gap, "flag": abs(gap) > OFFICIAL_GAP})
    return out


def _pit_universe(symbols: set[str], load=None) -> tuple[dict, list[str]]:
    """Prices of every share that was ever a member (current names); shares Yahoo cannot serve are listed, not fatal."""
    from stock_research import market_data
    if load is None:                                   # update every share's prices 6 at a time, then read them in order
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(lambda s: _try(lambda: market_data.update_prices(s)), sorted(symbols)))
        load = market_data.load_prices
    frames, missing = {}, []
    for sym in sorted(symbols):
        try:
            df = load(sym)
        except Exception:
            df = None
        if df is None or df.empty:
            missing.append(sym)
            continue
        frames[sym] = df.set_axis(pd.to_datetime(df.index))
    return frames, missing


def _official() -> dict[int, float]:
    from stock_research import members
    df = pd.read_csv(members.REF / "momentum30_official.csv")
    return {int(y): float(r) for y, r in zip(df["year"], df["total_return"])}


def _month_values(v: pd.Series) -> dict:
    return {d.date().isoformat(): float(x) for d, x in v.resample("ME").last().dropna().items()}


def run_test(frames: dict | None = None, nifty: pd.Series | None = None, pit_frames: dict | None = None, members_fn=None,
             official: dict | None = None) -> dict:
    """Both strategies on every Nifty 200 share's saved prices, once. Saved as 'rsi2', 'momentum' (today's members: biased),
    'momentum_pit' (the members of each date) and 'momentum_official' (ours beside the official index, year by year)."""
    import json
    from contextlib import closing
    from datetime import datetime
    from stock_research import members, swing
    if frames is None or nifty is None:
        frames, nifty = _load_universe()
    trades = [t for df in frames.values() for t in rsi2_trades(df)]
    rsi = swing.stats(trades, nifty) | {"worst": min((t["worst"] for t in trades), default=None),
                                         "median_days": float(np.median([t["days"] for t in trades])) if trades else None}
    rsi["passed"] = _rsi2_passed(rsi)
    mom = momentum_backtest(frames, nifty)
    mom["value"] = _month_values(mom.pop("value"))
    missing = []
    if members_fn is None:
        from stock_research import scanner
        today = {m["symbol"] for m in scanner.members("nifty200")}       # NSE's list, not just the shares whose prices loaded
        ever = today | {members.renames().get(s, s) for s in members.changes()["symbol"]}
        members_fn = lambda d: members.members_on(d, today)
        if pit_frames is None:
            extra, missing = _pit_universe(ever - set(frames))
            pit_frames = frames | extra
    pit = momentum_backtest(pit_frames if pit_frames is not None else frames, nifty, members_on=members_fn)
    pit_value = pit.pop("value")
    pit |= {"value": _month_values(pit_value), "missing": missing}
    off = {"years": official_compare(pit_value, official if official is not None else _official())}
    at = datetime.now().isoformat(timespec="seconds")
    saved = {"rsi2": rsi, "momentum": mom, "momentum_pit": pit, "momentum_official": off}
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO tested_stats VALUES (?, ?, ?)",
                         [(k, at, json.dumps(r, default=float)) for k, r in saved.items()])
    return saved


def record() -> dict:
    """The saved 10-year results, {'rsi2': {...}, 'momentum': {...}}, each with 'at'; {} before the first run."""
    import json
    from contextlib import closing
    with closing(_connect()) as conn:
        return {k: json.loads(s) | {"at": at} for k, at, s in conn.execute("SELECT key, at, stats FROM tested_stats")}


# ---------------------------------------------------------------- the momentum paper portfolio (practice, never orders)

def _closes(frames: dict[str, pd.DataFrame], now) -> pd.DataFrame:
    """Each share's finished daily closes: today's only after 3:30 pm."""
    from datetime import time
    closes = pd.DataFrame({s: df["close"] for s, df in frames.items()}).sort_index()
    cut = pd.Timestamp(now.date()) + (pd.Timedelta(days=1) if now.time() >= time(15, 30) else pd.Timedelta(0))
    return closes[closes.index < cut]


def _save(conn, book: dict[str, int], prices: dict[str, float], day: str, cash: float, keep: dict) -> None:
    conn.execute("DELETE FROM momentum_book WHERE symbol NOT IN (%s)" % ",".join("?" * len(book)), list(book))
    for s, q in book.items():
        if s not in keep:
            conn.execute("INSERT OR REPLACE INTO momentum_book VALUES (?, ?, ?, ?)", (s, q, prices[s] * (1 + paper.SLIPPAGE), day))
    conn.execute("UPDATE momentum_meta SET cash = ?, last_rebalance = ? WHERE id = 1", (cash, day))


def _book() -> tuple[dict, dict]:
    from contextlib import closing
    with closing(_connect()) as conn:
        meta = conn.execute("SELECT started, capital, cash, last_rebalance FROM momentum_meta WHERE id = 1").fetchone()
        rows = conn.execute("SELECT symbol, qty, price, day FROM momentum_book ORDER BY symbol").fetchall()
    if not meta:
        return {}, {}
    return dict(zip(("started", "capital", "cash", "last_rebalance"), meta)), {s: {"qty": q, "price": p, "day": d} for s, q, p, d in rows}


def momentum_start(frames: dict[str, pd.DataFrame], now, capital: float = MOM_CAPITAL) -> dict:
    """Buy the 30 best-scored shares equally at the last finished close. Refused if the portfolio is already running."""
    from contextlib import closing
    if _book()[0]:
        raise ValueError("The momentum portfolio is already running.")
    closes = _closes(frames, now)
    day = closes.index[-1]
    target = list(momentum_scores(frames, day + pd.Timedelta(days=1)).index[:MOM_TOP])
    prices = closes.iloc[-1].dropna().to_dict()
    book, cash = rebalance({}, capital, prices, target)
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT INTO momentum_meta VALUES (1, ?, ?, ?, ?)", (day.date().isoformat(), capital, cash, day.date().isoformat()))
        _save(conn, book, prices, day.date().isoformat(), cash, {})
    return {"started": day.date().isoformat(), "holdings": len(book)}


def _with_held(frames: dict[str, pd.DataFrame], held: dict) -> dict[str, pd.DataFrame]:
    """`frames` plus the saved prices of held shares missing from them (a share that left the Nifty 200 is still priced)."""
    from stock_research import market_data
    out = dict(frames)
    for s in held:
        if s not in out or out[s].empty:
            df = _try(lambda: market_data.load_prices(s))
            if df is not None and not df.empty:
                out[s] = df.set_axis(pd.to_datetime(df.index))
    return out


def momentum_check(frames: dict[str, pd.DataFrame], now) -> dict:
    """Rebalance once, at the close of the last trading day of June or December, when that day has passed since the last one."""
    from contextlib import closing
    meta, held = _book()
    if not meta:
        return {"rebalanced": None}
    closes = _closes(_with_held(frames, held), now)
    due = [d for d in rebalance_days(closes.index) if d.date().isoformat() > meta["last_rebalance"]]
    if not due:
        return {"rebalanced": None}
    day = due[-1]
    prices = closes.loc[:day].ffill().iloc[-1].dropna().to_dict()
    prices = {s: h["price"] for s, h in held.items()} | prices          # no saved price at all: its buy price, so it can still be sold
    target = list(momentum_scores(frames, score_cutoff(day)).index[:MOM_TOP])
    book, cash = rebalance({s: h["qty"] for s, h in held.items()}, meta["cash"], prices, target)
    with closing(_connect()) as conn, conn:
        _save(conn, book, prices, day.date().isoformat(), cash, held)
    return {"rebalanced": day.date().isoformat()}


def momentum_status(frames: dict[str, pd.DataFrame], nifty: pd.Series) -> dict:
    """{'started', 'holdings': [{symbol, qty, price, day, last, gain}], 'cash', 'value', 'ret', 'nifty_ret', 'next_rebalance'};
    {} before the start."""
    meta, held = _book()
    if not meta:
        return {}
    priced = _with_held(frames, held)
    last = {s: float(priced[s]["close"].dropna().iat[-1]) for s in held if s in priced and len(priced[s])}
    rows = [{"symbol": s, **h, "last": last.get(s, h["price"]), "gain": last.get(s, h["price"]) / h["price"] - 1} for s, h in held.items()]
    value = meta["cash"] + sum(r["qty"] * r["last"] for r in rows)
    n = nifty.sort_index()
    n0 = n.asof(pd.Timestamp(meta["started"]))
    ends = [df.index[-1] for df in frames.values() if len(df)]
    end = max(ends) if ends else pd.Timestamp(meta["started"])
    nxt = next(d for d in (_last_weekday(y, m) for y in (end.year, end.year + 1) for m in (6, 12)) if d > end)
    return {"started": meta["started"], "holdings": rows, "cash": meta["cash"], "value": value, "ret": value / meta["capital"] - 1,
            "nifty_ret": float(n.iat[-1] / n0 - 1) if pd.notna(n0) and len(n) else None, "next_rebalance": nxt.date().isoformat()}
