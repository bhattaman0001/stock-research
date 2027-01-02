"""Door 1, "Look up a share": the mentor card's lines, read only from the share card research.analyse_listed already builds
and today's momentum rank. Nothing here computes a new judgement: a value the card lacks drops its line, never a guess
(Plan 20). The same values go into `facts`, the only numbers the mentor may use."""

from stock_research import valuation, verdict


def _inr(x: float) -> str:
    """Indian digit grouping: 1,23,456."""
    s = f"{abs(x):.0f}"
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        head, tail = head[:-2], head[-2:] + "," + tail
    return ("-" if x < 0 else "") + (f"{head},{tail}" if head else tail)


def _pct(x) -> str:
    return f"{x * 100:.0f}%" if abs(x) >= 0.1 else f"{x * 100:.1f}%"


def _momentum(rank: dict | None) -> str:
    if not rank:
        return "Momentum: not scored"
    st = rank.get("status")
    if st == "ranked":
        where = "in the top 30" if rank.get("in_top") else "outside the top 30"
        return f"Momentum: rank {rank['rank']} of {rank['of']} — {where} (if the swap were today)"
    if st == "not_scored":
        return "Momentum: not scored (the Nifty 200's saved prices aren't ready)"
    if st == "short_history":
        return "Momentum: not scored (too little history)"
    return "Momentum: not scored (not in the Nifty 200 list)"


def _financials(card: dict) -> list[str]:
    m, out = card.get("metrics") or {}, []
    if m.get("eps_cagr_all") is not None:
        out.append(f"Earnings per share grew {_pct(m['eps_cagr_all'])} a year")
    if m.get("roe") is not None:
        out.append(f"Return on equity {_pct(m['roe'])}")
    if m.get("debt_equity") is not None:
        out.append(f"Debt to equity {m['debt_equity']:.1f}")
    if card.get("value") and (st := valuation.stretch(card["value"])):
        word = ("stretched" if valuation.is_stretched(card["value"]) else "fair" if valuation.is_fair(card["value"])
                else "a little dear")                 # the app's own fair and stretched rules
        what = "growth" if st[1] == "growth" else "return on equity"
        gap = f"{abs(st[0]) * 100:.0f}% {'more' if st[0] >= 0 else 'less'} {what} than it has shown"
        out.append(f"Price vs worth: {word} (the price assumes {gap})")
    flags = card.get("flags") or []
    out.append(f"{len(flags)} red flag{'s' if len(flags) != 1 else ''}" if flags else "No red flags")
    return out


def _technicals(card: dict) -> list[str]:
    s, out = card.get("snap") or {}, []
    if not s:
        return out
    close, sma = s.get("close"), s.get("sma") or {}
    if s.get("trend"):
        out.append(f"Trend: {s['trend']}")
    for n in (50, 200):
        avg = sma.get(n, sma.get(str(n)))
        if close is not None and avg is not None:
            out.append(f"Price {'above' if close > avg else 'below'} its {n}-day average (₹{_inr(avg)})")
    lv = s.get("levels") or {}
    if lv.get("support"):
        out.append(f"Nearest support ₹{_inr(lv['support'][-1]['level'])}")       # zones come lowest first: the nearest is last
    if lv.get("resistance"):
        out.append(f"Nearest resistance ₹{_inr(lv['resistance'][0]['level'])}")
    if s.get("volatility_pct") is not None:
        out.append(f"Moves about {s['volatility_pct']:.1f}% a day")
    return out


def mentor_card(card: dict, rank: dict | None) -> dict:
    """The mentor card: headline, verdict (what to do, how long, how much), momentum line, financials, technicals, facts."""
    v, short = card.get("verdict") or {}, card.get("short") or {}
    act = verdict.action(short.get("call"), v.get("call")) if v else {}
    hold = v.get("hold") or ""
    size = card.get("size") or {}
    if size.get("shares") == 0:
        hold = ""
    price = (card.get("quote") or {}).get("price") or (card.get("facts") or {}).get("close")
    out = {"headline": {"symbol": card.get("symbol"), "name": card.get("name"), "price": price,
                        "as_of": (card.get("facts") or {}).get("as_of")},
           "verdict": {"call": act.get("action") or v.get("call") or "Not enough data",
                       "colour": act.get("colour") or v.get("colour", "gray"),
                       "hold": hold, "amount_line": size.get("line", "")},
           "momentum_line": _momentum(rank), "financials": _financials(card), "technicals": _technicals(card)}
    out["facts"] = ([f"Price ₹{_inr(price)}" if price else "", f"Verdict: {out['verdict']['call']}",
                     f"Hold: {hold}" if hold else "", out["verdict"]["amount_line"], out["momentum_line"]]
                    + out["financials"] + out["technicals"])
    out["facts"] = [f for f in out["facts"] if f]
    return out
