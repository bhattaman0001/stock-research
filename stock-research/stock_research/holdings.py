"""Holdings: what you own (each purchase is one lot), what it is worth, the exact tax if you sold today, when waiting saves tax,
how to use the yearly tax-free long-term gain, and the warning signs that say it may be time to get out.

Parts (each section below keeps its own notes):
  store: lots in research.db (table holdings); only the owner sees them.
  tax: per lot, short- or long-term, the tax on selling now, and the days (and rupees) to long-term.
  harvest: booking long-term gains up to the ₹1.25 lakh yearly exemption (sell and buy back), and losses that can cut this year's tax.
  exits: warning signs per holding (business weakening, price trend broken, price stretched, fund fallen in its category).

Tax rules (FY 2026-27, assistant.TAX): listed shares and equity-oriented funds held more than 12 months are long-term, taxed at 12.5% on
gains above ₹1.25 lakh a year; held 12 months or less, short-term at 20%; 4% cess on both. Debt-oriented funds bought after 1 April 2023
are taxed at your slab whatever the holding period.
"""

import re
from contextlib import closing
from datetime import date, datetime

from stock_research import assistant, market_data, storage

_SCHEMA = """
CREATE TABLE IF NOT EXISTS holdings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ident TEXT, name TEXT, qty REAL, buy_price REAL, buy_date TEXT, category TEXT, added TEXT);
"""


def _connect():
    conn = storage.connect()
    conn.executescript(_SCHEMA)
    return conn


# ====================================================================================================
# store
# ====================================================================================================

def add(kind: str, ident: str, name: str, qty: float, buy_price: float, buy_date: date, category: str = "") -> int:
    """One purchase. kind: 'share' (ident = NSE symbol), 'fund' (ident = AMFI scheme code) or 'bond' (ident = the borrower)."""
    if kind not in ("share", "fund", "bond") or qty <= 0 or buy_price <= 0:
        raise ValueError("Give a share, fund or bond, a quantity above zero and a buy price above zero.")
    if buy_date > date.today():
        raise ValueError("The buy date cannot be in the future.")
    with closing(_connect()) as conn, conn:
        return conn.execute("INSERT INTO holdings (kind, ident, name, qty, buy_price, buy_date, category, added) VALUES (?,?,?,?,?,?,?,?)",
                            (kind, str(ident), name, float(qty), float(buy_price), buy_date.isoformat(), category,
                             datetime.now().isoformat(timespec="seconds"))).lastrowid


def add_bond(name: str, rating: str, qty: float, buy_price: float, buy_date: date) -> int:
    """A bond or NCD, kept under its borrower's name in the same form the bond research uses ('navi finserv'), with its rating."""
    from stock_research import fixed_income
    issuer = fixed_income.parse_text(name)[0].lower() or name.strip().lower()
    return add("bond", issuer, name.strip(), qty, buy_price, buy_date, rating.strip().upper())


def remove(lot_id: int) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM holdings WHERE id=?", (lot_id,))


def lots() -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT id, kind, ident, name, qty, buy_price, buy_date, category FROM holdings ORDER BY buy_date").fetchall()
    return [{"id": r[0], "kind": r[1], "ident": r[2], "name": r[3], "qty": r[4], "buy_price": r[5], "buy_date": r[6], "category": r[7]} for r in rows]


def price_now(lot: dict, prices_fn=None, nav_fn=None) -> tuple[float | None, str | None]:
    """(latest price or NAV, its date). Shares: the stored daily close, refreshed from Yahoo if older than today; funds: the latest NAV;
    bonds: what you paid (most NCDs trade too little for a reliable market price), with no date."""
    if lot["kind"] == "bond":
        return float(lot["buy_price"]), None
    if lot["kind"] == "share":
        if prices_fn is None:
            try:
                market_data.update_prices(lot["ident"])
            except Exception:
                pass
        df = (prices_fn or market_data.load_prices)(lot["ident"])
        return (float(df["close"].iloc[-1]), str(df.index[-1].date())) if len(df) else (None, None)
    from stock_research import fund_rank
    nav = (nav_fn or fund_rank.history)(int(lot["ident"]))
    return (float(nav.iloc[-1]), str(nav.index[-1].date())) if len(nav) else (None, None)


# ====================================================================================================
# tax
# ====================================================================================================

