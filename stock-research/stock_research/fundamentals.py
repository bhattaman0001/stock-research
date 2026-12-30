"""Fundamentals: statements, ratios and growth, and the quality score with red flags.

Parts (each section below keeps its own notes):
  fundamentals: Fundamentals: statements stored from yfinance, ratios and growth, plus the bank and REIT specific metrics.
  scoring: Quality scores and red flags (separate tables for operating companies, banks and REITs) and the fundamentals report.
"""

import logging
import sqlite3
from contextlib import closing
from datetime import date

import numpy as np
import pandas as pd
import yfinance as yf

from stock_research import sources
from stock_research import config, market_data


# ====================================================================================================
# fundamentals
# Fundamentals: statements stored from yfinance, ratios and growth, plus the bank and REIT specific metrics.
#
# python -m stock_research.fundamentals [SYMBOL ...]      (download statements)
# ====================================================================================================

# ---------------------------------------------------------------- storage

_SCHEMA = """
CREATE TABLE IF NOT EXISTS statements (
    symbol TEXT, statement TEXT, item TEXT, period_end TEXT, value REAL, source TEXT, fetched_at TEXT,
    PRIMARY KEY (symbol, statement, item, period_end));
CREATE TABLE IF NOT EXISTS info (
    symbol TEXT, key TEXT, value_num REAL, value_text TEXT, source TEXT, fetched_at TEXT,
    PRIMARY KEY (symbol, key, fetched_at));
CREATE TABLE IF NOT EXISTS dividends (
    symbol TEXT, ex_date TEXT, amount REAL, source TEXT, fetched_at TEXT,
    PRIMARY KEY (symbol, ex_date));
CREATE TABLE IF NOT EXISTS metrics (
    symbol TEXT, metric TEXT, value REAL, basis TEXT, source TEXT, computed_at TEXT,
    PRIMARY KEY (symbol, metric));
"""


def _connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.executescript(_SCHEMA)
    return conn


def save_statement(symbol: str, statement: str, df: pd.DataFrame, source: str) -> int:
    if df is None or df.empty:
        return 0
    today = date.today().isoformat()
    rows = [(symbol, statement, str(item), pd.Timestamp(str(col)).strftime("%Y-%m-%d"), float(v), source, today)
            for item in df.index for col, v in df.loc[item].items() if pd.notna(v)]
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO statements VALUES (?,?,?,?,?,?,?)", rows)
    return len(rows)


def load_statement(symbol: str, statement: str) -> pd.DataFrame:
    """Rows = line items, columns = fiscal period end (ascending)."""
    with closing(_connect()) as conn:
        df = pd.read_sql_query("SELECT item, period_end, value FROM statements WHERE symbol=? AND statement=?",
                               conn, params=(symbol, statement))
    if df.empty:
        return pd.DataFrame()
    wide = df.pivot(index="item", columns="period_end", values="value")
    wide.columns = pd.to_datetime(wide.columns)
    return wide.sort_index(axis=1)


def save_info(symbol: str, values: dict, source: str) -> int:
    today = date.today().isoformat()
    rows = [(symbol, k, float(v) if isinstance(v, (int, float)) else None,
             str(v) if not isinstance(v, (int, float)) else None, source, today)
            for k, v in values.items() if v is not None]
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO info VALUES (?,?,?,?,?,?)", rows)
    return len(rows)


def load_info(symbol: str) -> dict:
    """Latest snapshot value per key."""
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT key, value_num, value_text, fetched_at FROM info WHERE symbol=? "
                            "ORDER BY fetched_at", (symbol,)).fetchall()
    out = {}
    for key, num, text, _ in rows:        # ascending, so later snapshots overwrite earlier ones
        out[key] = num if num is not None else text
    return out


def save_metrics(symbol: str, rows: list[dict]) -> None:
    today = date.today().isoformat()
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM metrics WHERE symbol=?", (symbol,))
        conn.executemany("INSERT INTO metrics VALUES (?,?,?,?,?,?)",
                         [(symbol, r["metric"], r["value"], r["basis"], r["source"], today) for r in rows])


