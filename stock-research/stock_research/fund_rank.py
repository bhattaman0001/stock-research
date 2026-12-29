"""Fund ranking: every Direct-Growth fund in an AMFI category, scored on what an investor actually lived through, best first.

Parts (each section below keeps its own notes):
  universe: which funds are in a category, read from AMFI's daily NAV file (it lists every scheme under its category heading).
  history: each fund's daily NAVs from mfapi.in, kept in research.db and refreshed once a week.
  metrics: SIP return (XIRR), Sortino, worst fall, consistency against the category, 3- and 5-year yearly returns.
  ranking: the metrics turned into a 0-100 score inside the category; the top funds feed the planner.

Run: python -m stock_research.fund_rank "Flexi Cap"
"""

import json
import threading
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from stock_research import news, products, storage


# ====================================================================================================
# universe
# AMFI's NAVAll.txt lists schemes under headings like "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)". The same category appears
# under two spellings ("Equity Scheme - ..." and "Equity Schemes - ..."), so each category below is a pattern on the heading.
# ====================================================================================================

# (pattern on the heading's part after the dash, label), checked in order within each family. AMFI uses two namings side by side
# (SEBI's 2017 one and the newer one: "Short Duration Fund" and "Short Term Fund"); both map to the same label.
_FAMILY = (("exchange traded|\\betf\\b", None), ("index fund", "index"), ("fund of funds|\\bfof\\b", "fof"), ("life cycle", "life"),
           ("solution oriented|retirement|children", "solution"), ("hybrid", "hybrid"), ("equity", "equity"), ("debt|income", "debt"))
_LABELS = {
    "equity": [("elss", "ELSS (tax saving)"), ("large & mid cap", "Large & Mid Cap"), ("large cap", "Large Cap"), ("mid cap", "Mid Cap"),
               ("small cap", "Small Cap"), ("flexi cap", "Flexi Cap"), ("multi cap", "Multi Cap"), ("focused", "Focused"),
               ("value", "Value"), ("contra", "Contra"), ("dividend yield", "Dividend Yield"), ("sectoral|thematic", "Sectoral / Thematic")],
    "hybrid": [("aggressive", "Aggressive Hybrid"), ("conservative", "Conservative Hybrid"), ("balanced advantage|dynamic asset", "Balanced Advantage"),
               ("balanced hybrid", "Balanced Hybrid"), ("equity savings", "Equity Savings"), ("multi asset", "Multi Asset Allocation"),
               ("arbitrage", "Arbitrage")],
    "debt": [("10.?year|constant", "Gilt (10-year constant)"), ("gilt", "Gilt"), ("overnight", "Overnight"), ("liquid", "Liquid"),
             ("money market", "Money Market"), ("ultra short to short|low duration", "Low Duration"), ("ultra short", "Ultra Short Duration"),
             ("medium to long", "Medium to Long Duration"), ("medium", "Medium Duration"), ("long", "Long Duration"),
             ("short", "Short Duration Debt"), ("dynamic", "Dynamic Bond"), ("floating|floater", "Floater"), ("banking and psu", "Banking and PSU"),
             ("corporate bond", "Corporate Bond"), ("credit risk", "Credit Risk"), ("sectoral", "Debt (sector)")],
    "solution": [("retirement", "Retirement"), ("children", "Children's")],
}
DEBT_INDEX = re.compile(r"\b(sdl|g-?sec|gilt|bond|debt|t-?bill|target maturity|money market|liquid|overnight)\b", re.I)
NIFTY50 = re.compile(r"nifty ?50 index(?! ?equal)", re.I)


def category(heading: str, name: str = "") -> str | None:
    """The label one fund belongs to, from its AMFI heading (inside 'Open Ended Schemes(...)', or mfapi's category text) and its
    name; None for ETFs (their own tab) and headings that fit no family."""
    low = (heading or "").lower()
    family = next((f for pat, f in _FAMILY if re.search(pat, low)), "none")
    if family in (None, "none"):
        return None
    if family == "index":                               # the heading decides; the name only for the generic 'Index Funds' heading
        if "hybrid" in low:
            return "Index Funds (hybrid)"
        if "equity" in low:
            return "Index Funds (equity)"
        return "Index Funds (debt)" if "debt" in low or DEBT_INDEX.search(name or "") else "Index Funds (equity)"
    if family == "fof":
        return "Fund of Funds (overseas)" if "overseas" in low else "Fund of Funds (domestic)"
    if family == "life":
        return "Life Cycle"
    tail = low.split(" - ", 1)[-1]
    return next((label for pat, label in _LABELS[family] if re.search(pat, tail)), f"{family.title()} (other)")   # never dropped