LONG_TERM_DAYS = 365          # held MORE than 12 months is long-term
EQUITY_CATEGORY = re.compile(r"equity|index fund|elss|aggressive hybrid|arbitrage|balanced advantage|dynamic asset|etf", re.I)


def is_equity(lot: dict) -> bool:
    return lot["kind"] == "share" or bool(EQUITY_CATEGORY.search(lot.get("category") or ""))


def lot_tax(lot: dict, price: float, today: date | None = None, slab: float = 30.0) -> dict:
    """Selling this lot today: gain, short or long term, tax before the yearly exemption, and what waiting would change."""
    today = today or date.today()
    bought = date.fromisoformat(lot["buy_date"])
    days = (today - bought).days
    gain = (price - lot["buy_price"]) * lot["qty"]
    cess = 1 + assistant.TAX["cess"]
    out = {"days": days, "value": price * lot["qty"], "cost": lot["buy_price"] * lot["qty"], "gain": gain, "equity": is_equity(lot)}
    if lot["kind"] == "bond" and days > LONG_TERM_DAYS:       # a listed bond held over 12 months: 12.5% on the gain (2024 rules)
        rate = assistant.TAX["equity_long"] * cess
        out.update(term="long", rate=rate, tax=max(gain, 0) * rate, days_to_long=0, saving_if_wait=0.0)
        return out
    if not out["equity"]:
        out.update(term="slab", rate=slab / 100 * cess, tax=max(gain, 0) * slab / 100 * cess, days_to_long=None, saving_if_wait=0.0)
        return out
    long = days > LONG_TERM_DAYS
    rate_now = (assistant.TAX["equity_long"] if long else assistant.TAX["equity_short"]) * cess
    out.update(term="long" if long else "short", rate=rate_now, tax=max(gain, 0) * rate_now)
    if not long:
        wait = LONG_TERM_DAYS + 1 - days
        saving = max(gain, 0) * (assistant.TAX["equity_short"] - assistant.TAX["equity_long"]) * cess
        out.update(days_to_long=wait, long_from=date.fromordinal(bought.toordinal() + LONG_TERM_DAYS + 1).isoformat(), saving_if_wait=saving)
    else:
        out.update(days_to_long=0, saving_if_wait=0.0)
    return out


# ====================================================================================================
# harvest
# Long-term equity gains up to ₹1.25 lakh a financial year are tax-free. Selling a winning lot and buying it straight back books that
# gain tax-free and raises your buy price, so later tax is lower. Losses booked this year cut this year's taxable gains.
# ====================================================================================================

def fy_end(today: date) -> date:
    return date(today.year if today.month <= 3 else today.year + 1, 3, 31)


