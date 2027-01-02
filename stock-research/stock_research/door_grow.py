"""Door 3, "Grow long-term": today's momentum picks for the money you type (Plan 22). The top N your money can hold (at most
the tested 30, equal money each), why each share is there (its rank and 6- and 12-month returns), the next swap date, and the
saved 10-year verdict stated honestly. Display only: never changes the paper momentum book, never places orders."""

import math

import pandas as pd

from stock_research import config, tested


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
    if order and capital <= config.PLANNER_MAX:          # small amounts: the closest whole-share plan (Plan 24)
        return _planned(capital, order, price, closes, newest, swap, cutoff)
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
           "n": n, "per_share": capital / n if n else 0.0, "rows": [], "note": "", "affordable": affordable, "skipped": skipped,
           "planner": False}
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


LABEL = "Closest whole-share version of the tested portfolio your amount allows — not the tested portfolio."


def _planned(capital, order, price, closes, newest, swap, cutoff) -> dict:
    top = [(s, price[s], i + 1) for i, s in enumerate(order[: tested.MOM_TOP])]
    p = plan_small(capital, top)
    rows = [r | {"ret6": _ret(closes[r["symbol"]], 126), "ret12": _ret(closes[r["symbol"]], 252)} for r in p["rows"]]
    tested_fit = len(rows) == tested.MOM_TOP and [r["symbol"] for r in rows] == [t[0] for t in top]
    if rows:
        note = " ".join(x for x in ("" if tested_fit else LABEL,
                                    f"Selling these later costs about ₹{p['sell_cost']:,.0f} ({p['sell_cost_pct']:.1%} of the money) "
                                    "each swap.", p["why"]) if x)
    else:
        note = p["note"]
    return {"asof": newest.date().isoformat(), "next_swap": swap.date().isoformat(), "cutoff": cutoff.date().isoformat(),
            "n": len(rows), "per_share": p["used"] / len(rows) if rows else 0.0, "rows": rows, "note": note,
            "affordable": False, "skipped": [], "planner": True, "used": p["used"], "left": p["left"],
            "sell_cost": p["sell_cost"], "sell_cost_pct": p["sell_cost_pct"], "why": p["why"]}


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


# ---- the small-amount planner (Plan 24)

EVEN_LOW, EVEN_HIGH = 0.5, 1.5           # "even enough": every position between 0.5x and 1.5x the plan's average position


def _fit(names: list[tuple], capital: float) -> list[int] | None:
    """Whole-share quantities for these names: the even-enough split that uses the most money, when one exists; else the
    simple fill below. Targets are position sizes near an equal slice; each name gets the nearest whole number of shares."""
    k = len(names)
    slice_ = capital / k
    prices = [p for _, p, _ in names]
    if k <= EXACT_UPTO:                                    # few names: search every split exactly (band-pruned)
        exact = _exact_even(prices, capital)
        return exact if exact is not None else _fill(names, capital)
    targets = {slice_ * (1 / 3) ** (i / 40) for i in range(41)} | {q * p for p in prices for q in range(1, 4) if q * p <= slice_ * 1.5}
    best, best_used = None, -1.0
    for tgt in sorted(targets, reverse=True):
        qty = [max(1, round(tgt / p)) for p in prices]
        for _ in range(4 * k + 8):                       # repair: nudge the worst position one share at a time
            amounts = [q * p for q, p in zip(qty, prices)]
            used = sum(amounts)
            avg = used / k
            if used > capital + 1e-9:
                i = max((i for i in range(k) if qty[i] > 1), key=lambda i: amounts[i], default=None)
                if i is None:
                    break
                qty[i] -= 1
                continue
            lo = [i for i in range(k) if amounts[i] < EVEN_LOW * avg]
            hi = [i for i in range(k) if amounts[i] > EVEN_HIGH * avg]
            if not lo and not hi:
                if used > best_used:
                    best, best_used = list(qty), used
                break
            if lo:
                i = min(lo, key=lambda i: amounts[i])
                if used + prices[i] <= capital + 1e-9:
                    qty[i] += 1
                    continue
            j = max((i for i in range(k) if qty[i] > 1), key=lambda i: amounts[i], default=None)
            if j is None:
                break
            qty[j] -= 1
    return best if best is not None else _fill(names, capital)


