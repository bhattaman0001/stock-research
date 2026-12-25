"""Find investments: the best names right now beyond shares, each with the same call a single search would give.

  funds   : the top of each mutual fund category, from the app's own ranking of daily NAVs (AMFI / mfapi)
  etfs    : every NSE ETF from NSE's ETF list, grouped by what it holds, best 1-year return first; thinly traded ones left out
  reits   : every listed REIT and InvIT (NSE's security list), judged on payout yield, cash cover and debt (Yahoo statements)
  bonds   : NSE's list of bonds traded today, only the AAA, AA (AA+, AA, AA-) and A (A+, A, A-) series; yield to maturity worked
            out in Python from price, coupon and maturity, then after your tax and against the 10-year government bond
  schemes : the government savings schemes, by return after your tax
Every number is worked out here from those sources; the model writes nothing.
"""

import io
import re
from datetime import date, datetime

import pandas as pd

from stock_research import fixed_income, fund_rank, verdict
from stock_research.bond_research import after_tax

TOP = 5
BOND_TOP = 10
BOND_MIN_TRADED = 1e5                  # ₹1 lakh traded today: below this the last price may be days old
BOND_MAX_YTM = 0.20                    # above 20% a year the price is stale or the market expects a default: left out
BOND_SPREAD = {"AAA": 0.0, "AA": 0.01, "A": 0.03}   # extra yield over the government bond each series should pay to be worth it
SERIES = ("AAA", "AA", "A")


# ---------------------------------------------------------------- mutual funds

def funds(category: str, rank_fn=None, n: int = TOP) -> list[dict]:
    r = (rank_fn or fund_rank.rank_category)(category)
    rows, out = r["rows"], []
    for row in rows[:n]:
        f = {"direct": True, "returns": {"3 years": row.get("cagr3")},
             "rank": {"category": category, "rank": row["rank"], "count": r["count"], "score": row["score"], "best": rows[0]}}
        v = verdict.fund_decide(f)
        out.append({"name": row["name"], "code": row["code"], "rank": row["rank"], "of": r["count"], "score": row["score"],
                    "return_3y": row.get("cagr3"), "worst_fall": row.get("max_drawdown"), "call": v["call"], "hold": v["hold"]})
    return out


# ---------------------------------------------------------------- government schemes

def years_text(years: float) -> str:
    whole, months = int(years), round((years - int(years)) * 12)
    out = f"{whole} year{'s' if whole != 1 else ''}"
    return out + (f" {months} month{'s' if months != 1 else ''}" if months else "")


def schemes(slab: float, gsec: float | None) -> list[dict]:
    out = []
    for s in fixed_income.SCHEMES.values():
        v = verdict.scheme_decide(s, slab, gsec)
        out.append({"key": s.key, "name": s.name, "rate": s.rate, "after_tax": s.rate * (1 if s.tax_free else 1 - slab / 100 * 1.04),
                    "years": s.years, "tax_free": s.tax_free, "who": s.who, "call": v["call"]})
    return sorted(out, key=lambda r: -r["after_tax"])


# ---------------------------------------------------------------- ETFs

def _num(x) -> float | None:
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def etfs(rows_fn=None, n: int = TOP) -> dict[str, list[dict]]:
    from stock_research import market_data
    groups: dict[str, list[dict]] = {}
    for r in (rows_fn or market_data._nse_etf_rows)():
        price, nav, traded = _num(r.get("ltP")), _num(r.get("nav")), _num(r.get("trdVal"))
        if not price or traded is None or traded < verdict.MIN_TURNOVER:
            continue
        info = {"price": price, "nav": nav, "premium": price / nav - 1 if nav else None, "underlying": r.get("assets") or ""}
        v = verdict.etf_decide({"name": r["symbol"], "kind": "etf", "turnover": traded, "etf": info}, [])
        ret = _num(r.get("perChange365d"))                # NSE gives 0 when it has no 1-year figure
        groups.setdefault(v["type"], []).append({"symbol": r["symbol"], "tracks": info["underlying"], "price": price, "nav": nav,
                                                 "premium": info["premium"], "return_1y": ret / 100 if ret else None,
                                                 "traded": traded, "call": v["call"], "hold": v["hold"]})
    # NSE gives 0 when it has no 1-year figure: those go last, shown as unknown
    return {t: sorted(g, key=lambda x: (x["return_1y"] is None, -(x["return_1y"] or 0)))[:n] for t, g in groups.items()}


# ---------------------------------------------------------------- REITs and InvITs

