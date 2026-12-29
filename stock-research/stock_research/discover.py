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
from datetime import date, datetime, timedelta

import pandas as pd

from stock_research import fixed_income, fund_rank, verdict
from stock_research.bond_research import after_tax
from stock_research.nse_data import _num

TOP = 5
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
    if n is None:                                       # the full list: young funds too, listed but not ranked
        out += [{"name": y["name"], "code": y["code"], "rank": None, "of": r["count"], "score": None, "return_3y": None,
                 "worst_fall": None, "call": "Too new to rank", "hold": ""} for y in r.get("young") or []]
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
        lock = s.years if s.lock_years is None else s.lock_years
        out.append({"key": s.key, "name": s.name, "rate": s.rate, "after_tax": s.rate * (1 if s.tax_free else 1 - slab / 100 * 1.04),
                    "years": s.years, "lock": years_text(lock) if lock else "none (withdraw any time)", "tax_free": s.tax_free,
                    "who": s.who, "call": v["call"]})
    return sorted(out, key=lambda r: -r["after_tax"])


SGB_MIN_TRADED = 1e5          # ₹1 lakh traded on the day, as for bonds: below this the price may be old
_MONTHS = {m: m.title() for m in ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")} | {
    "D": "Dec", "DE": "Dec", "MR": "Mar", "N": "Nov", "NV": "Nov", "OC": "Oct", "F": "Feb", "FE": "Feb", "S": "Sep", "SE": "Sep",
    "AU": "Aug", "AP": "Apr", "MY": "May"}       # NSE's short codes; J and JU (Jan, Jun or Jul) are not guessed


def sgbs(get=None, today: date | None = None) -> dict:
    """{'day', 'rows'}: every Sovereign Gold Bond traded on NSE on the last trading day (series GB in NSE's daily file), with its
    closing price, money traded and maturity read from the symbol (SGBAPR28I: April 2028). They pay 2.5% a year on the issue price
    and are tax-free if held to maturity."""
    import csv
    from stock_research import nse_data
    if get is None:
        from stock_research import news
        get = lambda url: news._nse(url, False)
    today = today or date.today()
    error = None
    for back in range(0, 8):                            # the newest file NSE has published (today's, after the close)
        day = today - timedelta(days=back)
        if day.weekday() >= 5:
            continue
        try:
            data = get(nse_data.ARCHIVE.format(stamp=day.strftime("%d%m%Y")))
        except Exception as exc:
            error = exc
            continue
        rows = []
        for r in csv.DictReader(io.StringIO(data.decode("utf-8", "replace")), skipinitialspace=True):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            if r.get("SERIES") != "GB" or r.get("DATE1") != day.strftime("%d-%b-%Y"):
                continue
            m = re.match(r"SGB([A-Z]{1,3})(\d{2})", r["SYMBOL"])
            traded = (_num(r.get("TURNOVER_LACS")) or 0.0) * 1e5
            rows.append({"symbol": r["SYMBOL"], "price": _num(r.get("CLOSE_PRICE")), "traded": traded, "thin": traded < SGB_MIN_TRADED,
                         "matures": f"{_MONTHS[m.group(1)]} 20{m.group(2)}" if m and m.group(1) in _MONTHS else None})
        if rows:
            return {"day": day, "rows": rows}
        error = None                                    # a file was read: an empty list is a real answer
    if error is not None:
        raise error
    return {"day": None, "rows": []}


# ---------------------------------------------------------------- ETFs

def etfs(rows_fn=None) -> list[dict]:
    """Every ETF NSE lists, each with its group (broad, sector, gold, silver, international, debt) and the call its own page gives.
    Thin ones (under ₹1 crore traded today) are kept and marked: their call says why not to buy. Best 1-year return first within
    each group; NSE's 0 (no 1-year figure) goes last."""
    from stock_research import market_data
    out = []
    for r in (rows_fn or market_data._nse_etf_rows)():
        price, nav, traded = _num(r.get("ltP")), _num(r.get("nav")), _num(r.get("trdVal"))
        info = {"price": price, "nav": nav, "premium": price / nav - 1 if nav and price else None, "underlying": r.get("assets") or ""}
        v = verdict.etf_decide({"name": r["symbol"], "kind": "etf", "turnover": traded or 0.0, "etf": info}, [])
        ret = _num(r.get("perChange365d"))
        out.append({"symbol": r["symbol"], "group": v["type"], "tracks": info["underlying"], "price": price, "nav": nav,
                    "premium": info["premium"], "return_1y": ret / 100 if ret else None, "traded": traded or 0.0,
                    "thin": (traded or 0.0) < verdict.MIN_TURNOVER, "call": v["call"], "hold": v["hold"]})
    return sorted(out, key=lambda x: (x["group"], x["return_1y"] is None, -(x["return_1y"] or 0)))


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
    rating_text = re.sub(r"\+\++", "+", rating_text or "")          # NSE's data sometimes has 'AA++': read as AA+
    found = _RATING.findall(rating_text.upper().replace("BBB", "").replace("BB", ""))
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