def save_dividends(symbol: str, divs: pd.Series, source: str) -> int:
    if divs is None or len(divs) == 0:
        return 0
    today = date.today().isoformat()
    rows = [(symbol, pd.Timestamp(str(i)).strftime("%Y-%m-%d"), float(v), source, today) for i, v in divs.items()]
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO dividends VALUES (?,?,?,?,?)", rows)
    return len(rows)


def load_dividends(symbol: str) -> pd.Series:
    """Per-unit/share payouts by ex-date, ascending."""
    with closing(_connect()) as conn:
        df = pd.read_sql_query("SELECT ex_date, amount FROM dividends WHERE symbol=? ORDER BY ex_date",
                               conn, params=(symbol,), parse_dates=["ex_date"], index_col="ex_date")
    return df["amount"]


def load_metrics(symbol: str) -> list[dict]:
    """The metrics saved by fundamentals.report, with basis and source."""
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT metric, value, basis, source, computed_at FROM metrics WHERE symbol=? ORDER BY metric", (symbol,)).fetchall()
    return [{"metric": m, "value": v, "basis": b, "source": s, "computed_at": c} for m, v, b, s, c in rows]


# ---------------------------------------------------------------- download

log = logging.getLogger(__name__)

INFO_KEYS = ["trailingPE", "forwardPE", "priceToBook", "enterpriseToEbitda", "marketCap", "enterpriseValue",
             "heldPercentInsiders", "heldPercentInstitutions", "sector", "industry", "trailingEps",
             "returnOnEquity", "debtToEquity", "dividendYield", "sharesOutstanding"]
SOURCE = "yfinance"


@sources.track("yahoo")
def fetch_fundamentals(symbol: str) -> dict:
    t = yf.Ticker(config.yahoo_ticker(symbol))
    n = {
        "income": save_statement(symbol, "income", t.financials, f"{SOURCE}.financials"),
        "balance": save_statement(symbol, "balance", t.balance_sheet, f"{SOURCE}.balance_sheet"),
        "cashflow": save_statement(symbol, "cashflow", t.cashflow, f"{SOURCE}.cashflow"),
    }
    n["dividends"] = save_dividends(symbol, t.dividends.tz_localize(None), f"{SOURCE}.dividends")
    info = t.info or {}
    n["info"] = save_info(symbol, {k: info.get(k) for k in INFO_KEYS}, f"{SOURCE}.info")
    return n


# ---------------------------------------------------------------- ratios and growth

KIND_BY_SECTOR = {"Banking": "bank", "REIT": "reit"}      # everything else is an operating company
NOT_COMPARABLE = set(KIND_BY_SECTOR)      # debt/ROCE-style ratios mislead for lenders and trusts


def kind_of(sector: str) -> str:
    return KIND_BY_SECTOR.get(sector, "operating")


def series(df: pd.DataFrame, *names: str) -> pd.Series:
    """First matching line item as an ascending-by-date Series."""
    for name in names:
        if name in df.index:
            row = df.loc[name]
            if isinstance(row, pd.DataFrame):          # two line items with the same label: use the first
                row = row.iloc[0]
            s = row.dropna().astype(float)
            if len(s):
                return s.sort_index()
    return pd.Series(dtype=float)


def cagr(s: pd.Series, years: int | None = None) -> float | None:
    """Compound annual growth. With a date index it uses the REAL elapsed time (a skipped fiscal year
    in the data is not mistaken for a shorter span); `years` needs a point within ~60 days of that
    many years back, `None` = first to last. Needs positive start and end values."""
    s = s.dropna()
    if len(s) < 2:
        return None
    if isinstance(s.index, pd.DatetimeIndex):
        end_d = s.index[-1]
        if years is None:
            start_d = s.index[0]
        else:
            gaps = pd.Series(abs(s.index - (end_d - pd.DateOffset(years=years))), index=s.index)
            if gaps.min() > pd.Timedelta(days=60):
                return None
            start_d = gaps.idxmin()
        span = (end_d - start_d).days / 365.25
        start, end = s[start_d], s.iloc[-1]
        if span < 0.9:
            return None
    else:                                   # plain integer index: one step = one year
        n = len(s) - 1 if years is None else years
        if n < 1 or len(s) < n + 1:
            return None
        start, end, span = s.iloc[-(n + 1)], s.iloc[-1], n
    if start <= 0 or end <= 0:
        return None
    return float((end / start) ** (1 / span) - 1)