EXACT_UPTO = 6                          # up to this many names the even split is found exactly


def _exact_even(prices: list[float], capital: float) -> list[int] | None:
    """The even-enough split using the most money, searched exactly: names priciest first; any branch whose positions
    already differ by more than 3x (which no even plan allows) is cut."""
    order = sorted(range(len(prices)), key=lambda i: -prices[i])
    best = {"qty": None, "used": -1.0}

    def dfs(j: int, qty: dict, used: float, lo: float, hi: float) -> None:
        if j == len(order):
            amounts = [qty[i] * prices[i] for i in range(len(prices))]
            if used > best["used"] and _even(amounts):
                best["qty"], best["used"] = [qty[i] for i in range(len(prices))], used
            return
        i = order[j]
        p = prices[i]
        q_lo = 1 if j == 0 else max(1, math.ceil(hi / 3 / p - 1e-9))
        q_hi = math.floor((capital - used) / p + 1e-9)
        if j:
            q_hi = min(q_hi, math.floor(3 * lo / p + 1e-9))
        for q in range(q_lo, q_hi + 1):
            pos = q * p
            dfs(j + 1, qty | {i: q}, used + pos, min(lo, pos), max(hi, pos))
    dfs(0, {}, 0.0, float("inf"), 0.0)
    return best["qty"]


def _fill(names: list[tuple], capital: float) -> list[int] | None:
    """Whole-share quantities putting about capital/k into each name (at least 1 share each), then the money left one share
    at a time on the smallest position while it stays under 1.5x the slice; None when even 1 share each doesn't fit."""
    k = len(names)
    slice_ = capital / k
    qty = [max(1, math.floor(slice_ / p)) for _, p, _ in names]
    while sum(q * p for q, (_, p, _) in zip(qty, names)) > capital:
        big = max((i for i in range(k) if qty[i] > 1), key=lambda i: qty[i] * names[i][1], default=None)
        if big is None:
            return None
        qty[big] -= 1
    while True:
        left = capital - sum(q * p for q, (_, p, _) in zip(qty, names))
        order = sorted(range(k), key=lambda i: qty[i] * names[i][1])
        i = next((i for i in order if names[i][1] <= left and (qty[i] + 1) * names[i][1] <= EVEN_HIGH * slice_), None)
        if i is None:
            return qty
        qty[i] += 1


def _even(amounts: list[float]) -> bool:
    avg = sum(amounts) / len(amounts)
    return all(EVEN_LOW * avg <= a <= EVEN_HIGH * avg for a in amounts)


def _rank_order_one_each(capital: float, top: list[tuple]) -> list[tuple]:
    out, left = [], capital
    for t in top:
        if t[1] <= left:
            out.append(t)
            left -= t[1]
    return out