def categories(text: str | None = None) -> list[str]:
    """Every label with at least one open-ended Direct-Growth fund in AMFI's list today, sorted. Nifty 50 Index (a name filter
    inside equity index funds, used for a single fund's place) is not listed, so no fund appears twice."""
    return sorted({c for c, _ in _direct_growth(text)})


def _direct_growth(text: str | None = None):
    """(label, {code, name}) for every open-ended Direct-Growth scheme; IDCW (dividend) options and Regular plans are left out."""
    current = None
    for line in (text if text is not None else _navall_text()).splitlines():
        line = line.strip()
        if m := HEADING.match(line):
            current = m.group(1)
            continue
        if line.endswith(")") and "Schemes" in line and ";" not in line:          # a closed-ended or interval heading
            current = None
            continue
        parts = line.split(";")
        if current is None or len(parts) < 6 or not parts[0].strip().isdigit():
            continue
        name = parts[3].strip()
        plan, option = (parts[4].lower(), parts[5].lower()) if len(parts) >= 8 else (name.lower(), name.lower())
        if "direct" not in plan or "growth" not in option or "idcw" in option:
            continue
        label = category(current, name)
        if label:
            yield label, {"code": int(parts[0]), "name": name}


HEADING = re.compile(r"^Open Ended Schemes\s*\((.*)\)\s*$")
_navall: dict = {}


def _navall_text(get=None) -> str:
    if get:
        return get(news.AMFI_NAV_URL).decode("utf-8", "ignore")
    if not _navall or (datetime.now() - _navall["at"]).total_seconds() > 6 * 3600:
        _navall.update(at=datetime.now(), text=news._fetch(news.AMFI_NAV_URL).decode("utf-8", "ignore"))
    return _navall["text"]


def universe(category_label: str, get=None) -> list[dict]:
    """Every Direct-Growth scheme in one category: [{code, name}]."""
    text = _navall_text(get)
    out, seen = [], set()
    for label, f in _direct_growth(text):
        hit = (label == "Index Funds (equity)" and NIFTY50.search(f["name"])) if category_label == "Nifty 50 Index" else label == category_label
        if hit and f["code"] not in seen:
            seen.add(f["code"])
            out.append(f)
    return out


# ====================================================================================================
# history
# Daily NAVs per fund, kept in research.db (table fund_nav) so a category is downloaded once a week, not on every question.
# ====================================================================================================

REFRESH_DAYS = 7
_SCHEMA = """
CREATE TABLE IF NOT EXISTS fund_nav (code INTEGER, date TEXT, nav REAL, PRIMARY KEY (code, date));
CREATE TABLE IF NOT EXISTS fund_meta (code INTEGER PRIMARY KEY, name TEXT, house TEXT, category TEXT, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS fund_rank (category TEXT PRIMARY KEY, computed_at TEXT, rows TEXT);
CREATE TABLE IF NOT EXISTS fund_young (category TEXT PRIMARY KEY, rows TEXT);
"""


def _connect():
    return storage.connect(_SCHEMA)