def _ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    return (num / den).dropna()


def _label(s: pd.Series) -> str:
    return "FY" + str(s.index[-1].date()) if len(s) else ""


def _price_at(prices: pd.DataFrame, when: pd.Timestamp) -> float | None:
    sub = prices.loc[:when, "close"]
    return float(sub.iloc[-1]) if len(sub) else None


def compute_ratios(symbol: str, sector: str = "", prices: pd.DataFrame | None = None,
            manual: dict | None = None) -> list[dict]:
    inc, bal, cfs = (load_statement(symbol, s) for s in ("income", "balance", "cashflow"))
    kind = kind_of(sector)
    if kind == "reit" and prices is not None and len(prices):
        # Pre-listing periods are partial SPV statements, not the trust: keep full years after listing.
        cutoff = prices.index[0] + pd.Timedelta(days=300)
        inc, bal, cfs = (d.loc[:, d.columns >= cutoff] if len(d) else d for d in (inc, bal, cfs))
    info = load_info(symbol)
    rows: list[dict] = []

    def add(metric, value, basis, source):
        """One row per metric: a later value (your manual figure, added after the calculated ones) replaces an earlier one."""
        if value is not None and not (isinstance(value, float) and np.isnan(value)):
            rows[:] = [r for r in rows if r["metric"] != metric]
            rows.append({"metric": metric, "value": float(value), "basis": basis, "source": source})

    ni = series(inc, "Net Income Common Stockholders", "Net Income")
    revenue = series(inc, "Total Revenue", "Operating Revenue")
    ebit = series(inc, "EBIT", "Operating Income")
    op_inc = series(inc, "Operating Income", "EBIT")
    interest = series(inc, "Interest Expense").abs()
    equity = series(bal, "Stockholders Equity", "Common Stock Equity")
    debt = series(bal, "Total Debt")
    assets = series(bal, "Total Assets")
    cur_liab = series(bal, "Current Liabilities")
    shares = series(bal, "Ordinary Shares Number", "Share Issued")
    fcf = series(cfs, "Free Cash Flow")
    cfo = series(cfs, "Operating Cash Flow")
    comparable = sector not in NOT_COMPARABLE
    src_i, src_b, src_c = "yfinance.financials", "yfinance.balance_sheet", "yfinance.cashflow"

    # profitability
    roe = _ratio(ni, equity.rolling(2, min_periods=1).mean())   # on average equity
    add("roe", roe.iloc[-1] if len(roe) else None, _label(roe), f"{src_i}+{src_b}")
    if comparable:
        roce = _ratio(ebit, assets - cur_liab)
        add("roce", roce.iloc[-1] if len(roce) else None, _label(roce), f"{src_i}+{src_b}")
        de = _ratio(debt, equity)
        add("debt_equity", de.iloc[-1] if len(de) else None, _label(de), f"{src_b}")
        cov = _ratio(ebit, interest)
        add("interest_coverage", cov.iloc[-1] if len(cov) else None, _label(cov), f"{src_i}")
    margin = _ratio(op_inc, revenue)
    add("operating_margin", margin.iloc[-1] if len(margin) else None, _label(margin), src_i)
    if len(margin) >= 3:
        add("operating_margin_change_2y", margin.iloc[-1] - margin.iloc[-3], _label(margin), src_i)

    # cash flow
    add("free_cash_flow", fcf.iloc[-1] if len(fcf) else None, _label(fcf), src_c)
    add("operating_cash_flow", cfo.iloc[-1] if len(cfo) else None, _label(cfo), src_c)
    both = pd.concat([fcf, ni], axis=1, keys=["f", "n"]).dropna()
    if len(both) and both["n"].iloc[-1] > 0:
        add("fcf_conversion", both["f"].iloc[-1] / both["n"].iloc[-1], _label(both["n"]), f"{src_c}+{src_i}")

    # growth (yfinance history is short: 3y needs 4 fiscal years, 5y needs 6, 10y needs 11)
    eps = _ratio(ni, shares)
    for label, s in (("sales", revenue), ("profit", ni), ("eps", eps)):
        for y in (3, 5, 10):
            add(f"{label}_cagr_{y}y", cagr(s, y), _label(s), src_i)
        add(f"{label}_cagr_all", cagr(s), f"{s.index[0].date()} to {s.index[-1].date()}" if len(s) else "", src_i)
    if len(ni) > 1:
        add("history_years", (ni.index[-1] - ni.index[0]).days / 365.25, _label(ni), src_i)

    # valuation (snapshot multiples straight from yfinance.info)
    for key, name in (("trailingPE", "pe"), ("priceToBook", "pb"), ("enterpriseToEbitda", "ev_ebitda")):
        add(name, info.get(key), "latest snapshot", "yfinance.info")
    if prices is not None and len(eps) and info.get("trailingPE"):
        hist = [(_price_at(prices, d)) / e for d, e in eps.items() if e > 0 and _price_at(prices, d)]
        if len(hist) >= 3:
            median = float(np.median(hist))
            add("pe_median_history", median, f"{len(hist)} fiscal year-ends", "prices.db / (net income/shares)")
            add("pe_vs_own_history", float(info["trailingPE"]) / median - 1, "latest vs median", "derived")

    # India-specific. yfinance has no pledge or FII/DII split, so holdings are PROXIES and pledge is manual.
    add("promoter_holding", info.get("heldPercentInsiders"), "latest snapshot",
        "yfinance.info heldPercentInsiders (proxy for promoter holding)")
    add("institutional_holding", info.get("heldPercentInstitutions"), "latest snapshot",
        "yfinance.info heldPercentInstitutions (FII+DII combined)")
    for metric, (value, as_of, source) in (manual or {}).items():
        add(metric, value, as_of, source)
    if kind != "operating":
        extend_metrics(kind, add, inc, bal, cfs, prices, load_dividends(symbol), manual or {})
    return rows


