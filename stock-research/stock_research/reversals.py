"""Reversal strategies (Bollinger, RSI, hammer/shooting star) and same-sector pair trades on 5-minute bars, for the rules search
(Plan 18). Rules fixed before any test; indicators use bars up to the signal bar only; entries on the next bar. Research only:
the app never places orders."""

import numpy as np
import pandas as pd

from stock_research import intraday as it

BB_N, BB_K, BB_FROM = 20, 2.0, "09:45"
RSI_N, RSI_LOW, RSI_HIGH, RSI_STOP_BARS = 14, 30.0, 70.0, 5
WICK, OTHER, LOW_BARS, VOL_BARS = 2.0, 0.5, 6, 20
RR = 2.0


def simulate(b: pd.DataFrame, side: str, i: int, entry_raw: float, stop: float, capital: float, target=None,
             exit_at=None) -> dict:
    """A trade entered on bar i at entry_raw (before slippage): out at the stop (first, as the replay does), the target, the
    close of a bar where exit_at is True, or 15:15's open. Same charges, slippage and sizing as intraday.replay."""
    t = b.index.strftime("%H:%M")
    o, h, lo, c = (b[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    long = side == "long"
    sign = 1 if long else -1
    stop = min(stop, entry_raw * (1 - it.MIN_STOP)) if long else max(stop, entry_raw * (1 + it.MIN_STOP))  # as replay does
    entry = entry_raw * (1 + sign * it.SLIPPAGE)
    risk = (entry - stop) * sign
    qty = it._qty(entry, risk, capital)
    res = {"side": side, "status": "not_triggered", "entry_time": t[i], "entry": entry, "stop": stop, "target": target,
           "qty": qty, "exit_time": None, "exit": None, "costs": 0.0, "pnl": 0.0, "r": None, "r_gross": None}
    if risk <= 0 or qty <= 0 or t[i] >= it.EXIT:
        return res
    for j in range(i, len(b)):
        if t[j] >= it.EXIT:
            ex, why = o[j], "time"
        elif (lo[j] <= stop) if long else (h[j] >= stop):
            ex, why = (stop if j == i else (min(stop, o[j]) if long else max(stop, o[j]))), "stop"
        elif target is not None and ((h[j] >= target) if long else (lo[j] <= target)):
            res |= {"status": "target", "exit_time": t[j]}
            ex = max(target, o[j]) if long else min(target, o[j])
            return _close(res, ex, qty, entry, risk, long, slip=False)
        elif exit_at is not None and exit_at[j]:
            ex, why = c[j], "rule_exit"
        else:
            continue
        res |= {"status": why, "exit_time": t[j]}
        return _close(res, ex, qty, entry, risk, long)
    return res | {"status": "open"}


def _close(res, ex_raw, qty, entry, risk, long, slip=True) -> dict:
    ex = ex_raw * (1 - it.SLIPPAGE if long else 1 + it.SLIPPAGE) if slip else ex_raw
    c = it.costs(qty * entry, qty * ex) if long else it.costs(qty * ex, qty * entry)
    pnl = qty * ((ex - entry) if long else (entry - ex)) - c
    return res | {"exit": ex, "costs": c, "pnl": pnl, "r": pnl / (qty * risk), "r_gross": (pnl + c) / (qty * risk)}


def _joined(bars: pd.DataFrame, prev: pd.DataFrame | None) -> tuple[pd.DataFrame, int]:
    """Earlier days' bars then today's, and where today starts: indicators warm up on the earlier days."""
    if prev is None or prev.empty:
        return bars, 0
    return pd.concat([prev, bars]), len(prev)


def _first(today_idx, signal, allowed_from: str, t) -> int | None:
    """The first today-bar s with a signal whose next bar (the entry) is at or after allowed_from and before 15:15."""
    for s in np.flatnonzero(signal):
        if s < today_idx or s + 1 >= len(t):
            continue
        if allowed_from <= t[s + 1] < it.EXIT:
            return s
    return None


def boll(bars: pd.DataFrame, prev: pd.DataFrame | None, capital: float) -> list[dict]:
    """Buy when a bar closes back inside the lower band after a close below it (short: the upper band); stop at the extreme of
    the move outside; out at the middle band, the stop or 15:15. No entries before 09:45."""
    full, start = _joined(bars, prev)
    c = full["close"].to_numpy(dtype=float)
    mid = full["close"].rolling(BB_N, min_periods=BB_N).mean().to_numpy()
    sd = full["close"].rolling(BB_N, min_periods=BB_N).std(ddof=0).to_numpy()
    up, dn = mid + BB_K * sd, mid - BB_K * sd
    t = full.index.strftime("%H:%M")
    h, lo = full["high"].to_numpy(dtype=float), full["low"].to_numpy(dtype=float)
    out = []
    with np.errstate(invalid="ignore"):
        back_in_low = np.r_[False, (c[:-1] < dn[:-1]) & (c[1:] >= dn[1:])]
        back_in_high = np.r_[False, (c[:-1] > up[:-1]) & (c[1:] <= up[1:])]
    for side, sig in (("long", back_in_low), ("short", back_in_high)):
        s = _first(start, sig, BB_FROM, t)
        if s is None:
            continue
        k = s - 1
        outside = (lambda j: c[j] < dn[j]) if side == "long" else (lambda j: c[j] > up[j])
        while k - 1 >= start and outside(k - 1):
            k -= 1
        stop = float(lo[k:s + 1].min()) if side == "long" else float(h[k:s + 1].max())
        with np.errstate(invalid="ignore"):
            exit_at = (c >= mid) if side == "long" else (c <= mid)
        tr = simulate(full, side, s + 1, float(full["open"].iloc[s + 1]), stop, capital, exit_at=exit_at)
        out.append(tr | {"strategy": "boll"})
    return out


def _rsi(close: pd.Series, n: int = RSI_N) -> np.ndarray:
    d = close.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    rs = gain / loss
    return (100 - 100 / (1 + rs)).where(loss > 0, 100.0).where(loss.notna()).to_numpy()   # NaN while warming up


def rsi(bars: pd.DataFrame, prev: pd.DataFrame | None, capital: float) -> list[dict]:
    """Buy when RSI(14) climbs back above 30 (short: drops back below 70); stop at the last 5 bars' extreme; out at 2R, the
    stop or 15:15."""
    full, start = _joined(bars, prev)
    r = _rsi(full["close"])
    t = full.index.strftime("%H:%M")
    h, lo = full["high"].to_numpy(dtype=float), full["low"].to_numpy(dtype=float)
    out = []
    with np.errstate(invalid="ignore"):
        up_cross = np.r_[False, (r[:-1] < RSI_LOW) & (r[1:] >= RSI_LOW)]
        dn_cross = np.r_[False, (r[:-1] > RSI_HIGH) & (r[1:] <= RSI_HIGH)]
    for side, sig in (("long", up_cross), ("short", dn_cross)):
        s = _first(start, sig, "09:15", t)
        if s is None:
            continue
        w = slice(max(0, s - RSI_STOP_BARS + 1), s + 1)
        stop = float(lo[w].min()) if side == "long" else float(h[w].max())
        tr = _with_target(full, side, s + 1, float(full["open"].iloc[s + 1]), stop, capital)
        out.append(tr | {"strategy": "rsi"})
    return out


def _with_target(b, side, i, raw, stop, capital) -> dict:
    sign = 1 if side == "long" else -1
    stop = min(stop, raw * (1 - it.MIN_STOP)) if sign > 0 else max(stop, raw * (1 + it.MIN_STOP))
    entry = raw * (1 + sign * it.SLIPPAGE)
    return simulate(b, side, i, raw, stop, capital, target=entry + RR * (entry - stop))     # below the entry for a short


def candle(bars: pd.DataFrame, prev: pd.DataFrame | None, capital: float) -> list[dict]:
    """Hammer (buy): lower wick at least 2x the body, upper wick at most half the body, the lowest low of the last 6 bars, volume
    above its 20-bar average; bought when the next bar breaks its high. Shooting star (short) is the mirror image. Stop at the
    candle's other end; out at 2R, the stop or 15:15."""
    full, start = _joined(bars, prev)
    o, h, lo, c, v = (full[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close", "volume"))
    t = full.index.strftime("%H:%M")
    body = np.abs(c - o)
    top, bot = np.maximum(o, c), np.minimum(o, c)
    upper, lower = h - top, bot - lo
    avg_v = full["volume"].rolling(VOL_BARS, min_periods=VOL_BARS).mean().shift(1).to_numpy()
    low6 = full["low"].rolling(LOW_BARS, min_periods=LOW_BARS).min().to_numpy()
    high6 = full["high"].rolling(LOW_BARS, min_periods=LOW_BARS).max().to_numpy()
    with np.errstate(invalid="ignore"):
        loud = v > avg_v
        hammer = (body > 0) & (lower >= WICK * body) & (upper <= OTHER * body) & (lo <= low6) & loud
        star = (body > 0) & (upper >= WICK * body) & (lower <= OTHER * body) & (h >= high6) & loud
    out = []
    for side, sig in (("long", hammer), ("short", star)):
        for s in np.flatnonzero(sig):
            if s < start or s + 1 >= len(full) or t[s + 1] >= it.EXIT:
                continue
            j = s + 1
            if side == "long" and h[j] >= h[s]:
                out.append(_with_target(full, "long", j, max(o[j], h[s]), float(lo[s]), capital) | {"strategy": "candle"})
                break
            if side == "short" and lo[j] <= lo[s]:
                out.append(_with_target(full, "short", j, min(o[j], lo[s]), float(h[s]), capital) | {"strategy": "candle"})
                break
    return out


PAIR_DAYS, PAIR_IN, PAIR_STOP = 20, 2.0, 3.0


def pair(a_bars: pd.DataFrame, b_bars: pd.DataFrame, a_prev: pd.DataFrame, b_prev: pd.DataFrame, capital: float) -> dict | None:
    """Same-sector pair: z = (log(a/b) - mean) / std over the previous 20 days' 5-minute closes. On the bar after |z| passes 2,
    short the dear share and buy the cheap one, half the capital each; out at the close where z crosses 0 or |z| reaches 3, or
    at 15:15's open. R = the rupee result / the loss at |z| = 3, worked out at entry. None when a share or the history is
    missing."""
    if any(x is None or x.empty for x in (a_bars, b_bars, a_prev, b_prev)):
        return None
    hist = pd.concat([a_prev["close"], b_prev["close"]], axis=1, join="inner").dropna()
    if len(set(hist.index.date)) < PAIR_DAYS:
        return None
    hist = hist[hist.index.normalize().isin(sorted(set(hist.index.normalize()))[-PAIR_DAYS:])]
    lr = np.log(hist.iloc[:, 0] / hist.iloc[:, 1])
    mean, sd = float(lr.mean()), float(lr.std(ddof=0))
    if sd <= 0:
        return None
    today = pd.concat([a_bars.add_prefix("a_"), b_bars.add_prefix("b_")], axis=1, join="inner").dropna()
    if today.empty:
        return None
    t = today.index.strftime("%H:%M")
    z = ((np.log(today["a_close"] / today["b_close"]) - mean) / sd).to_numpy()
    sig = np.flatnonzero((np.abs(z) > PAIR_IN) & (t < it.EXIT))
    sig = [s for s in sig if s + 1 < len(today) and t[s + 1] < it.EXIT]
    if not sig:
        return None
    s = sig[0]
    i, sign = s + 1, (1 if z[s] > 0 else -1)              # +1: a is dear (short a, buy b)
    half = capital / 2
    ao, bo = float(today["a_open"].iloc[i]), float(today["b_open"].iloc[i])
    slip = it.SLIPPAGE
    a_in = ao * (1 - slip) if sign > 0 else ao * (1 + slip)
    b_in = bo * (1 + slip) if sign > 0 else bo * (1 - slip)
    qa, qb = int(half // a_in), int(half // b_in)
    l0 = np.log(ao / bo)
    risk = half * abs((mean + sign * PAIR_STOP * sd) - l0)
    if qa <= 0 or qb <= 0 or risk <= 0:
        return None
    res = {"strategy": "pairs", "side": "pair", "entry_time": t[i], "status": "open", "exit_time": None, "costs": 0.0,
           "pnl": 0.0, "r": None, "r_gross": None}
    for j in range(i, len(today)):
        if t[j] >= it.EXIT:
            ax, bx, why = float(today["a_open"].iloc[j]), float(today["b_open"].iloc[j]), "time"
        elif sign * z[j] >= PAIR_STOP:
            ax, bx, why = float(today["a_close"].iloc[j]), float(today["b_close"].iloc[j]), "stop"
        elif sign * z[j] <= 0:
            ax, bx, why = float(today["a_close"].iloc[j]), float(today["b_close"].iloc[j]), "rule_exit"
        else:
            continue
        a_out = ax * (1 + slip) if sign > 0 else ax * (1 - slip)
        b_out = bx * (1 - slip) if sign > 0 else bx * (1 + slip)
        if sign > 0:                                      # a was sold first and bought back; b bought then sold
            gross = qa * (a_in - a_out) + qb * (b_out - b_in)
            c = it.costs(qa * a_out, qa * a_in) + it.costs(qb * b_in, qb * b_out)
        else:
            gross = qa * (a_out - a_in) + qb * (b_in - b_out)
            c = it.costs(qa * a_in, qa * a_out) + it.costs(qb * b_out, qb * b_in)
        pnl = gross - c
        return res | {"status": why, "exit_time": t[j], "costs": c, "pnl": pnl, "r": pnl / risk, "r_gross": gross / risk}
    return res
