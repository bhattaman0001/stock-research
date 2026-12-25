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

TYPES = {"share": "shares", "fund": "mutual funds", "etf": "ETFs", "reit": "REITs & InvITs", "bond": "bonds", "scheme": "government schemes"}
DEFAULT_SPLIT = {"share": 0.35, "fund": 0.30, "bond": 0.15, "etf": 0.10, "reit": 0.05, "scheme": 0.05}
SHARE_PCT = {"both": 0.08, "one": 0.05, "small": 0.025}
BOND_PCT = {"AAA": 0.20, "AA": 0.10, "A": 0.025}
A_RANGE_CAP = 0.05
BOND_POT_A, A_POT_CAP = 0.05, 0.25          # within the bond pot: one A-range borrower at most 5%, all A-range together 25%
INDUSTRY_CAP = 0.25
_SCHEMA = "CREATE TABLE IF NOT EXISTS investor_profile (key TEXT PRIMARY KEY, value REAL)"


def _connect():
    conn = sqlite3.connect(config.RESEARCH_DB)
    conn.execute(_SCHEMA)
    return conn


def profile() -> dict:
    """{'investable': ₹ or None when not set, 'slab': income-tax slab in %, 'split': {type: share of the money, adding up to 1}}."""
    with closing(_connect()) as conn:
        kv = dict(conn.execute("SELECT key, value FROM investor_profile").fetchall())
    split = {t: kv[f"split_{t}"] for t in TYPES if f"split_{t}" in kv} or dict(DEFAULT_SPLIT)
    share_pct = {k: kv.get(f"share_pct_{k}", v) for k, v in SHARE_PCT.items()}
    return {"investable": kv.get("investable"), "slab": kv.get("slab", 30.0), "split": split, "share_pct": share_pct}


def save_share_limits(percent: dict) -> None:
    """Your own most-per-share limits, in % of your shares money: 'both' (Invest on both calls), 'one' (on one), 'small' (Invest small)."""
    if any(not 1 <= percent.get(k, 0) <= 100 for k in SHARE_PCT):
        raise ValueError("Each share limit must be between 1 and 100%.")
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO investor_profile VALUES (?, ?)", [(f"share_pct_{k}", percent[k] / 100) for k in SHARE_PCT])


def save_split(percent: dict) -> None:
    """Your money's split across the investment types, in % (whole numbers adding up to 100)."""
    if round(sum(percent.get(t, 0) for t in TYPES), 6) != 100:          # whole % from the form, or exact shares worked out from rupees
        raise ValueError(f"The split must add up to 100%; it adds up to {sum(percent.values()):g}%.")
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO investor_profile VALUES (?, ?)", [(f"split_{t}", percent.get(t, 0) / 100) for t in TYPES])


def save_amounts(amounts: dict, slab: float) -> None:
    """The rupees you set aside for each type: their total is your investable money, and each type's part of it is its pot."""
    total = sum(max(amounts.get(t, 0) or 0, 0) for t in TYPES)
    if total <= 0:
        raise ValueError("Put an amount against at least one type.")
    save_split({t: (amounts.get(t, 0) or 0) / total * 100 for t in TYPES})
    save_profile(total, slab)


def pot(prof: dict, kind: str) -> float | None:
    """The money set aside for one type: its share of your investable money (all of it when no split is set)."""
    total = prof.get("investable")
    if not total:
        return None
    split = prof.get("split")
    return total * split.get(kind, 0) if split else total


def _of(prof: dict, kind: str) -> str:
    return f" for {TYPES[kind]}" if prof.get("split") else ""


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