def load_manual(path) -> dict[str, dict]:
    """data/manual_fundamentals.csv: symbol,metric,value,as_of,source -> {symbol: {metric: (v, as_of, source)}}."""
    out: dict[str, dict] = {}
    try:
        df = pd.read_csv(path)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return out
    for r in df.itertuples():
        out.setdefault(str(r.symbol), {})[str(r.metric)] = (float(r.value), str(r.as_of), str(r.source))
    return out


def load_prices(symbol: str) -> pd.DataFrame:
    return market_data.load_prices(symbol)


# ---------------------------------------------------------------- banks and REITs

SRC = "yfinance"


def distribution_stats(divs: pd.Series, price: float | None) -> dict[str, float]:
    """Quarterly distributions -> yield, growth, and how bad the worst cut was. Pure function (testable)."""
    out: dict[str, float] = {}
    divs = divs.dropna()
    if len(divs) >= 4:
        ttm = float(divs.iloc[-4:].sum())
        out["distribution_ttm_per_unit"] = ttm
        if price:
            out["distribution_yield"] = ttm / price
        if len(divs) >= 8:
            out["distribution_growth_1y"] = ttm / float(divs.iloc[-8:-4].sum()) - 1
    if len(divs) >= 3:
        qoq = divs.pct_change().dropna().iloc[-8:]
        out["worst_qoq_cut"] = float(max(0.0, -qoq.min()))
    if len(divs) >= 5:
        yoy = (divs / divs.shift(4) - 1).dropna().iloc[-8:]   # recent only: the first post-listing payout is distorted
        out["worst_yoy_change"] = float(yoy.min())
    out["distribution_quarters_on_record"] = float(len(divs))
    return out