def history(code: int, get=None, force: bool = False) -> pd.Series:
    """Daily NAV for one fund as a Series indexed by date (oldest first). Downloaded when missing or older than a week."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT fetched_at FROM fund_meta WHERE code=?", (code,)).fetchone()
        fresh = row and datetime.fromisoformat(row[0]) > datetime.now() - timedelta(days=REFRESH_DAYS)
        if force or get or not fresh:
            try:
                raw = (get or products._get)(f"{products.API}/{code}")
                data = [(datetime.strptime(r["date"], "%d-%m-%Y").strftime("%Y-%m-%d"), float(r["nav"])) for r in raw.get("data") or []
                        if float(r["nav"]) > 0]
            except Exception:
                data, raw = [], {}
            meta = raw.get("meta") or {}
            if data:                                    # an empty or failed download keeps the prices already saved
                with conn:
                    conn.execute("DELETE FROM fund_nav WHERE code=?", (code,))
                    conn.executemany("INSERT OR REPLACE INTO fund_nav VALUES (?,?,?)", [(code, d, v) for d, v in data])
                    conn.execute("INSERT OR REPLACE INTO fund_meta VALUES (?,?,?,?,?)", (code, meta.get("scheme_name", ""),
                                 meta.get("fund_house", ""), meta.get("scheme_category", ""), datetime.now().isoformat(timespec="seconds")))
        rows = conn.execute("SELECT date, nav FROM fund_nav WHERE code=? ORDER BY date", (code,)).fetchall()
    return pd.Series([v for _, v in rows], index=pd.to_datetime([d for d, _ in rows]), name=code, dtype=float)


def meta(code: int) -> dict:
    """{'name', 'house', 'category'} as mfapi.in gave them (downloads the history first if it is not stored)."""
    history(code)
    with closing(_connect()) as conn:
        row = conn.execute("SELECT name, house, category FROM fund_meta WHERE code=?", (code,)).fetchone()
    return {"name": row[0], "house": row[1], "category": row[2]} if row else {}


def monthly(nav: pd.Series) -> pd.Series:
    """Month-end NAVs (the last published NAV of each month)."""
    return nav.resample("ME").last().dropna()


# ====================================================================================================
# metrics
# All worked out on the last 5 years (or what there is, at least 3). Returns are after the fund's own fees (NAVs already are).
# ====================================================================================================

MIN_YEARS = 3.0
WINDOW_YEARS = 5
RISK_FREE = 0.065          # yearly; roughly a 1-year government bill, the bar a fund's extra risk has to beat


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """The yearly rate that makes the cash flows (money in negative, money out positive) add up to zero, by bisection."""
    if not flows or all(f >= 0 for _, f in flows) or all(f <= 0 for _, f in flows):
        return None
    t0 = flows[0][0]
    def npv(r):
        return sum(f / (1 + r) ** ((d - t0).days / 365.25) for d, f in flows)
    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def sip_xirr(nav: pd.Series, years: int = 3, monthly_amount: float = 10000.0) -> float | None:
    """What a monthly SIP over the last `years` actually earned a year: one buy on each month's first NAV, valued at the latest NAV."""
    end = nav.index[-1]
    start = end - pd.DateOffset(years=years)
    if nav.index[0] > start:
        return None
    buys = nav[nav.index >= start].groupby(nav[nav.index >= start].index.to_period("M")).head(1)
    units = sum(monthly_amount / v for v in buys.values)
    flows = [(d.date(), -monthly_amount) for d in buys.index] + [(end.date(), units * nav.iloc[-1])]
    return xirr(flows)


def cagr(nav: pd.Series, years: int) -> float | None:
    end = nav.index[-1]
    past = nav[nav.index <= end - pd.DateOffset(years=years)]
    if past.empty:
        return None
    span = (end - past.index[-1]).days / 365.25
    return (nav.iloc[-1] / past.iloc[-1]) ** (1 / span) - 1 if span > 0 else None


def max_drawdown(nav: pd.Series) -> float:
    """The biggest fall from a high, as a negative fraction (-0.35 = fell 35% from its peak)."""
    return float((nav / nav.cummax() - 1).min())


def sortino(m: pd.Series) -> float | None:
    """Yearly return above the risk-free rate, per unit of downside swing (only the falling months count as risk)."""
    r = m.pct_change().dropna()
    if len(r) < 12:
        return None
    excess = r - RISK_FREE / 12
    down = np.sqrt((np.minimum(excess, 0) ** 2).mean()) * math.sqrt(12)
    return float(excess.mean() * 12 / down) if down > 0 else None


def metrics(nav: pd.Series) -> dict | None:
    """The numbers one fund is judged on, or None when it has less than 3 years of history."""
    if nav.empty or (nav.index[-1] - nav.index[0]).days / 365.25 < MIN_YEARS:
        return None
    recent = nav[nav.index >= nav.index[-1] - pd.DateOffset(years=WINDOW_YEARS)]
    return {"sip_xirr": sip_xirr(nav, 3), "sortino": sortino(monthly(recent)), "max_drawdown": max_drawdown(recent),
            "cagr3": cagr(nav, 3), "cagr5": cagr(nav, 5), "as_of": str(nav.index[-1].date()),
            "years": round((nav.index[-1] - nav.index[0]).days / 365.25, 1)}