def _result(pct: float, limit_money: float | None, investable: float | None, reasons: list[str], of: str = "") -> dict:
    if investable == 0 and of:                      # you set ₹0 for this type: nothing, on purpose
        return {"pct": 0.0, "amount": 0, "reasons": reasons + [f"You set ₹0{of} under My money, so nothing goes there for now."],
                "line": f"Put in nothing: you set ₹0{of} under My money"}
    if pct == 0:
        return {"pct": 0.0, "amount": 0 if investable else None, "reasons": reasons, "line": "Put in nothing for now"}
    if not investable:
        return {"pct": pct, "amount": None, "reasons": reasons,
                "line": f"Put in up to {pct * 100:g}% of your {of.removeprefix(' for ') + ' money' if of else 'investable money'} "
                        "(set your investable money in the sidebar to see rupees)"}
    amount = max(0, round(limit_money))
    line = f"Put in up to {indian(amount)} ({pct * 100:g}% of your {indian(investable)}{of})" if amount else \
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
    pct, total, of = (prof.get("share_pct") or SHARE_PCT)[key], pot(prof, "share"), _of(prof, "share")
    reasons = [{"both": "Invest on both the 6-month and the long-run call", "one": "Invest on one of the two calls",
                "small": "Long run says Invest small"}[key] + f": up to {pct * 100:g}% of your {'shares ' if of else ''}money."]
    if not total:
        return _result(pct, None, total, reasons, of)
    owned = (holdings_fn or holdings_now)()
    in_it = sum(h["value"] for h in owned if h["symbol"] == symbol)
    known = bool(sector) and sector != "Unknown"                 # an unknown sector is not one shared industry
    in_sector = sum(h["value"] for h in owned if known and h["sector"] == sector)
    room = pct * total - in_it
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} of it.")
    sector_room = INDUSTRY_CAP * total - in_sector
    if known and sector_room < room:
        reasons.append(f"You hold {indian(in_sector)} in {sector}; one industry is kept under 25% of your {'shares ' if of else ''}money.")
        room = sector_room
    return _result(pct, room, total, reasons, of)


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
    of = _of(prof, "bond")
    a_pct = BOND_POT_A if of else BOND_PCT["A"]
    pct = a_pct if call != "Buy" else (BOND_PCT[band] if band != "A" else a_pct)
    reasons = [f"{call} at {rating}: up to {pct * 100:g}% of your {'bond ' if of else ''}money with one borrower."]
    total = pot(prof, "bond")
    if not total:
        return _result(pct, None, total, reasons, of)
    owned = (holdings_fn or holdings_now)()
    in_it = sum(h["value"] for h in owned if h["symbol"].lower() == issuer.lower())
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} with this borrower.")
    room = pct * total - in_it
    if band == "A":                                         # A-range borrowers together: at most A_RANGE_CAP of your money
        in_a = sum(h["value"] for h in owned if h["sector"].startswith("bond:A") and not h["sector"].startswith("bond:AA"))
        cap = A_POT_CAP if of else A_RANGE_CAP
        a_room = cap * total - in_a
        if a_room < room:
            reasons.append(f"You hold {indian(in_a)} in A-range bonds; together they are kept under {cap:.0%} of your {'bond ' if of else ''}money.")
            room = a_room
    return _result(pct, room, total, reasons, of)


FUND_PCT = {"Mid Cap": 0.10, "Small Cap": 0.10}               # every other ranked category (diversified, hybrid, debt): 20%
SCHEME_CAP = 0.30                                           # locked-in government schemes together