def price_risk(prices: pd.DataFrame) -> dict[str, float]:
    c = prices["close"].dropna().iloc[-252:]
    if len(c) < 60:
        return {}
    r = c.pct_change().dropna()
    return {"volatility_1y": float(r.std() * np.sqrt(252)), "max_drawdown_1y": float((c / c.cummax() - 1).min())}


def extend_metrics(kind, add, inc, bal, cfs, prices, divs, manual) -> None:
    if kind == "reit":
        _reit(add, inc, bal, cfs, prices, divs, manual)
    elif kind == "bank":
        _bank(add, inc, bal, cfs, prices)


def _reit(add, inc, bal, cfs, prices, divs, manual) -> None:
    ebit = series(inc, "EBIT", "Operating Income")
    da = series(inc, "Reconciled Depreciation", "Depreciation And Amortization In Income Statement")
    interest = series(inc, "Interest Expense").abs()
    net_debt = series(bal, "Net Debt")
    assets = series(bal, "Total Assets")
    cfo, fcf = series(cfs, "Operating Cash Flow"), series(cfs, "Free Cash Flow")
    paid = series(cfs, "Cash Dividends Paid").abs()
    ebitda = (ebit + da).dropna()
    lbl = lambda s: "FY" + str(s.index[-1].date()) if len(s) else ""

    def last(s): return s.iloc[-1] if len(s) else None
    r = (net_debt / assets).dropna(); add("net_debt_to_assets", last(r), lbl(r), f"{SRC}.balance_sheet")
    r = (net_debt / ebitda).dropna(); add("net_debt_to_ebitda", last(r), lbl(r), f"{SRC}.balance_sheet+financials")
    r = (ebitda / interest).dropna(); add("interest_coverage_ebitda", last(r), lbl(r), f"{SRC}.financials")
    r = (paid / cfo).dropna(); add("distribution_payout_of_ocf", last(r), lbl(r), f"{SRC}.cashflow")
    r = (fcf / paid).dropna(); add("fcf_distribution_coverage", last(r), lbl(r), f"{SRC}.cashflow")

    price = float(prices["close"].iloc[-1]) if prices is not None and len(prices) else None
    for k, v in distribution_stats(divs, price).items():
        add(k, v, f"{len(divs)} quarterly payouts to {divs.index[-1].date()}" if len(divs) else "", f"{SRC}.dividends")
    if prices is not None:
        for k, v in price_risk(prices).items():
            add(k, v, "last 252 trading days", "prices.db")
    if "nav_per_unit" in manual and price:
        add("price_vs_nav", price / manual["nav_per_unit"][0] - 1, manual["nav_per_unit"][1], manual["nav_per_unit"][2])


def _bank(add, inc, bal, cfs, prices) -> None:
    ni = series(inc, "Net Income Common Stockholders", "Net Income")
    nii = series(inc, "Net Interest Income")
    assets = series(bal, "Total Assets")
    equity = series(bal, "Stockholders Equity", "Common Stock Equity")
    loans = series(bal, "Net Loan")
    lbl = lambda s: "FY" + str(s.index[-1].date()) if len(s) else ""

    def last(s): return s.iloc[-1] if len(s) else None
    r = (ni / assets).dropna(); add("roa", last(r), lbl(r), f"{SRC}.financials+balance_sheet")
    r = (nii / assets).dropna(); add("nii_to_assets", last(r), lbl(r), f"{SRC}.financials+balance_sheet (NIM proxy)")
    r = (equity / assets).dropna(); add("equity_to_assets", last(r), lbl(r), f"{SRC}.balance_sheet")
    add("loan_cagr_all", cagr(loans), lbl(loans), f"{SRC}.balance_sheet")
    add("nii_cagr_all", cagr(nii), lbl(nii), f"{SRC}.financials")
    if prices is not None:
        for k, v in price_risk(prices).items():
            add(k, v, "last 252 trading days", "prices.db")


# ====================================================================================================
# scoring
# Quality scores and red flags (separate tables for operating companies, banks and REITs) and the fundamentals report.
# Edit the tables in this file to change the formula.
#
#   python -m stock_research.scoring [SYMBOL]
# ====================================================================================================

