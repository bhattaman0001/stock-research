"""How much to put in: a share of your investable money, by how strong the call is, capped by what you already hold.

The policy (the owner's, fixed):
  shares : Invest on both the 6-month and the long-run call 8% · Invest on one of them 5% · long-run Invest small 2.5% · else 0
  bonds  : Buy at AAA or government 20% · Buy at AA 10% · Buy a small part (A range) 2.5% · else 0
  caps   : one share or one bond issuer at most its own limit, counting what you already hold in it;
           one industry (shares) at most 25% of your money, counting what you already hold there
The money is your investable money after an emergency fund, set once in the sidebar ("My money"), with your income-tax slab.
"""

import sqlite3
from contextlib import closing

from stock_research import config
from stock_research.portfolio import indian

SHARE_PCT = {"both": 0.08, "one": 0.05, "small": 0.025}
BOND_PCT = {"AAA": 0.20, "AA": 0.10, "A": 0.025}
A_RANGE_CAP = 0.05
INDUSTRY_CAP = 0.25
_SCHEMA = "CREATE TABLE IF NOT EXISTS investor_profile (key TEXT PRIMARY KEY, value REAL)"


def _connect():
    conn = sqlite3.connect(config.RESEARCH_DB)
    conn.execute(_SCHEMA)
    return conn


def profile() -> dict:
    """{'investable': ₹ or None when not set, 'slab': income-tax slab in %}."""
    with closing(_connect()) as conn:
        kv = dict(conn.execute("SELECT key, value FROM investor_profile").fetchall())
    return {"investable": kv.get("investable"), "slab": kv.get("slab", 30.0)}


def save_profile(investable: float | None, slab: float) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO investor_profile VALUES ('investable', ?)", (investable,))
        conn.execute("INSERT OR REPLACE INTO investor_profile VALUES ('slab', ?)", (slab,))


def holdings_now() -> list[dict]:
    """[{'symbol', 'sector', 'value'}] for what you own today (My holdings), valued at the latest stored price."""
    from stock_research import fundamentals, holdings
    out = []
    for lot in holdings.lots():
        try:
            price, _ = holdings.price_now(lot)
        except Exception:
            price = None
        sector = (fundamentals.load_info(lot["ident"]).get("sector") if lot["kind"] == "share" else
                  f"bond:{lot.get('category') or ''}" if lot["kind"] == "bond" else lot.get("category"))
        out.append({"symbol": str(lot["ident"]), "sector": sector or "", "value": (price or lot["buy_price"]) * lot["qty"]})
    return out


def _result(pct: float, limit_money: float | None, investable: float | None, reasons: list[str]) -> dict:
    if pct == 0:
        return {"pct": 0.0, "amount": 0 if investable else None, "reasons": reasons, "line": "Put in nothing for now"}
    if not investable:
        return {"pct": pct, "amount": None, "reasons": reasons,
                "line": f"Put in up to {pct * 100:g}% of your investable money (set your investable money in the sidebar to see rupees)"}
    amount = max(0, round(limit_money))
    line = f"Put in up to {indian(amount)} ({pct * 100:g}% of your {indian(investable)})" if amount else \
        "Put in nothing more: you already hold your limit"
    return {"pct": pct, "amount": amount, "reasons": reasons, "line": line}


def size_share(symbol: str, sector: str, short_call: str | None, long_call: str | None, prof: dict, holdings_fn=None) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for a company share."""
    if short_call == "Invest" and long_call == "Invest":
        key = "both"
    elif "Invest" in (short_call, long_call):
        key = "one"
    elif long_call == "Invest small":
        key = "small"
    else:
        key = None
    if long_call == "Don't invest" or key is None:               # a long-run "Don't invest" outweighs a 6-month run
        return _result(0.0, None, prof.get("investable"), ["No Invest call, so nothing to put in."])
    pct, total = SHARE_PCT[key], prof.get("investable")
    reasons = [{"both": "Invest on both the 6-month and the long-run call", "one": "Invest on one of the two calls",
                "small": "Long run says Invest small"}[key] + f": up to {pct * 100:g}% of your money."]
    if not total:
        return _result(pct, None, None, reasons)
    owned = (holdings_fn or holdings_now)()
    in_it = sum(h["value"] for h in owned if h["symbol"] == symbol)
    known = bool(sector) and sector != "Unknown"                 # an unknown sector is not one shared industry
    in_sector = sum(h["value"] for h in owned if known and h["sector"] == sector)
    room = pct * total - in_it
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} of it.")
    sector_room = INDUSTRY_CAP * total - in_sector
    if known and sector_room < room:
        reasons.append(f"You hold {indian(in_sector)} in {sector}; one industry is kept under 25% of your money.")
        room = sector_room
    return _result(pct, room, total, reasons)


def _band(rating: str | None) -> str | None:
    if not rating:
        return None
    r = rating.upper()
    if r.startswith("AAA") or "SOV" in r or "GOVERNMENT" in r:
        return "AAA"
    if r.startswith("AA"):
        return "AA"
    if r.startswith("A"):
        return "A"
    return None


def size_bond(issuer: str, call: str, rating: str | None, prof: dict, holdings_fn=None) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for a bond, by its call and its rating band."""
    band = _band(rating)
    if call not in ("Buy", "Buy a small part", "Only a small part, after checking the yield") or band is None:
        return _result(0.0, None, prof.get("investable"), ["No buy call, so nothing to put in."])
    pct = BOND_PCT["A"] if call != "Buy" else BOND_PCT[band]
    reasons = [f"{call} at {rating}: up to {pct * 100:g}% of your money with one borrower."]
    total = prof.get("investable")
    if not total:
        return _result(pct, None, None, reasons)
    owned = (holdings_fn or holdings_now)()
    in_it = sum(h["value"] for h in owned if h["symbol"].lower() == issuer.lower())
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} with this borrower.")
    room = pct * total - in_it
    if band == "A":                                         # A-range borrowers together: at most A_RANGE_CAP of your money
        in_a = sum(h["value"] for h in owned if h["sector"].startswith("bond:A") and not h["sector"].startswith("bond:AA"))
        a_room = A_RANGE_CAP * total - in_a
        if a_room < room:
            reasons.append(f"You hold {indian(in_a)} in A-range bonds; together they are kept under {A_RANGE_CAP:.0%} of your money.")
            room = a_room
    return _result(pct, room, total, reasons)


