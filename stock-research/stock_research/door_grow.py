"""Door 3, "Grow long-term": today's momentum picks for the money you type (Plan 22). The top N your money can hold (at most
the tested 30, equal money each), why each share is there (its rank and 6- and 12-month returns), the next swap date, and the
saved 10-year verdict stated honestly. Display only: never changes the paper momentum book, never places orders."""

import math

import pandas as pd

from stock_research import tested


def next_swap(newest: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp]:
    """(the next swap day: last trading day of June or December after `newest`; its scores' cutoff: the 1st of that month)."""
    from stock_research import config
    day = next(d for d in (tested._last_weekday(y, m) for y in (newest.year, newest.year + 1) for m in (6, 12)) if d > newest)
    while day.weekday() >= 5 or day.date().isoformat() in config.MARKET_HOLIDAYS:     # the last TRADING day of the month
        day -= pd.Timedelta(days=1)
    return day, tested.score_cutoff(day)


def _ret(c: pd.Series, back: int) -> float | None:
    return float(c.iat[-1] / c.iat[-1 - back] - 1) if len(c) > back else None


def picks(capital: float, frames: dict | None = None) -> dict:
    frames = tested._saved_universe() if frames is None else frames
    frames = {s: (d if isinstance(d.index, pd.DatetimeIndex) else d.set_axis(pd.to_datetime(d.index))) for s, d in frames.items()
              if d is not None and not d.empty}
    scores, asof = tested.today_scores(frames)
    newest = asof - pd.Timedelta(days=1)
    swap, cutoff = next_swap(newest)
    closes = {s: frames[s]["close"][frames[s].index < asof].dropna() for s in scores.index}
    price = {s: float(c.iat[-1]) for s, c in closes.items()}
    order = list(scores.index)
    top = order[: tested.MOM_TOP]
    n = next((k for k in range(len(top), 0, -1) if capital / k >= max(price[s] for s in top[:k])), 0)   # the tested portfolio
    chosen, affordable = top[:n], False
    for k in range(len(top), n, -1):     # more shares by skipping the ones one equal slice can't buy (your choice): labelled
        fit = [s for s in top if price[s] <= capital / k][:k]
        if len(fit) == k:
            chosen, n, affordable = fit, k, True
            break
    skipped = [s for s in top[: top.index(chosen[-1]) + 1] if s not in chosen] if affordable else []
    out = {"asof": newest.date().isoformat(), "next_swap": swap.date().isoformat(), "cutoff": cutoff.date().isoformat(),
           "n": n, "per_share": capital / n if n else 0.0, "rows": [], "note": "", "affordable": affordable, "skipped": skipped}
    if not order:
        out["note"] = "The Nifty 200's saved prices aren't ready to score yet."
        return out
    if n == 0:
        out["note"] = (f"One share of even the cheapest of today's top {len(top)} costs more than ₹{capital:,.0f}, so no "
                       "portfolio fits this amount.")
        return out
    for s in chosen:
        rank = order.index(s) + 1
        qty = math.floor(out["per_share"] / price[s])
        out["rows"].append({"rank": rank, "symbol": s, "ret6": _ret(closes[s], 126), "ret12": _ret(closes[s], 252),
                            "price": price[s], "qty": qty, "amount": qty * price[s]})
    notes = []
    if affordable:
        notes.append(f"Not the tested portfolio: to fit ₹{capital:,.0f}, it skips {', '.join(skipped)} (one share costs more "
                     f"than the ₹{out['per_share']:,.0f} slice) and takes the next-ranked shares instead. The 10-year result "
                     "above was for the top 30 in exact order.")
    if n < 10:
        notes.append(f"With this amount the portfolio holds only {n} shares, so it is less spread out than the tested 30.")
    out["note"] = " ".join(notes)
    return out


def verdict_line(rec: dict | None = None) -> str:
    """The saved 10-year momentum test in one line: members of each date when that run exists, else the older run."""
    rec = tested.record() if rec is None else rec
    m = rec.get("momentum_pit") or rec.get("momentum")
    if not m or not m.get("periods"):
        return "Not tested yet."
    parts = []
    for name, p in m["periods"].items():
        if p.get("cagr") is None:
            continue
        parts.append(f"{name}: {p['cagr'] * 100:.1f}% a year vs the Nifty's {p['nifty_cagr'] * 100:.1f}%"
                     + (" (uncertain: prices missing for some old members)" if p.get("unreliable") else ""))
    if not parts:
        return "Not tested yet."
    head = "Beat the Nifty in its 10-year test" if m.get("passed") else "Did not beat the Nifty in its 10-year test"
    return f"{head} — " + "; ".join(parts) + "."