# ---------------------------------------------------------------- quality score and red flags

# metric: (weight, bad, good)
SCORE_RULES = {
    "roe":                (20, 0.05, 0.20),
    "roce":               (15, 0.08, 0.20),
    "debt_equity":        (15, 2.0, 0.3),
    "interest_coverage":  (10, 1.5, 8.0),
    "sales_cagr_all":     (10, 0.0, 0.15),
    "profit_cagr_all":    (10, 0.0, 0.20),
    "fcf_conversion":     (10, 0.0, 0.8),
    "operating_margin_change_2y": (5, -0.03, 0.02),
    "promoter_holding":   (5, 0.25, 0.60),
    "promoter_pledge":    (10, 0.30, 0.0),      # only counted if you supply it in manual_fundamentals.csv
}

# REIT: predictability = steady, cash-covered distributions with safe leverage. Debt cap note: SEBI's REIT
# borrowing limit is, to my recollection, 49% of asset value (not re-verified; check before relying on it).
REIT_RULES = {
    "distribution_yield":        (20, 0.04, 0.08),
    "distribution_growth_1y":    (10, 0.0, 0.06),
    "worst_qoq_cut":             (10, 0.10, 0.0),
    "fcf_distribution_coverage": (15, 0.8, 1.2),
    "net_debt_to_assets":        (15, 0.49, 0.25),
    "net_debt_to_ebitda":        (10, 7.0, 4.0),
    "interest_coverage_ebitda":  (10, 2.0, 4.5),
    "sales_cagr_all":            (5, 0.0, 0.10),
    "volatility_1y":             (5, 0.30, 0.12),
    "reit_occupancy":            (10, 0.85, 0.97),   # manual: from the quarterly investor presentation
    "price_vs_nav":              (5, 0.15, -0.10),   # manual: needs nav_per_unit; premium bad, discount good
}

# Bank: profitability, balance-sheet strength and growth. Asset quality (NPAs, capital adequacy) is manual.
BANK_RULES = {
    "roa":                (20, 0.005, 0.018),
    "roe":                (15, 0.08, 0.16),
    "nii_to_assets":      (10, 0.025, 0.04),
    "equity_to_assets":   (5, 0.06, 0.12),
    "nii_cagr_all":       (10, 0.0, 0.15),
    "loan_cagr_all":      (10, 0.0, 0.15),
    "profit_cagr_all":    (5, 0.0, 0.18),
    "volatility_1y":      (5, 0.35, 0.15),
    "gross_npa":          (15, 0.04, 0.01),      # manual
    "net_npa":            (5, 0.015, 0.003),     # manual
    "capital_adequacy":   (10, 0.12, 0.18),      # manual (CAR)
}

RULES_BY_KIND = {"operating": SCORE_RULES, "reit": REIT_RULES, "bank": BANK_RULES}

# name: (test on metrics dict, message)
RED_FLAGS = {
    "falling_margins":   (lambda m: m.get("operating_margin_change_2y", 0) <= -0.02, "operating margin fell 2+ points in 2 years"),
    "rising_debt":       (lambda m: m.get("debt_equity", 0) > 1.0, "debt/equity above 1.0"),
    "negative_op_cash":  (lambda m: m.get("operating_cash_flow", 1) < 0, "operating cash flow negative"),
    "weak_coverage":     (lambda m: m.get("interest_coverage", 99) < 3, "interest coverage below 3x"),
    "high_pledge":       (lambda m: m.get("promoter_pledge", 0) > 0.20, "promoter pledge above 20%"),
    "profit_shrinking":  (lambda m: m.get("profit_cagr_all", 0) < 0, "profit shrank over the available history"),
}


def _unit(value: float, bad: float, good: float) -> float:
    return min(1.0, max(0.0, (value - bad) / (good - bad)))


