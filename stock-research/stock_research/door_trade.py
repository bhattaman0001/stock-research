"""Door 2, "Find a trade": one intraday or swing share with its full plan at a 1:3 target, every number worked out in plain
words, the style's saved test verdict stated honestly, and paper logging that closes before the trade can start (Plan 21).
Numbers come from the saved practice plans and swing setups; nothing here places orders."""

from datetime import date, datetime, timedelta

from stock_research import config, intraday, paper, practice, swing_jobs, swing_setups, technicals

FIXED = ("pdh", "nr7", "pivot")                 # intraday plans whose entry, stop and target exist before the open
LATER = ("orb", "gap", "vwap")                  # their entry exists only after 09:30 / 10:00
CLOSED_MSG = "Logging closed at 09:15: the trade could already have started."


def _now() -> datetime:
    return datetime.now()


def intraday_card(now: datetime) -> dict | None:
    """Today's first picked intraday share and its first plan with a fixed entry; None before the day is planned."""
    day = practice.next_session(now)
    ps = [p for p in practice.plans(day) if p["kind"] == "intraday"]
    if not ps:
        return None
    shares = next((d["shares"].get("intraday") or [] for d in practice.days() if d["day"] == day.isoformat()), [])
    sym = shares[0] if shares else ps[0]["symbol"]
    mine = {p["strategy"]: p for p in ps if p["symbol"] == sym}
    waiting = [intraday.NAMES[k] for k in LATER if k in mine]
    for key in FIXED:
        p = mine.get(key)
        pl = (p or {}).get("plan") or {}
        if p and not pl.get("no_setup") and all(pl.get(k) is not None for k in ("level", "stop", "target", "qty")) and pl["qty"] > 0:
            rr = pl.get("rr", intraday.RR)
            stop = min(pl["stop"], pl["level"] * (1 - intraday.MIN_STOP))   # exactly what settling does if it fills at the level:
            entry = pl["level"] * (1 + intraday.SLIPPAGE)                    # a stop at least 0.5% away, entry slippage, and the
            risk = entry - stop                                              # quantity and target worked out from that fill
            qty = intraday._qty(entry, risk, pl["capital"]) if pl.get("capital") else pl["qty"]
            return {"style": "intraday", "symbol": sym, "strategy": key, "name": intraday.NAMES[key], "plan_id": p["id"],
                    "entry": round(entry, 2), "stop": round(stop, 2), "target": round(entry + rr * risk, 2), "qty": qty,
                    "rr": rr, "capital": pl.get("capital"), "risk": pl.get("risk"),
                    "logged": pl.get("logged"), "waiting": waiting, "day": day.isoformat(),
                    "others": [intraday.NAMES[k] for k in FIXED if k != key and k in mine]}
    return {"style": "intraday", "symbol": sym, "entry": None, "waiting": waiting, "day": day.isoformat(),
            "why": f"{sym} has no plan with a fixed entry today: the opening-range, gap and VWAP plans wait for 09:30 / 10:00."}


def swing_card(now: datetime) -> dict | None:
    """The strongest saved swing setup (highest relative strength) with its target moved to 1:3; None without picks."""
    picks = swing_jobs.picks()
    if not picks:
        return None
    p = max(picks, key=lambda x: x.get("rs") or 0)
    target = round(p["entry_ref"] + config.PRACTICE_RR * (p["entry_ref"] - p["stop"]), 2)
    return {"style": "swing", "symbol": p["symbol"], "strategy": p["strategy"], "name": swing_setups.NAMES.get(p["strategy"], p["strategy"]),
            "day": p["day"], "entry": p["entry_ref"], "stop": p["stop"], "target": target, "qty": p["quantity"],
            "rr": config.PRACTICE_RR, "hold": p.get("hold"), "stale": p["day"] < paper.latest_session(now),
            "logged": _swing_logged(p),
            "pick": p | {"target": target}, "others": [f"{x['symbol']} · {swing_setups.NAMES.get(x['strategy'], x['strategy'])}"
                                                       for x in picks if x is not p]}