def listed_trusts() -> list[tuple[str, str, str]]:
    """(symbol, name, 'REIT' or 'InvIT') for every trust in NSE's security list (series RR and IV)."""
    from stock_research import news
    df = pd.read_csv(io.BytesIO(news._fetch("https://nsearchives.nseindia.com/content/equities/sec_list.csv")))
    df.columns = [c.strip() for c in df.columns]
    df["Series"] = df["Series"].str.strip()
    return [(r.Symbol.strip(), r._3.strip().title(), "REIT" if r.Series == "RR" else "InvIT")
            for r in df[df["Series"].isin(["RR", "IV"])].itertuples()]


def _trust_card(symbol: str) -> dict:
    from stock_research import fundamentals, market_data
    market_data.refresh_prices(symbol)                  # the payout yield needs today's price
    fundamentals.fetch_fundamentals(symbol)
    res = fundamentals.analyse_stock(symbol, "REIT", fundamentals.load_manual(fundamentals.MANUAL_CSV))
    return {"metrics": {r["metric"]: r["value"] for r in res["metrics"]}, "quality": res["quality"]}


def trust_prices(today: date | None = None) -> dict[str, tuple[float, float]]:
    """{symbol: (closing price, rupees traded)} for every REIT and InvIT, from NSE's latest daily price file (bhavcopy)."""
    import zipfile
    from datetime import timedelta
    from stock_research import news
    today = today or date.today()
    for back in range(8):                                # the latest trading day in the last week
        day = today - timedelta(days=back)
        try:
            raw = news._fetch(f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip")
        except Exception:
            continue
        z = zipfile.ZipFile(io.BytesIO(raw))
        df = pd.read_csv(z.open(z.namelist()[0]))
        df = df[df["SctySrs"].isin(["RR", "IV"])]
        return {r.TckrSymb: (float(r.ClsPric), float(r.TtlTrfVal)) for r in df.itertuples()}
    return {}


_PAYOUT = re.compile(r"Distribution\D*?R[se]\.?\s*([\d.]+)\s*Per Unit", re.I)


def nse_payouts(symbol: str, today: date | None = None, get=None) -> float | None:
    """Rupees a unit paid out over the last 12 months, from NSE's corporate actions (distributions), or None if none are listed."""
    from datetime import timedelta
    from stock_research import ipo
    today = today or date.today()
    acts = (get or ipo._get)(f"/api/corporates-corporateActions?index=equities&symbol={symbol}")
    total, seen = 0.0, False
    for a in acts or []:
        m = _PAYOUT.search(a.get("subject") or "")
        try:
            ex = datetime.strptime(a.get("exDate") or "", "%d-%b-%Y").date()
        except ValueError:
            continue
        if m and today - timedelta(days=365) < ex <= today:
            total, seen = total + float(m.group(1)), True
    return total if seen else None


def reits(gsec: float | None, trusts_fn=None, card_fn=None, progress=None, prices_fn=None, payouts_fn=None) -> list[dict]:
    order = {"Invest": 0, "Invest small": 1, "Wait": 2, "Not enough data": 3, "Don't invest": 4}
    out, trusts = [], (trusts_fn or listed_trusts)()
    nse_px = (prices_fn or trust_prices)()
    for i, (sym, name, kind) in enumerate(trusts):
        if progress:
            progress(i, len(trusts), name)
        try:
            card = (card_fn or _trust_card)(sym)
        except Exception:
            card = {}
        m = dict(card.get("metrics") or {})
        if m.get("distribution_yield") is None and sym in nse_px:      # not on Yahoo: NSE's price and listed payouts
            try:
                paid = (payouts_fn or nse_payouts)(sym)
            except Exception:
                paid = None
            if paid:
                m["distribution_yield"] = paid / nse_px[sym][0]
        card = {**card, "metrics": m}
        v = verdict.reit_decide(card, gsec)
        traded = nse_px.get(sym, (0, None))[1]
        thin = traded is not None and traded < verdict.MIN_TURNOVER
        if thin and v["call"] in ("Invest", "Invest small"):          # too little trades to buy or sell at a fair price
            v = {**v, "call": "Wait", "hold": ""}
        out.append({"symbol": sym, "thin": thin, "name": name, "kind": kind, "yield": m.get("distribution_yield"), "traded": traded,
                    "payout_of_cash": m.get("distribution_payout_of_ocf"), "debt_to_assets": m.get("net_debt_to_assets"),
                    "call": v["call"], "hold": v["hold"]})
    return sorted(out, key=lambda r: (order.get(r["call"], 5), -(r["yield"] or 0)))


_SAVED = "CREATE TABLE IF NOT EXISTS discover_saved (list TEXT PRIMARY KEY, at TEXT, rows TEXT)"


def save_reits(rows: list[dict], at: str | None = None) -> None:
    """Keep the worked-out trust list, so it shows again after a reload or restart until you scan again."""
    import json, sqlite3
    from contextlib import closing
    from stock_research import config
    with closing(sqlite3.connect(config.RESEARCH_DB)) as conn, conn:
        conn.execute(_SAVED)
        conn.execute("INSERT OR REPLACE INTO discover_saved VALUES ('reits', ?, ?)",
                     (at or datetime.now().strftime("%Y-%m-%d %H:%M"), json.dumps(rows, default=str)))


def latest_reits() -> dict | None:
    """{'at', 'rows'} for the last saved trust list, or None if it was never worked out."""
    import json, sqlite3
    from contextlib import closing
    from stock_research import config
    with closing(sqlite3.connect(config.RESEARCH_DB)) as conn:
        conn.execute(_SAVED)
        row = conn.execute("SELECT at, rows FROM discover_saved WHERE list = 'reits'").fetchone()
    return {"at": row[0], "rows": json.loads(row[1])} if row else None


# ---------------------------------------------------------------- bonds

_RATING = re.compile(r"\b(AAA|AA[+-]?|A[+-]?)(?![A-Z+-])")


def series_of(rating_text: str) -> tuple[str, str] | None:
    """('AA', 'AA-') for 'AA-/Stable, AA/Stable': the lowest rating any agency gives, and its series; None outside A to AAA."""
    found = _RATING.findall((rating_text or "").upper().replace("BBB", "").replace("BB", ""))
    if not found or re.search(r"\b(BBB|BB|B|C|D)[+-]?\b", (rating_text or "").upper()):
        return None
    rank = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-"]
    worst = max(found, key=rank.index)
    return ("AAA" if worst == "AAA" else "AA" if worst.startswith("AA") else "A"), worst


def bond_names() -> dict[str, str]:
    """Bond symbol -> issuer name, from NSE's list of debt securities."""
    from stock_research import news
    df = pd.read_csv(io.BytesIO(news._fetch("https://nsearchives.nseindia.com/content/equities/DEBT.csv")), index_col=False)
    df.columns = [c.strip() for c in df.columns]
    return dict(zip(df["SYMBOL"].astype(str).str.strip(), df["NAME OF COMPANY"].astype(str).str.strip()))


def _traded_bonds() -> list[dict]:
    from stock_research import ipo
    d = ipo._get("/api/liveBonds-traded-on-cm?type=bonds")
    return d.get("data", d) if isinstance(d, dict) else d


def bonds(slab: float, gsec: float | None, rows_fn=None, names_fn=None, today: date | None = None, n: int = BOND_TOP) -> dict[str, list[dict]]:
    today, names = today or date.today(), (names_fn or bond_names)()
    groups: dict[str, list[dict]] = {s: [] for s in SERIES}
    for r in (rows_fn or _traded_bonds)():
        s = series_of(r.get("credit_rating") or "")
        price, coupon, face, traded = _num(r.get("ltP")), _num(r.get("coupr")), _num(r.get("face_value")), _num(r.get("trdValcsv"))
        try:
            matures = datetime.strptime(r["maturity_date"], "%d-%b-%Y").date()
        except (KeyError, TypeError, ValueError):
            continue
        years = (matures - today).days / 365.25
        if not s or not price or not face or coupon is None or years < 0.25 or (traded or 0) < BOND_MIN_TRADED:
            continue
        since_last = 1 - (years % 1)                    # share of the year since the last yearly coupon
        accrued = face * coupon / 100 * since_last if years % 1 > 1e-6 else 0.0
        # the exchange quotes the clean price; the buyer also pays the interest built up since the last coupon
        y = fixed_income.ytm(fixed_income.Bond(kind="corporate", face=face, coupon_pct=coupon, price=price + accrued, years=years, freq=1))
        if y is None or y <= 0 or y > BOND_MAX_YTM:
            continue
        series, rating = s
        spread = y - gsec if gsec else None
        good = spread is not None and spread >= BOND_SPREAD[series]
        call = ("Buy a small part" if series == "A" else "Buy") if good else "Wait"
        groups[series].append({"symbol": r["symbol"], "name": names.get(r["symbol"], r["symbol"]), "rating": rating,
                               "agencies": r.get("rating_agency") or "", "coupon": coupon / 100, "ytm": y, "after_tax": after_tax(y * 100, slab),
                               "spread": spread, "matures": matures, "years": years, "price": price, "face": face, "traded": traded,
                               "minimum": price + accrued,          # the smallest buy on the exchange: one bond, with built-up interest
                               "call": call})
    best: dict = {}
    for k, g in groups.items():                         # one bond per borrower, so the list shows different borrowers
        seen, best[k] = set(), []
        for b in sorted(g, key=lambda x: -x["after_tax"]):
            if b["name"] not in seen:
                seen.add(b["name"]); best[k].append(b)
        best[k] = best[k][:n]
    return best
