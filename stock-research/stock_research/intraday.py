"""Intraday strategies for the daily practice plan: each plan is fixed before the open (from the previous day's prices; some
name a rule on the first 15 minutes or the day's VWAP instead of a number), then replayed on the day's 1-minute bars to see
whether it bought, and whether the stop, the target or the 3:15 pm exit came first. Practice only; never places orders.

Rules (target 2 x risk, risk 0.5% of the practice account, at most all of it in one trade, 0.05% slippage each way):
  orb   : after 9:30, buy when the price goes above the 9:15-9:30 high; stop the 9:15-9:30 low
  pdh   : buy when the price goes above yesterday's high; stop the higher of yesterday's low and entry - half a daily ATR
  vwap  : after 10:00, on a rising VWAP, a minute that dips to VWAP and closes above it: buy at that close; stop that minute's low
  gap   : opens 0.5%+ above yesterday's close and holds above it until 9:30: buy above the 9:15-9:30 high; stop its low
  nr7   : only after a narrow day (narrowest of 7, or inside the day before): buy above yesterday's high; stop the higher of
          yesterday's low and entry - 1%
  pivot : a minute that dips to support S1 (within 0.2%) and closes above it: buy at that close; stop S1 - a quarter daily ATR
Every stop is at least 0.5% below the entry. A minute touching both the stop and the target counts as the stop; exits are checked from the minute after the entry.
"""

import json
import math
from contextlib import closing
from datetime import date

import numpy as np
import pandas as pd

from stock_research import config, storage, technicals

SLIPPAGE, RISK, MAX_SHARE, RR = 0.0005, 0.005, 1.0, 2.0     # paper money: a trade may use the whole account, not more
MIN_STOP = 0.005                 # stop at least 0.5% below the entry: tighter, and charges plus slippage eat over half the risk
EXIT, ORB_END, VWAP_FROM = "15:15", "09:30", "10:00"
STRATEGIES = ("orb", "pdh", "vwap", "gap", "nr7", "pivot")
NAMES = {"orb": "Opening range breakout", "pdh": "Yesterday's high breakout", "vwap": "VWAP pullback", "gap": "Gap-and-go",
         "nr7": "NR7 breakout", "pivot": "Pivot bounce (S1)"}
RULES = {
    "orb": "After 9:30, buy when the price goes above the 9:15-9:30 high. Stop at the 9:15-9:30 low.",
    "pdh": "Buy when the price goes above yesterday's high. Stop at yesterday's low or half a day's usual move below, whichever is closer.",
    "vwap": "After 10:00, while VWAP (the day's average traded price) is rising, buy a dip to VWAP that closes back above it. Stop at that dip's low.",
    "gap": "If it opens 0.5% or more above yesterday's close and stays above it till 9:30, buy above the 9:15-9:30 high. Stop at its low.",
    "nr7": "Only after a very quiet day: buy when the price goes above yesterday's high. Stop at yesterday's low, at most 1% below.",
    "pivot": "Buy a dip to support S1 (from yesterday's high, low and close) that closes back above it. Stop a quarter of a day's usual move below S1.",
}
VOL_BARS, TREND_EMA, LEVEL_MIN_R = 20, 50, 1.0     # course ideas, fixed before the test (Plan 14)
SHORTS = ("orb_s", "pdl_s", "vwap_s", "gap_s", "nr7_s", "pivot_s")    # mirror images, sold first and bought back the same day
NAMES |= {"orb_s": "Opening range breakdown (short)", "pdl_s": "Yesterday's low breakdown (short)",
          "vwap_s": "VWAP rejection (short)", "gap_s": "Gap-down-and-go (short)", "nr7_s": "NR7 breakdown (short)",
          "pivot_s": "Pivot rejection (R1, short)"}