def harvest(rows: list[dict], booked_long: float = 0.0, today: date | None = None) -> dict:
    """rows: [{lot, price, tax}]. What to sell and buy back before 31 March, and losses worth booking."""
    today = today or date.today()
    left = max(0.0, assistant.TAX["equity_exempt"] - booked_long)
    picks, used = [], 0.0
    for r in sorted((r for r in rows if r["tax"]["equity"] and r["tax"]["term"] == "long" and r["tax"]["gain"] > 0),
                    key=lambda r: -r["tax"]["gain"] / max(r["lot"]["qty"], 1)):
        if used >= left:
            break
        per_unit = r["price"] - r["lot"]["buy_price"]
        units = min(r["lot"]["qty"], int((left - used) // per_unit) if per_unit > 0 else 0) if r["lot"]["kind"] == "share" else \
            min(r["lot"]["qty"], (left - used) / per_unit if per_unit > 0 else 0)
        if units <= 0:
            continue
        g = units * per_unit
        used += g
        picks.append({"lot": r["lot"], "units": units, "gain": g})
    losses = [{"lot": r["lot"], "loss": -r["tax"]["gain"], "term": r["tax"]["term"]} for r in rows if r["tax"]["gain"] < 0]
    cess = 1 + assistant.TAX["cess"]
    return {"exempt_left": left, "picks": picks, "booked_tax_free": used, "future_tax_saved": used * assistant.TAX["equity_long"] * cess,
            "losses": losses, "deadline": fy_end(today).isoformat(), "days_left": (fy_end(today) - today).days}


# ====================================================================================================
# exits
# Warning signs for a holding; each says what changed and what to look at. None of them alone is a sell order.
# ====================================================================================================

STOP_FALL = -0.20            # down this much from your buy price
FUND_RANK_SLIP = 0.5         # fund now in the bottom half of its category


def share_signs(symbol: str, price: float, buy_price: float, card_fn=None) -> list[dict]:
    """Warning signs for a share you hold, from its trend, health score, fair value and your own buy price."""
    from stock_research import fundamentals, research, technicals, valuation
    out = []
    if price / buy_price - 1 <= STOP_FALL:
        out.append({"level": "red", "sign": f"Down {price / buy_price - 1:.0%} from your buy price",
                    "check": "Ask whether the reason you bought still holds; a fall this big is where a plan's exit price usually sits."})
    df = market_data.load_prices(symbol)
    if len(df) >= 210:
        snap = technicals.snapshot(df)
        if snap.get("trend") == "downtrend":
            out.append({"level": "orange", "sign": "Below its 50- and 200-day averages (a downtrend)",
                        "check": "Trends tend to last for months: consider trimming if it stays below the 200-day average."})
    info = fundamentals.load_info(symbol)
    view = (card_fn or research.fundamentals_view)(symbol, info.get("sector") or "")
    score = (view.get("quality") or {}).get("score")
    if score is not None and score < 45:
        out.append({"level": "red", "sign": f"Business health has weakened ({score:.0f}/100)", "check": "Look at the latest results in its card."})
    if len(view.get("red_flags") or []) >= 2:
        out.append({"level": "orange", "sign": f"{len(view['red_flags'])} warnings in its numbers", "check": "; ".join(view["red_flags"][:2])})
    try:
        v = valuation.fair_value(symbol, price, "stock")
    except Exception:
        v = None
    gap = valuation.stretch(v)
    if gap and gap[0] > 1.5 * valuation.STRETCHED_GAP[gap[1]]:
        pb = gap[1] == "roe"
        implied, actual = (v["implied_roe"], v["inputs"]["roe"]) if pb else (v["implied_growth"], v["inputs"]["growth_seen"])
        what = "return on equity" if pb else "growth a year"
        out.append({"level": "orange", "sign": f"Price assumes {implied:.0%} {what}; the business shows {actual:.0%}",
                    "check": "Stretched: a good time to book part of the gain if it is large."})
    return out


IPO_STOP = -0.10           # an IPO share 10% below its issue price: the stop the IPO plan sets
LOCKIN_WARN_DAYS = 14      # warn this many days before an anchor lock-in ends


def ipo_signs(symbol: str, price: float, today: date | None = None, history=None) -> list[dict]:
    """Extra signs for a share that listed through an IPO in the last 18 months: the issue-price stop, the anchor lock-in dates, and
    what past IPOs with the same institutional demand did in their first year."""
    from datetime import timedelta
    from stock_research import ipo
    today = today or date.today()
    rows = history if history is not None else ipo.history_rows()
    r = next((x for x in rows if x["symbol"] == symbol), None)
    if not r or not r.get("listing_date") or not r.get("issue_price"):
        return []
    listed = date.fromisoformat(r["listing_date"])
    if (today - listed).days > 548:
        return []
    out, vs_issue = [], price / r["issue_price"] - 1
    if vs_issue <= IPO_STOP:
        out.append({"level": "red", "sign": f"{-vs_issue:.0%} below its IPO price of ₹{r['issue_price']:,.0f}",
                    "check": "The IPO plan's stop: sell, unless the share card now says the business and price are good."})
    allotted = date.fromisoformat(ipo.allotment_date({"listing_date": r["listing_date"]}))        # lock-ins run from allotment
    for n in ipo.ANCHOR_DAYS:
        when = allotted + timedelta(days=n)
        if 0 <= (when - today).days <= LOCKIN_WARN_DAYS:
            out.append({"level": "orange", "sign": f"Anchor investors' lock-in ends on {when:%d %b} ({(when - today).days} days)",
                        "check": "Their selling often pulls the price down around this date: book part of a gain before it, if you planned to sell."})
    tier = ipo.tier_of(r.get("qib") if r.get("qib") is not None else r.get("total"))
    t = ipo.evidence(rows)["tiers"].get(tier) if tier else None
    y = (t or {}).get("1y_vs_nifty", {})
    if (today - listed).days < 365 and vs_issue > 0 and y.get("n", 0) >= ipo.MIN_SAMPLE and y["median"] < 0:
        out.append({"level": "orange", "sign": f"Up {vs_issue:.0%} on its IPO price; IPOs with this demand ({tier}) trailed Nifty by a median "
                    f"{-y['median']:.0%} in their first year", "check": "History says booking the gain has usually beaten holding."})
    return out


def fund_signs(code: int, category: str, name: str = "") -> list[dict]:
    """Warning signs for a fund you hold: where it now stands in its category, and the best one to switch to."""
    from stock_research import fund_rank
    pos = fund_rank.position(int(code), category, name)
    if not pos or not pos.get("rank"):
        return []
    out = []
    if pos["rank"] > pos["count"] * FUND_RANK_SLIP:
        out.append({"level": "orange", "sign": f"Now #{pos['rank']} of {pos['count']} in {pos['category']} (bottom half)",
                    "check": f"The best is {pos['best']['name']} (score {pos['best']['score']:.0f}/100). Switching is a sale: check the tax first."})
    if (pos["row"].get("consistency") or 1) < 0.35:
        out.append({"level": "orange", "sign": f"Beat its category's middle fund in only {pos['row']['consistency']:.0%} of rolling years",
                    "check": "Consistently behind its peers: watch the next 6 months."})
    return out


def review(slab: float = 30.0, booked_long: float = 0.0, today: date | None = None, prices_fn=None, nav_fn=None, signs: bool = True) -> dict:
    """Everything for the holdings screen: one row per lot with price, tax and signs; totals; and the harvest plan."""
    today = today or date.today()
    rows = []
    for lot in lots():
        price, as_of = price_now(lot, prices_fn, nav_fn)
        if price is None:
            rows.append({"lot": lot, "price": None, "as_of": None, "tax": None, "signs": []})
            continue
        t = lot_tax(lot, price, today, slab)
        s = []
        if signs:
            try:
                s = share_signs(lot["ident"], price, lot["buy_price"]) + ipo_signs(lot["ident"], price, today) if lot["kind"] == "share" else \
                    [] if lot["kind"] == "bond" else fund_signs(int(lot["ident"]), lot["category"], lot["name"])
            except Exception:
                s = []
        rows.append({"lot": lot, "price": price, "as_of": as_of, "tax": t, "signs": s})
    priced = [r for r in rows if r["tax"]]
    total = {"value": sum(r["tax"]["value"] for r in priced), "cost": sum(r["tax"]["cost"] for r in priced),
             "gain": sum(r["tax"]["gain"] for r in priced), "tax_if_sold": sum(r["tax"]["tax"] for r in priced)}
    long_gain = sum(max(r["tax"]["gain"], 0) for r in priced if r["tax"]["equity"] and r["tax"]["term"] == "long")
    exempt = max(0.0, assistant.TAX["equity_exempt"] - booked_long)
    total["tax_if_sold"] -= min(long_gain, exempt) * assistant.TAX["equity_long"] * (1 + assistant.TAX["cess"])   # the yearly exemption
    waits = sorted((r for r in priced if r["tax"].get("days_to_long") and r["tax"]["saving_if_wait"] > 0), key=lambda r: r["tax"]["days_to_long"])
    return {"rows": rows, "total": total, "harvest": harvest(priced, booked_long, today), "waits": waits}


def holding_lines(rv: dict) -> list[str]:
    """The holdings review as fact lines for the chat model."""
    out = []
    for r in rv["rows"]:
        lot, t = r["lot"], r["tax"]
        if not t:
            continue
        line = (f"Holding: {lot['qty']:g} of {lot['name']} bought {lot['buy_date']} at ₹{lot['buy_price']:,.2f}; now ₹{r['price']:,.2f} ({r['as_of']}); "
                f"gain ₹{t['gain']:,.0f}; {t['term']}-term; tax if sold today about ₹{t['tax']:,.0f} before the yearly exemption")
        if t.get("days_to_long"):
            line += f"; long-term in {t['days_to_long']} days (from {t['long_from']}), saving about ₹{t['saving_if_wait']:,.0f} of tax"
        out.append(line + ".")
        out += [f"Warning sign for {lot['name']}: {s['sign']}. {s['check']}" for s in r["signs"]]
    h = rv["harvest"]
    if h["picks"]:
        out.append(f"Tax-free gain booking before {h['deadline']}: sell and buy back " + "; ".join(
            f"{p['units']:g} of {p['lot']['name']} (gain ₹{p['gain']:,.0f})" for p in h["picks"]) +
            f"; books ₹{h['booked_tax_free']:,.0f} of long-term gain tax-free (₹{h['exempt_left']:,.0f} of the yearly ₹1.25 lakh exemption left).")
    return out