def consistency(monthlies: dict[int, pd.Series]) -> dict[int, float]:
    """For each fund: the share of rolling 1-year periods (one per month, last 3 years) in which it beat the category's median fund."""
    rolling = pd.DataFrame({c: m.pct_change(12) for c, m in monthlies.items()}).dropna(how="all")
    rolling = rolling[rolling.index >= rolling.index.max() - pd.DateOffset(years=3)]
    median = rolling.median(axis=1)
    return {c: float((rolling[c] > median)[rolling[c].notna()].mean()) for c in rolling if rolling[c].notna().sum() >= 12}


# ====================================================================================================
# ranking
# Each metric is turned into a percentile inside the category (1.0 = best of all), then weighted. SIP return counts most: it is what
# a monthly investor really earned. Sortino and worst fall reward a smoother ride; consistency rewards beating peers year after year.
# ====================================================================================================

WEIGHTS = {"sip_xirr": 0.35, "sortino": 0.25, "max_drawdown": 0.20, "consistency": 0.20}
CACHE_DAYS = 7


def score(rows: list[dict]) -> list[dict]:
    """Add 'score' (0-100) and 'rank' to each row, best first. A missing metric scores as the category's middle."""
    df = pd.DataFrame(rows)
    total = pd.Series(0.0, index=df.index)
    for k, w in WEIGHTS.items():
        pct = df[k].rank(pct=True) if k in df and df[k].notna().any() else pd.Series(0.5, index=df.index)
        total += w * pct.fillna(0.5)
    df["score"] = (total * 100).round(0)
    df = df.sort_values(["score", "sip_xirr"], ascending=False).reset_index(drop=True)
    df["rank"] = df.index + 1
    return json.loads(df.to_json(orient="records"))


def saved_categories() -> list[str]:
    """The categories ranked and saved before: the list to show when AMFI cannot be reached."""
    with closing(_connect()) as conn:
        return sorted(r[0] for r in conn.execute("SELECT category FROM fund_rank"))


def _young(conn, category: str) -> list[dict]:
    row = conn.execute("SELECT rows FROM fund_young WHERE category=?", (category,)).fetchone()
    return json.loads(row[0]) if row else []


def cached(category: str) -> dict | None:
    """The saved ranking of a category whatever its age (rank_category refreshes it), or None if never ranked. 'young': funds with
    under 3 years of prices, listed but not ranked."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT computed_at, rows FROM fund_rank WHERE category=?", (category,)).fetchone()
        young = _young(conn, category)
    if not row:
        return None
    rows = json.loads(row[1])
    return {"category": category, "computed_at": row[0], "count": len(rows), "rows": rows, "young": young}


def rank_category(category: str, get=None, navall_get=None, force: bool = False, workers: int = 8) -> dict:
    """{'category', 'computed_at', 'count', 'rows': [...best first]}. Cached for a week in research.db."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT computed_at, rows FROM fund_rank WHERE category=?", (category,)).fetchone()
    if row and not (force or get) and datetime.fromisoformat(row[0]) > datetime.now() - timedelta(days=CACHE_DAYS):
        return cached(category)
    funds = universe(category, navall_get)
    if not funds:
        raise ValueError(f"No Direct-Growth funds found under '{category}' in AMFI's list.")

    def one(f):
        try:
            return f, history(f["code"], get)
        except Exception:
            return f, pd.Series(dtype=float)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        loaded = list(pool.map(one, funds))
    # mfapi refuses some of many parallel downloads: those with no prices are tried once more, one at a time
    loaded = [one(f) if nav.empty else (f, nav) for f, nav in loaded]
    rows, monthlies, young, failed = [], {}, [], []
    for f, nav in loaded:
        m = metrics(nav)
        if m:
            rows.append({"code": f["code"], "name": f["name"], **m})
            monthlies[f["code"]] = monthly(nav[nav.index >= nav.index[-1] - pd.DateOffset(years=WINDOW_YEARS)])
        elif len(nav):                                  # under 3 years of prices: listed, not ranked
            young.append({"code": f["code"], "name": f["name"], "years": round((nav.index[-1] - nav.index[0]).days / 365.25, 1)})
        else:                                           # no prices could be read: neither ranked nor called young
            failed.append(f["code"])
    if not rows and not young:
        raise ValueError(f"No prices could be read for any fund in '{category}': the saved ranking is kept.")
    cons = consistency(monthlies) if monthlies else {}
    for r in rows:
        r["consistency"] = cons.get(r["code"])
    ranked = score(rows) if rows else []
    now = datetime.now().isoformat(timespec="seconds")
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO fund_rank VALUES (?,?,?)", (category, now, json.dumps(ranked)))
        conn.execute("INSERT OR REPLACE INTO fund_young VALUES (?,?)", (category, json.dumps(young)))
    return {"category": category, "computed_at": now, "count": len(ranked), "rows": ranked, "young": young, "failed": failed,
            "skipped": len(young)}