RULES |= {
    "orb_s": "After 9:30, sell short when the price goes below the 9:15-9:30 low. Stop at the 9:15-9:30 high.",
    "pdl_s": "Sell short when the price goes below yesterday's low. Stop at yesterday's high or half a day's usual move above, whichever is closer.",
    "vwap_s": "After 10:00, while VWAP is falling, sell short a pop to VWAP that closes back below it. Stop at that pop's high.",
    "gap_s": "If it opens 0.5% or more below yesterday's close and stays below it till 9:30, sell short below the 9:15-9:30 low. Stop at its high.",
    "nr7_s": "Only after a very quiet day: sell short when the price goes below yesterday's low. Stop at yesterday's high, at most 1% above.",
    "pivot_s": "Sell short a pop to resistance R1 (from yesterday's high, low and close) that closes back below it. Stop a quarter of a day's usual move above R1.",
}
_BREAKOUTS = ("orb", "gap", "above", "orb_low", "gap_down", "below")      # entry minute's stop can come after the entry: stop first
_SCHEMA = "CREATE TABLE IF NOT EXISTS intraday_bars (symbol TEXT, day TEXT, interval TEXT, data TEXT, PRIMARY KEY (symbol, day))"


def _atr(daily: pd.DataFrame, n: int = 14) -> float:
    prev = daily["close"].shift(1)
    tr = pd.concat([daily["high"] - daily["low"], (daily["high"] - prev).abs(), (daily["low"] - prev).abs()], axis=1).max(axis=1)
    return float(tr.tail(n).mean())


def plans(symbol: str, daily: pd.DataFrame, capital: float, shorts: bool = False, rr: float = RR) -> list[dict]:
    """One plan per strategy for the next session, from daily bars up to the last close; with shorts, the six mirror shorts too."""
    last, atr = daily.iloc[-1], _atr(daily)
    h, lo, c = float(last["high"]), float(last["low"]), float(last["close"])
    rng = daily["high"] - daily["low"]
    narrow = bool(rng.iloc[-1] < rng.iloc[-7:-1].min()) or bool(h < daily["high"].iloc[-2] and lo > daily["low"].iloc[-2])
    pp = (h + lo + c) / 3
    s1 = 2 * pp - h
    base = {"symbol": symbol, "capital": capital, "risk": RISK, "atr": atr, "prev_close": c, "side": "long", "rr": rr}
    out = [base | {"strategy": "orb", "kind": "orb", "not_before": ORB_END},
           base | {"strategy": "pdh", "kind": "above", "level": h, "stop": round(max(lo, h - 0.5 * atr), 2), "not_before": "09:15"},
           base | {"strategy": "vwap", "kind": "vwap", "not_before": VWAP_FROM},
           base | {"strategy": "gap", "kind": "gap", "not_before": ORB_END},
           base | {"strategy": "nr7", "kind": "above", "level": h, "stop": round(max(lo, h * 0.99), 2), "not_before": "09:15",
                   "no_setup": not narrow},
           base | {"strategy": "pivot", "kind": "touch", "level": round(s1, 2), "stop": round(s1 - 0.25 * atr, 2), "not_before": "09:15"}]
    if shorts:
        r1, sb = 2 * pp - lo, base | {"side": "short"}
        out += [sb | {"strategy": "orb_s", "kind": "orb_low", "not_before": ORB_END},
                sb | {"strategy": "pdl_s", "kind": "below", "level": lo, "stop": round(min(h, lo + 0.5 * atr), 2), "not_before": "09:15"},
                sb | {"strategy": "vwap_s", "kind": "vwap_down", "not_before": VWAP_FROM},
                sb | {"strategy": "gap_s", "kind": "gap_down", "not_before": ORB_END},
                sb | {"strategy": "nr7_s", "kind": "below", "level": lo, "stop": round(min(h, lo * 1.01), 2), "not_before": "09:15",
                      "no_setup": not narrow},
                sb | {"strategy": "pivot_s", "kind": "touch_down", "level": round(r1, 2), "stop": round(r1 + 0.25 * atr, 2),
                      "not_before": "09:15"}]
    for p in out:
        p.setdefault("no_setup", False)
        if p.get("level") is not None:                  # a fixed entry: show its numbers before the open
            risk = abs(p["level"] - p["stop"])
            sign = 1 if p["side"] == "long" else -1
            p["target"] = round(p["level"] + sign * p["rr"] * risk, 2) if risk > 0 else None
            p["qty"] = _qty(p["level"], risk, capital)
    return out


