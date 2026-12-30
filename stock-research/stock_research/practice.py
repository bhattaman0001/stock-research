"""The daily practice plan: each morning 3 intraday and 3 swing shares with every strategy's plan, paper-traded by the app
itself, scored after the close, and a 20-30 day scoreboard and month review. Practice only; never places orders."""


def swing_pick(picks: list[dict], sectors: dict[str, str], n: int = 3) -> list[str]:
    """The n strongest Swing Setups shares (by 12-month strength), at most one per sector."""
    best: dict[str, float] = {}
    for p in picks:
        best[p["symbol"]] = max(best.get(p["symbol"], -1.0), p.get("rs") or 0.0)
    out, seen = [], set()
    for sym in sorted(best, key=lambda s: -best[s]):
        sector = sectors.get(sym) or sym
        if sector not in seen:
            seen.add(sector)
            out.append(sym)
        if len(out) == n:
            break
    return out