FUND_PCT = {"Mid Cap": 0.10, "Small Cap": 0.10}               # every other ranked category (diversified, hybrid, debt): 20%
SCHEME_CAP = 0.30                                           # locked-in government schemes together


def size_fund(code: int, category: str, call: str, prof: dict, holdings_fn=None) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for a mutual fund: one fund holds many companies, so it can take more than one share."""
    if call not in ("Invest", "Invest small"):
        return _result(0.0, None, prof.get("investable"), ["No Invest call, so nothing to put in."])
    pct = FUND_PCT.get(category, 0.20) * (0.5 if call == "Invest small" else 1)
    reasons = [f"{call} in a {category} fund: up to {pct * 100:g}% of your money."]
    total = prof.get("investable")
    if not total:
        return _result(pct, None, None, reasons)
    in_it = sum(h["value"] for h in (holdings_fn or holdings_now)() if h["symbol"] == str(code))
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} of it.")
    return _result(pct, pct * total - in_it, total, reasons)


def size_scheme(s, call: str, prof: dict) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for a government scheme: up to its own limit, and 30% of your money across locked-in schemes."""
    if call != "Invest":
        return _result(0.0, None, prof.get("investable"), ["No Invest call, so nothing to put in."])
    total = prof.get("investable")
    reasons = [f"Locked for {s.years:g} years, so at most {SCHEME_CAP:.0%} of your money across such schemes"
               + (f", and its own limit of {indian(s.max_amount)}" + (" a year" if s.how == "yearly" else "") if s.max_amount else "") + "."]
    if not total:
        out = _result(SCHEME_CAP, None, None, reasons)
        if s.max_amount:
            out["line"] = (f"Put in up to {indian(s.max_amount)}" + (" a year" if s.how == "yearly" else "") +
                           f" (its limit), and at most {SCHEME_CAP:.0%} of your money in locked-in schemes")
        return out
    room = min(SCHEME_CAP * total, s.max_amount or float("inf"))
    return _result(room / total, room, total, reasons)


ETF_PCT = {"broad": 0.25, "gold": 0.10, "silver": 0.05, "debt": 0.20, "international": 0.05, "sector": 0.05, "reit": 0.10}


def size_etf(symbol: str, v: dict, prof: dict, kind: str = "etf", holdings_fn=None) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for an ETF or a REIT/InvIT, by what it holds."""
    if v["call"] not in ("Invest", "Invest small"):
        return _result(0.0, None, prof.get("investable"), ["No Invest call, so nothing to put in."])
    t = "reit" if kind == "reit" else v.get("type", "broad")
    pct = ETF_PCT[t]
    reasons = [f"{v['call']} in a {'REIT/InvIT' if t == 'reit' else t + ' ETF'}: up to {pct * 100:g}% of your money."]
    total = prof.get("investable")
    if not total:
        return _result(pct, None, None, reasons)
    in_it = sum(h["value"] for h in (holdings_fn or holdings_now)() if h["symbol"] == symbol)
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} of it.")
    return _result(pct, pct * total - in_it, total, reasons)


def in_shares(size: dict | None, price: float | None) -> dict | None:
    """A rupee limit turned into whole shares (or units) at today's price: you cannot buy part of one."""
    if not size or not size.get("amount") or not price:
        return size
    n = int(size["amount"] // price)
    limit = size["line"].removeprefix("Put in up to ")
    if n == 0:
        return {**size, "shares": 0, "amount": 0,
                "line": f"Worth buying, but one share at {indian(price)} costs more than your limit of {limit}: put in nothing for now",
                "reasons": size["reasons"] + [f"One share costs {indian(price)}, more than your limit for it. Skip it, or raise your "
                                              "investable money if you want this share."]}
    return {**size, "shares": n, "amount": round(n * price),
            "line": f"Buy up to {n} share{'s' if n > 1 else ''} at {indian(price)} ({indian(round(n * price))}) · your limit is {limit}"}