def _qty(entry: float, risk: float, capital: float) -> int:
    if risk <= 0:
        return 0
    return min(math.floor(RISK * capital / risk), math.floor(MAX_SHARE * capital / entry))


def vwap(bars: pd.DataFrame) -> pd.Series:
    typical = (bars["high"] + bars["low"] + bars["close"]) / 3
    vol = bars["volume"].replace(0, np.nan).fillna(1.0)
    return (typical * vol).cumsum() / vol.cumsum()


def costs(buy_value: float, sell_value: float) -> float:
    """Rupees of intraday charges: brokerage (0.1%, ₹5-20 an order), STT 0.025% on the sale, stamp duty 0.003% on the buy,
    exchange, SEBI and IPFT charges on both sides, and 18% GST on brokerage and exchange charges."""
    out = 0.0
    for v, sell in ((buy_value, False), (sell_value, True)):
        if v <= 0:
            continue
        brok = min(max(v * technicals.BROKERAGE_PCT, technicals.BROKERAGE_MIN), technicals.BROKERAGE_MAX)
        exch = v * (technicals.EXCHANGE_TXN + technicals.SEBI_FEE + technicals.IPFT)
        out += brok + exch + technicals.GST * (brok + exch) + (v * technicals.STT_INTRADAY_SELL if sell else v * technicals.STAMP_DUTY_INTRADAY)
    return out