def _best_even(top: list[tuple], k: int, capital: float, limit: int = 200_000):
    """The even-enough plan of k names with the lowest rank sum (then least money left, then most even): branch and bound
    over the names one slice can carry, in rank order, pruning branches that can't beat the best found or can't be afforded."""
    elig = [t for t in top if t[1] <= EVEN_HIGH * capital / k]
    if len(elig) < k:
        return None
    n = len(elig)
    suffix_min = [min(t[1] for t in elig[i:]) for i in range(n)] + [float("inf")]
    best = {"key": None, "plan": None}
    nodes = [0]

    def dfs(i: int, chosen: list, rsum: int, cost: float) -> None:
        nodes[0] += 1
        need = k - len(chosen)
        if need == 0:
            qty = _fit(chosen, capital)
            if not qty:
                return
            amounts = [q * t[1] for q, t in zip(qty, chosen)]
            if not _even(amounts):
                return
            key = (rsum, capital - sum(amounts), max(amounts) / min(amounts))
            if best["key"] is None or key < best["key"]:
                best["key"], best["plan"] = key, (list(chosen), qty)
            return
        if n - i < need or nodes[0] > limit:
            return
        if best["key"] is not None and rsum + sum(t[2] for t in elig[i:i + need]) > best["key"][0]:
            return                                        # even the best-ranked rest can't beat the best plan found
        if cost + need * suffix_min[i] > capital + 1e-9:
            return                                        # not even one share each of the cheapest rest fits
        dfs(i + 1, chosen + [elig[i]], rsum + elig[i][2], cost + elig[i][1])
        dfs(i + 1, chosen, rsum, cost)
    dfs(0, [], 0, 0.0)
    return best["plan"]


def _best_any(top: list[tuple], k: int, capital: float) -> list[tuple] | None:
    """k names, best ranks first, that still leave room for one share each of the cheapest of the rest."""
    names, left = [], capital
    for i, t in enumerate(top):
        rest = sorted(p for _, p, _ in top[i + 1:])[: k - len(names) - 1]
        if len(rest) < k - len(names) - 1:
            break
        if t[1] <= left - sum(rest) + 1e-9:
            names.append(t)
            left -= t[1]
        if len(names) == k:
            return names
    return None


def plan_small(capital: float, top: list[tuple], dp_fee: float | None = None) -> dict:
    """The whole-share plan of today's top names closest to the tested portfolio: most different shares, then even enough,
    then the best ranks, then the least money left. `top` is [(symbol, price, rank)] in rank order."""
    from stock_research import technicals
    dp_fee = config.DP_FEE if dp_fee is None else dp_fee
    top = sorted(top, key=lambda t: t[2])
    empty = {"rows": [], "used": 0.0, "left": capital, "sell_cost": 0.0, "sell_cost_pct": 0.0, "even_enough": False, "why": ""}
    cheap = min(top, key=lambda t: t[1]) if top else None
    if cheap is None or capital < cheap[1] - 1e-9:
        return empty | {"note": (f"Nothing fits yet: the cheapest of today's momentum shares is {cheap[0]} at ₹{cheap[1]:,.2f}, "
                                 f"which costs more than ₹{capital:,.0f}.") if cheap else "No momentum shares to plan with."}
    prices = sorted(p for _, p, _ in top)
    kmax = max(k for k in range(1, len(prices) + 1) if sum(prices[:k]) <= capital + 1e-9)
    best = None
    for k in range(kmax, 0, -1):                          # more different shares first
        found = _best_even(top, k, capital)
        if found:
            best = found + (True,)
            break
        names = _best_any(top, k, capital)                 # not even enough at this count: still more shares than k-1
        if names:
            qty = _fit(names, capital) or [1] * k
            best = (names, qty, _even([q * t[1] for q, t in zip(qty, names)]))
            break
    names, qty, even = best
    rows = [{"rank": r, "symbol": s, "price": p, "qty": q, "amount": q * p} for q, (s, p, r) in zip(qty, names)]
    used = sum(r["amount"] for r in rows)
    sell = sum(dp_fee + technicals.charges_rupees(0, r["amount"]) for r in rows)
    simple = _rank_order_one_each(capital, top)
    why = ""
    if {t[0] for t in simple} != {r["symbol"] for r in rows}:
        reason = "more shares" if len(rows) > len(simple) else "money more even" if even else "better ranks"
        why = (f"{len(rows)} shares ({', '.join(r['symbol'] for r in rows)}) rather than {len(simple)} "
               f"({', '.join(t[0] for t in simple)}): {reason}.")
    return {"rows": rows, "used": used, "left": capital - used, "sell_cost": sell, "sell_cost_pct": sell / used if used else 0.0,
            "even_enough": even, "why": why, "note": ""}