def bonds(slab: float, gsec: float | None, rows_fn=None, names_fn=None, today: date | None = None) -> dict:
    """{'rows': every A, AA and AAA bond traded on NSE today, best after-tax yield first within each series;
    'left_out': counts of those not shown and why}. Thin ones (under ₹1 lakh traded: the price may be days old) are kept, marked,
    and a Wait; those with no trade today are listed last with no price. Bonds maturing within 3 months and yields above 20% (stale
    price or an expected default) are left out."""
    today, names = today or date.today(), (names_fn or bond_names)()
    out, left = [], {"below_a": 0, "unrated": 0, "high_yield": 0, "no_yield": 0, "maturing": 0, "no_maturity": 0, "no_coupon": 0}
    for r in (rows_fn or _traded_bonds)():
        text = (r.get("credit_rating") or "").strip()
        s = series_of(text)
        if not s:
            left["unrated" if not text or text in ("-", "NA") else "below_a"] += 1
            continue
        price, face, traded = _num(r.get("ltP")), _num(r.get("face_value")), _num(r.get("trdValcsv")) or 0.0
        coupon = _num(str(r.get("coupr") or "").rstrip("%"))           # NSE sometimes writes '10.27%'
        try:
            matures = datetime.strptime(r["maturity_date"], "%d-%b-%Y").date()
        except (KeyError, TypeError, ValueError):
            left["no_maturity"] += 1
            continue
        years = (matures - today).days / 365.25
        if years < 0.25:
            left["maturing"] += 1
            continue
        if price and traded and coupon is None:          # traded, but NSE gives no coupon: no yield can be worked out
            left["no_coupon"] += 1
            continue
        if not price or not face or coupon is None:     # no trade today: listed without a price, so no yield to work out
            series, rating = s
            out.append({"symbol": r["symbol"], "name": names.get(r["symbol"], r["symbol"]), "series": series, "rating": rating,
                        "agencies": r.get("rating_agency") or "", "coupon": None if coupon is None else coupon / 100, "ytm": None,
                        "after_tax": None, "spread": None, "matures": matures, "years": years, "price": None, "face": face,
                        "traded": 0.0, "thin": True, "no_trade": True, "minimum": None, "call": "Wait"})
            continue
        since_last = 1 - (years % 1)                    # share of the year since the last yearly coupon
        accrued = face * coupon / 100 * since_last if years % 1 > 1e-6 else 0.0
        # the exchange quotes the clean price; the buyer also pays the interest built up since the last coupon
        y = fixed_income.ytm(fixed_income.Bond(kind="corporate", face=face, coupon_pct=coupon, price=price + accrued, years=years, freq=1))
        if y is None or y <= 0:
            left["no_yield"] += 1
            continue
        if y > BOND_MAX_YTM:
            left["high_yield"] += 1
            continue
        series, rating = s
        spread = y - gsec if gsec else None
        thin = traded < BOND_MIN_TRADED
        good = spread is not None and spread >= BOND_SPREAD[series] and not thin
        call = ("Buy a small part" if series == "A" else "Buy") if good else "Wait"
        out.append({"symbol": r["symbol"], "name": names.get(r["symbol"], r["symbol"]), "series": series, "rating": rating,
                    "agencies": r.get("rating_agency") or "", "coupon": coupon / 100, "ytm": y, "after_tax": after_tax(y * 100, slab),
                    "spread": spread, "matures": matures, "years": years, "price": price, "face": face, "traded": traded,
                    "thin": thin, "no_trade": False, "minimum": price + accrued,          # the smallest buy on the exchange: one bond, with built-up interest
                    "call": call})
    order = {k: i for i, k in enumerate(SERIES)}
    return {"rows": sorted(out, key=lambda b: (b["no_trade"], order[b["series"]], -(b["after_tax"] or 0))), "left_out": left}