def _entry(plan: dict, b: pd.DataFrame, prev_close: float, ok=None, allow=None) -> tuple | None:
    """(bar position, entry price before slippage, stop) of the first entry, or None. `ok` (one bool per bar) limits the bars
    an entry may happen on (the volume filter)."""
    t = b.index.strftime("%H:%M")
    t = np.where(t < EXIT, t, "")                         # no entry at or after 3:15: those minutes never match a start time
    at_close = ok is not None          # volume is known only when the bar closes: a confirmed breakout fills at that close
    if at_close:
        t = np.where(np.asarray(ok, dtype=bool), t, "")
    if allow is not None:              # the rules search's entry limits (a time limit, the Nifty's direction)
        t = np.where(allow, t, "")
    k = plan["kind"]
    bar_o, bar_h, bar_l, bar_c = (b[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close"))   # read once, not per bar

    def up(i, lv):                     # (crossed, fill before slippage) for a break above lv on bar i
        if at_close:
            c = float(bar_c[i])
            return c > lv, c
        return bar_h[i] >= lv, max(float(bar_o[i]), lv)

    def down(i, lv):
        if at_close:
            c = float(bar_c[i])
            return c < lv, c
        return bar_l[i] <= lv, min(float(bar_o[i]), lv)
    if k in ("orb_low", "gap_down"):
        tt = b.index.strftime("%H:%M")
        end = plan.get("not_before", ORB_END)             # 09:30 for today's plans; 09:45 for the rules search's orb30
        first = b[(tt >= "09:15") & (tt < end)]
        if first.empty:
            return None
        hi, lo = float(first["high"].max()), float(first["low"].min())
        if k == "gap_down" and not (first["open"].iloc[0] <= prev_close * 0.995 and hi <= prev_close):
            return None
        for i in np.flatnonzero(t >= end):
            hit, px = down(i, lo)
            if hit:
                return i, px, hi
        return None
    if k == "below":
        if plan.get("no_setup"):
            return None
        for i in np.flatnonzero(t >= plan["not_before"]):
            hit, px = down(i, plan["level"])
            if hit:
                return i, px, plan["stop"]
        return None
    if k == "touch_down":
        lv = plan["level"]
        for i in np.flatnonzero(t >= plan["not_before"]):
            if bar_h[i] >= lv * 0.998 and bar_c[i] < lv:
                return i, float(bar_c[i]), plan["stop"]
        return None
    if k == "vwap_down":
        vw = vwap(b).to_numpy(dtype=float)
        for i in np.flatnonzero(t >= VWAP_FROM):
            back = max(0, i - 15)
            c = float(bar_c[i])
            if vw[i] < vw[back] and bar_h[i] >= vw[i] > c:
                return i, c, max(float(bar_h[i]), c * 1.002)
        return None
    if k in ("orb", "gap"):
        tt = b.index.strftime("%H:%M")                    # the opening range uses every bar, whatever the filter
        end = plan.get("not_before", ORB_END)
        first = b[(tt >= "09:15") & (tt < end)]
        if first.empty:
            return None
        hi, lo = float(first["high"].max()), float(first["low"].min())
        if k == "gap" and not (first["open"].iloc[0] >= prev_close * 1.005 and lo >= prev_close):
            return None
        for i in np.flatnonzero(t >= end):
            hit, px = up(i, hi)
            if hit:
                return i, px, lo
        return None
    if k == "above":
        if plan.get("no_setup"):
            return None
        for i in np.flatnonzero(t >= plan["not_before"]):
            hit, px = up(i, plan["level"])
            if hit:
                return i, px, plan["stop"]
        return None
    if k == "touch":
        lv = plan["level"]
        for i in np.flatnonzero(t >= plan["not_before"]):
            if bar_l[i] <= lv * 1.002 and bar_c[i] > lv:
                return i, float(bar_c[i]), plan["stop"]
        return None
    if k == "vwap":
        vw = vwap(b).to_numpy(dtype=float)
        for i in np.flatnonzero(t >= VWAP_FROM):
            back = max(0, i - 15)
            c = float(bar_c[i])
            if vw[i] > vw[back] and bar_l[i] <= vw[i] < c:
                return i, c, min(float(bar_l[i]), c * 0.998)
        return None
    return None


def _allow(b: pd.DataFrame, tweak: dict | None):
    """The entry mask a tweak asks for (no entry at or after last_entry, and only where `ok`), or None for no limit."""
    if not tweak or (tweak.get("last_entry") is None and tweak.get("ok") is None):
        return None
    allow = np.ones(len(b), dtype=bool)
    if tweak.get("last_entry") is not None:
        allow &= b.index.strftime("%H:%M") < tweak["last_entry"]
    if tweak.get("ok") is not None:
        allow &= np.asarray(tweak["ok"], dtype=bool)
    return allow


def replay(plan: dict, bars: pd.DataFrame, prev_close: float, vol_ok=None, skip_levels=None, tweak: dict | None = None) -> dict:
    """What the plan did on the day: status no_data / not_triggered / open (the day is not over in the bars) / target / stop /
    time, with entry and exit times and prices, quantity, costs, profit, R (profit / planned risk) and kept_plan."""
    blank = {"status": "no_data", "entry_time": None, "entry": None, "stop": plan.get("stop"), "target": plan.get("target"),
             "qty": 0, "exit_time": None, "exit": None, "costs": 0.0, "pnl": 0.0, "r": None, "kept_plan": None,
             "interval": getattr(bars, "attrs", {}).get("interval")}
    if bars is None or bars.empty:
        return blank
    b = bars.sort_index()
    bar_o, bar_h, bar_l, bar_c = (b[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close"))   # read once, not per bar
    tweak = tweak or {}
    found = _entry(plan, b, prev_close, vol_ok, _allow(b, tweak))
    t = b.index.strftime("%H:%M")
    blank |= {"last": float(bar_c[-1]), "last_time": t[-1]}               # the latest price seen, for the page
    if found is None:
        return blank | {"status": "not_triggered" if t[-1] >= EXIT else "waiting"}
    i, raw, stop = found
    if plan.get("side", "long") == "short":
        return _replay_short(plan, b, t, i, raw, stop, blank, skip_levels, vol_ok is not None, tweak)
    stop = min(stop, raw * (1 - MIN_STOP))
    entry = raw * (1 + SLIPPAGE)
    risk = entry - stop
    qty = _qty(entry, risk, plan["capital"])
    if risk <= 0 or qty <= 0:
        return blank | {"status": "not_triggered"}
    if skip_levels is not None and level_skip(entry, risk, "long", skip_levels):
        return blank | {"status": "skipped_level"}
    target = entry + tweak.get("rr", RR) * risk
    res = blank | {"status": "open", "entry_time": t[i], "entry": entry, "stop": stop, "target": target, "qty": qty}
    first = i if plan["kind"] in _BREAKOUTS and vol_ok is None else i + 1  # a breakout minute's low may come after the entry
    live = stop                                          # the breakeven tweak raises it to the entry once +1R is reached
    for j in range(first, len(b)):
        if t[j] >= EXIT:
            ex, why = float(bar_o[j]) * (1 - SLIPPAGE), "time"
        elif bar_l[j] <= live:
            ex, why = (live if j == i else min(live, float(bar_o[j]))) * (1 - SLIPPAGE), "stop"
        elif j > i and bar_h[j] >= target:
            ex, why = max(target, float(bar_o[j])), "target"
        else:
            if tweak.get("breakeven") and bar_h[j] >= entry + risk:
                live = max(live, entry)                  # from the next bar: inside this bar the order is unknown
            continue
        c = costs(qty * entry, qty * ex)
        pnl = qty * (ex - entry) - c
        r = pnl / (qty * risk)
        return res | {"status": why, "exit_time": t[j], "exit": ex, "costs": c, "pnl": pnl, "r": r, "r_gross": (pnl + c) / (qty * risk),
                    "kept_plan": why != "stop" or ex >= stop * (1 - SLIPPAGE) - 1e-9}   # sold at its stop or better
    return res


def _replay_short(plan, b, t, i, raw, stop, blank, skip_levels, at_close=False, tweak=None) -> dict:
    """The short side: sold at the entry, bought back at the stop (above), the target (2R below) or 15:15; slippage against the
    trade both ways; STT on the sale, which for a short is the entry."""
    bar_o, bar_h, bar_l, bar_c = (b[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close"))   # read once, not per bar
    stop = max(stop, raw * (1 + MIN_STOP))
    entry = raw * (1 - SLIPPAGE)
    risk = stop - entry
    qty = _qty(entry, risk, plan["capital"])
    if risk <= 0 or qty <= 0:
        return blank | {"status": "not_triggered"}
    if skip_levels is not None and level_skip(entry, risk, "short", skip_levels):
        return blank | {"status": "skipped_level"}
    tweak = tweak or {}
    target = entry - tweak.get("rr", RR) * risk
    res = blank | {"status": "open", "entry_time": t[i], "entry": entry, "stop": stop, "target": target, "qty": qty}
    first = i if plan["kind"] in _BREAKOUTS and not at_close else i + 1     # filled at a close: the bar is over
    live = stop
    for j in range(first, len(b)):
        if t[j] >= EXIT:
            ex, why = float(bar_o[j]) * (1 + SLIPPAGE), "time"
        elif bar_h[j] >= live:
            ex, why = (live if j == i else max(live, float(bar_o[j]))) * (1 + SLIPPAGE), "stop"
        elif j > i and bar_l[j] <= target:
            ex, why = min(target, float(bar_o[j])), "target"
        else:
            if tweak.get("breakeven") and bar_l[j] <= entry - risk:
                live = min(live, entry)
            continue
        c = costs(qty * ex, qty * entry)
        pnl = qty * (entry - ex) - c
        return res | {"status": why, "exit_time": t[j], "exit": ex, "costs": c, "pnl": pnl, "r": pnl / (qty * risk),
                      "r_gross": (pnl + c) / (qty * risk),
                      "kept_plan": why != "stop" or ex <= stop * (1 + SLIPPAGE) + 1e-9}       # bought back at its stop or better
    return res


def volume_ok(bars: pd.DataFrame, history: pd.DataFrame | None = None):
    """Per bar of `bars`: its volume is above the mean of the VOL_BARS bars before it (yesterday's bars first). Needs at least
    5 earlier bars and an average above zero, so a day without volume never trades."""
    v = bars["volume"].astype(float)
    if history is not None and len(history):
        v = pd.concat([history["volume"].astype(float), v])
    avg = v.shift(1).rolling(VOL_BARS, min_periods=5).mean()
    ok = (v > avg) & (avg > 0)
    return ok.to_numpy()[-len(bars):]


def trend(share_daily: pd.DataFrame, nifty_close: pd.Series) -> str:
    """'up' when the share's last close and the Nifty's are both above their own TREND_EMA-day EMA, 'down' when both are
    below, else 'mixed' (including missing data)."""
    def side(c):
        c = c.dropna()
        if len(c) < TREND_EMA:
            return None
        ema = c.ewm(span=TREND_EMA, adjust=False).mean().iat[-1]
        return "up" if c.iat[-1] > ema else "down" if c.iat[-1] < ema else None
    a, b_ = side(share_daily["close"]), side(nifty_close)
    return a if a is not None and a == b_ else "mixed"


def levels(daily: pd.DataFrame) -> list[float]:
    """Yesterday's high and low and the classic pivots P, R1, S1, R2, S2 from it."""
    last = daily.iloc[-1]
    h, lo, c = float(last["high"]), float(last["low"]), float(last["close"])
    pp = (h + lo + c) / 3
    return [h, lo, pp, 2 * pp - lo, 2 * pp - h, pp + (h - lo), pp - (h - lo)]


def level_skip(entry: float, risk: float, side: str, lv) -> bool:
    """True when a known level sits between the entry and 1R in the trade's direction: the reward cannot reach 1:1 before it."""
    lo, hi = (entry, entry + LEVEL_MIN_R * risk) if side == "long" else (entry - LEVEL_MIN_R * risk, entry)
    return any(lo < x < hi for x in lv)


def _yahoo(symbol: str, day: date, interval: str) -> pd.DataFrame:
    import yfinance as yf
    d = yf.Ticker(config.yahoo_ticker(symbol)).history(interval=interval, start=day.isoformat(), end=(pd.Timestamp(day) + pd.Timedelta(days=1)).date().isoformat())
    if d.empty:
        return d
    d.index = d.index.tz_convert("Asia/Kolkata").tz_localize(None)
    return d.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]


def bars(symbol: str, day: date, get=None) -> pd.DataFrame:
    """The day's 1-minute bars (5-minute when Yahoo no longer has 1-minute ones), saved once the day is complete so a replay
    is always the same. attrs['interval'] says which."""
    with closing(storage.connect(_SCHEMA)) as conn:
        row = conn.execute("SELECT interval, data FROM intraday_bars WHERE symbol = ? AND day = ?", (symbol, day.isoformat())).fetchone()
    if row:
        from io import StringIO
        df = pd.read_json(StringIO(row[1]), orient="split")
        df.attrs["interval"] = row[0]
        return df
    get = get or _yahoo
    for interval in ("1m", "5m"):
        try:
            df = get(symbol, day, interval)
        except Exception:
            df = pd.DataFrame()
        if df is not None and not df.empty:
            df.attrs["interval"] = interval
            if df.index.max().strftime("%H:%M") >= "15:25":      # the whole day: keep it, Yahoo drops 1-minute bars after a week
                with closing(storage.connect(_SCHEMA)) as conn, conn:
                    conn.execute("INSERT OR REPLACE INTO intraday_bars VALUES (?, ?, ?, ?)",
                                 (symbol, day.isoformat(), interval, df.to_json(orient="split", date_format="iso")))
            return df
    return pd.DataFrame()


# ---- our own 5-minute history: Yahoo keeps only 60 days, so every complete day is saved and the tests read all of it

_SCHEMA_5M = "CREATE TABLE IF NOT EXISTS bars_5m (symbol TEXT, day TEXT, data TEXT, PRIMARY KEY (symbol, day))"


def yahoo_5m(symbol: str) -> pd.DataFrame:
    """Yahoo's last 60 days of 5-minute bars, in Indian time."""
    import yfinance as yf
    d = yf.Ticker(config.yahoo_ticker(symbol)).history(interval="5m", period="60d")
    if d.empty:
        return d
    d.index = d.index.tz_convert("Asia/Kolkata").tz_localize(None)
    return d.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]


def save_5m(symbol: str, get=None) -> int:
    """Save every complete day (last bar at 15:25 or later) not saved yet; returns the number of days added."""
    df = (get or yahoo_5m)(symbol)
    if df is None or df.empty:
        return 0
    with closing(storage.connect(_SCHEMA_5M)) as conn, conn:
        have = {r[0] for r in conn.execute("SELECT day FROM bars_5m WHERE symbol = ?", (symbol,))}
        added = 0
        for day, d in df.sort_index().groupby(df.sort_index().index.date):
            if day.isoformat() in have or d.index.max().strftime("%H:%M") < "15:25":
                continue
            conn.execute("INSERT INTO bars_5m VALUES (?, ?, ?)", (symbol, day.isoformat(), d.to_json(orient="split", date_format="iso")))
            added += 1
    return added


def load_5m(symbol: str) -> pd.DataFrame:
    """Every saved 5-minute day of the share, oldest first."""
    from stock_research import history
    with closing(storage.connect(_SCHEMA_5M)) as conn:
        rows = conn.execute("SELECT day, data FROM bars_5m WHERE symbol = ? ORDER BY day", (symbol,)).fetchall()
    own = {d for d, _ in rows}
    rows = sorted(rows + [(d, t) for d, t in history.rows(symbol) if d not in own])      # the app's own day wins
    if not rows:
        return pd.DataFrame()
    cols, index, data = None, [], []
    for _, text in rows:                                # decode the stored days directly: much faster than pd.read_json per day
        d = json.loads(text)
        cols = cols or d["columns"]
        index += d["index"]
        data += d["data"]
    df = pd.DataFrame(data, columns=cols, index=pd.to_datetime(index)).apply(pd.to_numeric)
    return df.sort_index()


def history_5m(symbol: str, get=None) -> pd.DataFrame:
    """Save what Yahoo has now, then return everything saved (the saved copy even when Yahoo fails)."""
    try:
        save_5m(symbol, get)
    except Exception:
        pass
    return load_5m(symbol)


ADR_MIN, ADR_MAX = 0.015, 0.04          # average day's range as a share of price: enough to reach a target, not wild


PICK_RULES = ("range", "setup", "turnover", "sector")


def pick(frames: dict[str, pd.DataFrame], sectors: dict[str, str], n: int = 3, now=None, off: str | None = None) -> list[str]:
    """The n shares best suited to a same-day trade, from daily bars up to the last finished session: average daily range
    1.5-4% of the price, a setup forming (a narrow NR7/inside day, or a close in the top quarter of the day's range) first,
    then the most rupees traded a day; at most one per sector. `off` switches one of those rules off, for the picker test."""
    from stock_research import swing_setups
    if off is not None and off not in PICK_RULES:
        raise ValueError(f"unknown rule {off!r}")
    rows = []
    for sym, d in swing_setups.finished(frames, now).items():
        last = d.tail(20)
        if len(last) < 20:
            continue
        adr = float(((last["high"] - last["low"]) / last["close"]).mean())
        if off != "range" and not ADR_MIN <= adr <= ADR_MAX:
            continue
        rng = d["high"] - d["low"]
        top = d.iloc[-1]
        narrow = bool(rng.iloc[-1] < rng.iloc[-7:-1].min()) or bool(top["high"] < d["high"].iloc[-2] and top["low"] > d["low"].iloc[-2])
        near_high = (top["close"] - top["low"]) >= 0.75 * (top["high"] - top["low"]) if top["high"] > top["low"] else False
        rows.append((off != "setup" and not (narrow or near_high),
                     0.0 if off == "turnover" else -float((last["close"] * last["volume"]).mean()), sym))
    out, seen = [], set()
    for _, _, sym in sorted(rows):
        sector = sym if off == "sector" else sectors.get(sym) or sym
        if sector not in seen:
            seen.add(sector)
            out.append(sym)
        if len(out) == n:
            break
    return out