def _swing_logged(p: dict) -> str | None:
    """When this pick was logged from Door 2, read from the paper trades themselves, so it survives a reload."""
    from contextlib import closing
    with closing(paper._connect()) as conn:
        row = conn.execute("SELECT day FROM paper_trades WHERE day = ? AND symbol = ? AND strategy = ? AND source = 'door'",
                           (p["day"], p["symbol"], p["strategy"])).fetchone()
    return f"{row[0]}T00:00:00" if row else None


def _rs(x: float) -> str:
    return f"₹{x:,.2f}"


def working(card: dict, style: str) -> list[str]:
    """How every number on the card was worked out, in plain words; all computed here."""
    e, s, t, q = card["entry"], card["stop"], card["target"], card["qty"]
    risk = abs(e - s)
    cost = intraday.costs if style == "intraday" else technicals.charges_rupees
    at_target, at_stop = cost(q * e, q * t), cost(q * e, q * s)
    lines = [f"Entry {_rs(e)} and stop {_rs(s)}: the risk is {_rs(risk)} a share.",
             f"Target: entry + {card['rr']:g} × risk = {_rs(e)} + {card['rr']:g} × {_rs(risk)} = {_rs(t)}."]
    if style == "intraday" and card.get("capital") and card.get("risk"):
        money = card["risk"] * card["capital"]
        lines.append(f"Quantity: ₹{money:,.0f} you're willing to lose ({card['risk']:.1%} of ₹{card['capital']:,.0f}) ÷ "
                     f"{_rs(risk)} = {q:,} shares (never more than the account can buy).")
    else:
        lines.append(f"Quantity: {q:,} shares (1% of the account at risk ÷ {_rs(risk)} a share).")
    lines += [f"Charges if it hits the target: ₹{at_target:,.0f}; net ₹{q * (t - e) - at_target:,.0f}.",
              f"If it hits the stop: you lose about ₹{q * risk + at_stop:,.0f} including charges."]
    return lines


def banner(style: str, strategy: str) -> str:
    """The style's saved test verdict, in one honest line."""
    if style == "intraday":
        from stock_research import rules_search
        v = (rules_search.record() or {}).get("verdict")
        if v == "nothing passed":
            return "This method lost money in testing — paper only."
        if v and v.startswith("passed"):
            return "A changed version passed testing, but these plans are not it — paper only."
        return "Not tested on enough days yet — paper only."
    rec = next((r["stats"] for r in swing_jobs.stats_rows() if r["key"] == f"setup:{strategy}|10"), None)
    if rec is None:
        return "Not tested yet — paper only."
    return ("Beat the Nifty in its 10-year test — still paper only." if rec.get("edge")
            else "Lost money in its 10-year test — paper only.")


def _next_trading_day(d: date) -> date:
    from stock_research import market_data
    d += timedelta(days=1)
    while not market_data._is_trading_day(d):
        d += timedelta(days=1)
    return d


def can_log(style: str, card: dict, now: datetime) -> tuple[bool, str]:
    """Logging is open only before the trade can start: 09:15 on the plan's day (intraday) or on the session after the
    setup's day (swing)."""
    if not card or card.get("entry") is None:
        return False, "No plan to log."
    if card.get("logged"):
        return False, "Already logged."
    start = date.fromisoformat(card["day"]) if style == "intraday" else _next_trading_day(date.fromisoformat(card["day"]))
    if now >= datetime.combine(start, practice.OPEN):
        return False, CLOSED_MSG
    return True, ""


def log_swing(card: dict, now: datetime) -> int:
    ok, why = can_log("swing", card, now)
    if not ok:
        raise ValueError(why)
    if not paper.record([card["pick"]], source="door", now=now):
        if _swing_logged(card["pick"]):
            raise ValueError("Already logged.")
        raise ValueError(f"Not logged: {card['symbol']} with this setup already has a paper trade waiting or open.")
    return 1