def size_fund(code: int, category: str, call: str, prof: dict, holdings_fn=None) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for a mutual fund: one fund holds many companies, so it can take more than one share."""
    if call not in ("Invest", "Invest small"):
        return _result(0.0, None, prof.get("investable"), ["No Invest call, so nothing to put in."])
    pct = FUND_PCT.get(category, 0.20) * (0.5 if call == "Invest small" else 1)
    of = _of(prof, "fund")
    reasons = [f"{call} in a {category} fund: up to {pct * 100:g}% of your {'fund ' if of else ''}money."]
    total = pot(prof, "fund")
    if not total:
        return _result(pct, None, total, reasons, of)
    in_it = sum(h["value"] for h in (holdings_fn or holdings_now)() if h["symbol"] == str(code))
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} of it.")
    return _result(pct, pct * total - in_it, total, reasons, of)


def size_scheme(s, call: str, prof: dict) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for a government scheme: up to its own limit, and 30% of your money across locked-in schemes."""
    if call != "Invest":
        return _result(0.0, None, prof.get("investable"), ["No Invest call, so nothing to put in."])
    of = _of(prof, "scheme")
    cap = 1.0 if of else SCHEME_CAP
    total = pot(prof, "scheme")
    reasons = [f"Locked for {s.years:g} years, so at most {cap:.0%} of your {'scheme ' if of else ''}money across such schemes"
               + (f", and its own limit of {indian(s.max_amount)}" + (" a year" if s.how == "yearly" else "") if s.max_amount else "") + "."]
    if total == 0 and of:
        return _result(cap, None, 0, reasons, of)
    if not total:
        out = _result(cap, None, None, reasons, of)
        if s.max_amount:
            out["line"] = (f"Put in up to {indian(s.max_amount)}" + (" a year" if s.how == "yearly" else "") +
                           f" (its limit), and at most {SCHEME_CAP:.0%} of your money in locked-in schemes")
        return out
    room = min(cap * total, s.max_amount or float("inf"))
    return _result(room / total, room, total, reasons, of)


REIT_POT_PCT = 0.25                         # within the REIT pot: one trust at most a quarter
ETF_PCT = {"broad": 0.25, "gold": 0.10, "silver": 0.05, "debt": 0.20, "international": 0.05, "sector": 0.05, "reit": 0.10}


def size_etf(symbol: str, v: dict, prof: dict, kind: str = "etf", holdings_fn=None) -> dict:
    """{'pct', 'amount', 'reasons', 'line'} for an ETF or a REIT/InvIT, by what it holds."""
    if v["call"] not in ("Invest", "Invest small"):
        return _result(0.0, None, prof.get("investable"), ["No Invest call, so nothing to put in."])
    t = "reit" if kind == "reit" else v.get("type", "broad")
    potk = "reit" if t == "reit" else "etf"
    of = _of(prof, potk)
    pct = (REIT_POT_PCT if t == "reit" else ETF_PCT[t]) if of else ETF_PCT[t]
    reasons = [f"{v['call']} in a {'REIT/InvIT' if t == 'reit' else t + ' ETF'}: up to {pct * 100:g}% of your "
               f"{('REIT ' if t == 'reit' else 'ETF ') if of else ''}money."]
    total = pot(prof, potk)
    if not total:
        return _result(pct, None, total, reasons, of)
    in_it = sum(h["value"] for h in (holdings_fn or holdings_now)() if h["symbol"] == symbol)
    if in_it:
        reasons.append(f"You already hold {indian(in_it)} of it.")
    return _result(pct, pct * total - in_it, total, reasons, of)


ONE_SHARE_LEEWAY = 0.10                     # one share up to 10% over your limit is still allowed: a ₹2 gap should not stop you


def in_shares(size: dict | None, price: float | None) -> dict | None:
    """A rupee limit turned into a number of whole shares (or units) at today's price: you cannot buy part of one."""
    if not size or not size.get("amount") or not price:
        return size
    n = int(size["amount"] // price)
    limit = size["line"].removeprefix("Put in up to ")
    if n == 0 and price <= size["amount"] * (1 + ONE_SHARE_LEEWAY):
        return {**size, "shares": 1, "amount": round(price),
                "line": f"Buy 1 share · a little over your limit of {limit}",
                "reasons": size["reasons"] + [f"One share costs {indian(price)}, a little over your limit: within {ONE_SHARE_LEEWAY:.0%}, "
                                              "so one share is fine."]}
    if n == 0:
        return {**size, "shares": 0, "amount": 0,
                "line": f"Buy 0 shares: one share costs more than your limit of {limit}",
                "reasons": size["reasons"] + [f"One share costs {indian(price)}, more than your limit for it. Skip it, or put more money "
                                              "against shares under My money."]}
    return {**size, "shares": n, "amount": round(n * price),
            "line": f"Buy up to {n} share{'s' if n > 1 else ''} · your limit is {limit}",
            "reasons": size["reasons"] + [f"{n} share{'s' if n > 1 else ''} at {indian(price)} = {indian(round(n * price))}."]}