def quality_score(m: dict[str, float], kind: str = "operating") -> dict:
    rules = RULES_BY_KIND[kind]
    total = sum(w for w, _, _ in rules.values())
    got = used = 0.0
    parts = {}
    for name, (w, bad, good) in rules.items():
        if name in m:
            u = _unit(m[name], bad, good)
            parts[name] = round(u, 2)
            got += w * u
            used += w
    if used == 0:
        return {"score": None, "coverage": 0.0, "parts": parts}
    return {"score": round(100 * got / used, 1), "coverage": round(used / total, 2), "parts": parts}


REIT_FLAGS = {
    "distribution_cut":   (lambda m: m.get("worst_qoq_cut", 0) > 0.10, "a quarterly distribution fell more than 10%"),
    "uncovered":          (lambda m: m.get("fcf_distribution_coverage", 9) < 1.0, "free cash flow did not fully cover distributions"),
    "high_leverage":      (lambda m: m.get("net_debt_to_assets", 0) > 0.40, "net debt above 40% of assets"),
    "thin_coverage":      (lambda m: m.get("interest_coverage_ebitda", 99) < 2.5, "EBITDA covers interest less than 2.5x"),
    "low_occupancy":      (lambda m: m.get("reit_occupancy", 1) < 0.90, "occupancy below 90%"),
}
BANK_FLAGS = {
    "high_npa":           (lambda m: m.get("gross_npa", 0) > 0.03, "gross NPA above 3%"),
    "low_capital":        (lambda m: m.get("capital_adequacy", 1) < 0.14, "capital adequacy below 14%"),
    "falling_profit":     (lambda m: m.get("profit_cagr_all", 0) < 0, "profit shrank over the available history"),
    "low_roa":            (lambda m: m.get("roa", 1) < 0.008, "return on assets below 0.8%"),
}
FLAGS_BY_KIND = {"operating": RED_FLAGS, "reit": REIT_FLAGS, "bank": BANK_FLAGS}


def red_flags(m: dict[str, float], kind: str = "operating") -> list[str]:
    return [msg for test, msg in FLAGS_BY_KIND[kind].values() if test(m)]


# ---------------------------------------------------------------- report and CLI

MANUAL_CSV = config.DATA_DIR / "manual_fundamentals.csv"


def analyse_stock(symbol: str, sector: str, manual: dict) -> dict:
    prices = load_prices(symbol)
    rows = compute_ratios(symbol, sector, prices, manual.get(symbol))
    save_metrics(symbol, rows)
    m = {r["metric"]: r["value"] for r in rows}
    kind = kind_of(sector)
    return {"symbol": symbol, "sector": sector, "kind": kind, "metrics": rows,
            "quality": quality_score(m, kind), "red_flags": red_flags(m, kind)}


# ---------------------------------------------------------------- bank asset quality (NSE)
# A bank's bad loans and capital are in its quarterly results; NSE's results-comparison feed carries them for banks (not NBFCs).
# Field names are misleading: re_per_grs_npa is GROSS bad loans %, re_grs_npa_per is NET; re_cet_1_ret is core capital (CET1), used as
# the capital figure (lower than total capital adequacy, so the reading is cautious). Figures older than BANK_QUALITY_DAYS are not used.

BANK_QUALITY_DAYS = 270


def bank_quality(symbol: str, get=None, today=None) -> dict:
    """{'gross_npa', 'net_npa', 'capital_adequacy'} as (value, as_of, source), from NSE's latest quarter, or {} if missing or stale."""
    from datetime import date as _date, datetime as _dt
    today = today or _date.today()
    try:
        if get is None:
            from stock_research import ipo
            rows = ipo._get(f"/api/results-comparision?symbol={symbol}")["resCmpData"]
        else:
            rows = get(f"/api/results-comparision?symbol={symbol}")["resCmpData"]
        r = max(rows, key=lambda x: _dt.strptime(x["re_to_dt"], "%d-%b-%Y"))
        as_of = _dt.strptime(r["re_to_dt"], "%d-%b-%Y").date()
    except Exception:
        return {}
    if (today - as_of).days > BANK_QUALITY_DAYS:
        return {}
    out, day = {}, as_of.isoformat()
    for key, field, src in (("gross_npa", "re_per_grs_npa", "NSE results"), ("net_npa", "re_grs_npa_per", "NSE results"),
                            ("capital_adequacy", "re_cet_1_ret", "NSE results (core capital, CET1)")):
        try:
            v = float(r.get(field))
        except (TypeError, ValueError):
            continue
        if v > 0:
            out[key] = (round(v / 100, 6), day, src)
    return out