_rank_lock = threading.Lock()
_rank_job: dict = {"running": False, "done": 0, "total": 0, "current": "", "failed": {}}


def rank_all(cats=None, rank_fn=None) -> None:
    """Rank every category again, one at a time (about a minute each); a category that fails is named and the rest go on."""
    cats = list(cats if cats is not None else categories())
    rank_fn = rank_fn or rank_category
    _rank_job.update(total=len(cats), done=0, failed={})
    for n, cat in enumerate(cats):
        _rank_job.update(done=n, current=cat)
        try:
            rank_fn(cat, force=True)
        except Exception as exc:
            _rank_job["failed"][cat] = type(exc).__name__
    _rank_job.update(done=len(cats), current="")


def rank_all_start(**kw) -> bool:
    """rank_all in the background; False when a ranking job is already running."""
    with _rank_lock:
        if _rank_job["running"]:
            return False
        _rank_job.update(running=True, done=0, total=0, current="", failed={})

    def work():
        try:
            rank_all(**kw)
        finally:
            _rank_job["running"] = False
    threading.Thread(target=work, name="fund-rank-all", daemon=True).start()
    return True


def rank_all_status() -> dict:
    return dict(_rank_job, failed=dict(_rank_job["failed"]))


def category_of(amfi_category: str) -> str | None:
    """Which ranked category a fund's own AMFI category text (from mfapi.in) belongs to, if any."""
    return category(amfi_category)


def position(code: int, amfi_category: str, name: str = "") -> dict | None:
    """Where one fund stands in its category: {'category', 'rank', 'count', 'score', 'row', 'best'}, or None if not ranked."""
    label = "Nifty 50 Index" if NIFTY50.search(name or "") else category(amfi_category, name)
    if not label:
        return None
    r = rank_category(label)
    for row in r["rows"]:
        if row["code"] == code:
            return {"category": label, "rank": row["rank"], "count": r["count"], "score": row["score"], "row": row, "best": r["rows"][0]}
    return {"category": label, "rank": None, "count": r["count"], "score": None, "row": None, "best": r["rows"][0]}


def rank_lines(pos: dict) -> list[str]:
    """Plain fact lines about a fund's place in its category, for the chat model."""
    out = []
    if pos["rank"]:
        r = pos["row"]
        out.append(f"Rank in its category ({pos['category']}, Direct-Growth funds with 3+ years of history): #{pos['rank']} of {pos['count']}, "
                   f"score {pos['score']:.0f}/100 (SIP return 35%, Sortino 25%, worst fall 20%, beating the category median 20%).")
        out.append(_metric_line("This fund", r))
    else:
        out.append(f"Not ranked in {pos['category']}: less than {MIN_YEARS:g} years of NAV history.")
    if pos["best"] and (not pos["row"] or pos["best"]["code"] != pos["row"]["code"]):
        out.append(_metric_line(f"Best in {pos['category']}: {pos['best']['name']}", pos["best"]))
    return out


def _metric_line(who: str, r: dict) -> str:
    def p(x):
        return "n/a" if x is None else f"{x:.1%}"
    parts = [f"3-year SIP return {p(r.get('sip_xirr'))} a year", f"3-year return {p(r.get('cagr3'))} a year", f"5-year {p(r.get('cagr5'))} a year",
             f"worst fall in 5 years {p(r.get('max_drawdown'))}"]
    if r.get("sortino") is not None:
        parts.append(f"Sortino {r['sortino']:.2f}")
    if r.get("consistency") is not None:
        parts.append(f"beat the category median in {r['consistency']:.0%} of rolling years")
    return f"{who}: " + "; ".join(parts) + "."


if __name__ == "__main__":
    cat = sys.argv[1] if len(sys.argv) > 1 else "Flexi Cap"
    res = rank_category(cat, force="--force" in sys.argv)
    print(f"{cat}: {res['count']} funds ranked ({res['computed_at']})")
    for r in res["rows"][:10]:
        print(f"#{r['rank']:>2} {r['score']:>4.0f}  SIP {r['sip_xirr'] or 0:6.1%}  fall {r['max_drawdown']:6.1%}  {r['name']}")