def equity_to_assets(symbol: str) -> float | None:
    """A lender's own money as a share of everything it holds, from its newest balance sheet (None when either figure is missing)."""
    bal = load_statement(symbol, "balance")
    eq, assets = series(bal, "Stockholders Equity", "Common Stock Equity"), series(bal, "Total Assets")
    both = pd.concat([eq, assets], axis=1, join="inner").dropna()
    if both.empty or not both.iloc[-1, 1]:
        return None
    return float(both.iloc[-1, 0] / both.iloc[-1, 1])


CASH_GOOD, CASH_WATCH = 0.8, 0.5       # operating cash ÷ profit: rule-of-thumb lines, not tested on past prices


def cash_vs_profit(symbol: str, inc: pd.DataFrame | None = None, cfs: pd.DataFrame | None = None) -> dict | None:
    """Operating cash flow ÷ profit, each year the statements give (newest first), the typical (median) year and a rule-of-thumb mark.
    Loss years are left out (the ratio means nothing there); None with fewer than 2 usable years."""
    inc = load_statement(symbol, "income") if inc is None else inc
    cfs = load_statement(symbol, "cashflow") if cfs is None else cfs
    ni, cfo = series(inc, "Net Income Common Stockholders", "Net Income"), series(cfs, "Operating Cash Flow")
    years = [{"year": f"FY{d.year}", "ratio": float(cfo[d] / ni[d])} for d in sorted(set(ni.index) & set(cfo.index), reverse=True) if ni[d] > 0]
    if len(years) < 2:
        return None
    typical = float(pd.Series([y["ratio"] for y in years]).median())     # the middle year: one tiny-profit year cannot swing it
    mark = "✅" if typical >= CASH_GOOD else "⚠️" if typical >= CASH_WATCH else "❌"
    return {"years": years, "typical": typical, "mark": mark, "note": "rule of thumb: 80%+ means the profit is backed by cash"}


def unadjust(close: pd.Series, divs: pd.Series | None) -> pd.Series:
    """Yahoo's closes are lowered by every later dividend (auto_adjust): put the dividends back, newest first, to get the prices
    actually paid. Before an ex-date, raw = adjusted ÷ (factor of later dividends) + nothing; each dividend's factor is
    1 − dividend ÷ the raw close the day before it went ex."""
    if divs is None or not len(divs) or not len(close):
        return close
    raw, later = close.copy(), 1.0
    for ex, d in sorted(divs.items(), reverse=True):
        before = close[close.index < ex]
        if not len(before) or d <= 0:
            continue
        prev_raw = before.iloc[-1] / later + d
        later *= 1 - d / prev_raw
        raw[close.index < ex] = close[close.index < ex] / later
    return raw


def pe_history(symbol: str, prices: pd.DataFrame, inc: pd.DataFrame | None = None, divs: pd.Series | None = None) -> list[dict]:
    """Newest first: [{'year': 'FY2026', 'pe'}], the P/E at each year end the statements give: the price actually paid at the
    year end (dividend adjustment undone) ÷ that year's EPS. A year with EPS of zero or less has pe None."""
    inc = load_statement(symbol, "income") if inc is None else inc
    divs = load_dividends(symbol) if divs is None else divs
    eps = series(inc, "Diluted EPS", "Basic EPS")
    close = unadjust(prices["close"], divs) if len(prices) else pd.Series(dtype=float)
    out = []
    for d in sorted(eps.index, reverse=True):
        before = close[close.index <= d]
        if not len(before):
            continue
        out.append({"year": f"FY{d.year}", "pe": float(before.iloc[-1] / eps[d]) if eps[d] > 0 else None})
    return out
