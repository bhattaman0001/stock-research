"""NSE's yearly results, back to about 2005: sales, net profit and shareholders' equity per company and year, in ₹ crore.

Source: NSE's results list (/api/corporates-financial-results?period=Annual) and each filing's detail
(/api/corporates-financial-results-data). Both the old (pre-2018) and the Ind AS formats carry the figures in `resultsData2`, in
₹ lakh: re_net_sale (sales; absent for banks), re_net_profit or, in the newer format, re_pl_own_par / re_con_pro_loss /
re_proloss_ord_act (net profit), re_pdup (paid-up share capital) and re_res_reval (reserves excluding revaluation).
Equity = share capital + reserves at the year end. NSE's list stops a year or two back, so the newest years come from the
stored yfinance statements (group-wide, so only when the series is consolidated). One basis per company: consolidated when it covers every year the standalone figures cover, else
standalone, so a series never mixes the two.
"""

import sqlite3
from contextlib import closing
from datetime import datetime
from urllib.parse import quote

import pandas as pd

from stock_research import config

_SCHEMA = """CREATE TABLE IF NOT EXISTS annual_results (
    symbol TEXT, year_end TEXT, basis TEXT, sales REAL, net_profit REAL, equity REAL, filed TEXT, fetched_at TEXT,
    PRIMARY KEY (symbol, year_end, basis))"""
LAKH_TO_CRORE = 0.01
PROFIT_KEYS = ("re_pl_own_par", "re_net_profit", "re_con_pro_loss", "re_proloss_ord_act")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.RESEARCH_DB)
    conn.execute(_SCHEMA)
    return conn


def _num(d: dict, *keys) -> float | None:
    for k in keys:
        try:
            return float(d[k])
        except (KeyError, TypeError, ValueError):
            continue
    return None


def _get(path: str):
    from stock_research import ipo
    return ipo._get(path)


def _when(text: str, fmt: str) -> datetime | None:
    try:
        return datetime.strptime(text, fmt)
    except (TypeError, ValueError):
        return None


def fetch(symbol: str, get=None, years: int | None = None) -> int:
    """Fetch and save every yearly filing. When a year was filed twice the first (original) filing wins: NSE's later rows are
    restatements in the next year's format (ITC's FY2016 refiled in June 2017 counts excise in sales and gives reserves in crore).
    `years`: only the newest that many years of one basis (about 12 calls instead of 40)."""
    get = get or _get
    try:
        rows = get(f"/api/corporates-financial-results?index=equities&symbol={quote(symbol)}&period=Annual")
    except Exception:
        return 0
    newest: dict = {}
    for r in rows or []:
        end, filed = _when(r.get("toDate"), "%d-%b-%Y"), _when(r.get("broadCastDate"), "%d-%b-%Y %H:%M:%S")
        if not end or r.get("relatingTo", "Annual") != "Annual" or r.get("consolidated") not in ("Consolidated", "Non-Consolidated"):
            continue
        key = (end, r["consolidated"])
        if key not in newest or (filed or datetime.max) < (newest[key][1] or datetime.max):   # the original, not a restatement
            newest[key] = (r, filed)
    have = {b: {e for e, bb in newest if bb == b} for b in ("Consolidated", "Non-Consolidated")}   # one basis, chosen from the list
    basis = "Consolidated" if have["Consolidated"] and have["Consolidated"] >= have["Non-Consolidated"] else "Non-Consolidated"
    keep = sorted((k for k in newest if k[1] == basis), reverse=True)[:years]       # years=None keeps all
    newest = {k: newest[k] for k in keep}
    out = []
    for (end, basis), (r, filed) in newest.items():
        try:
            d = get(f"/api/corporates-financial-results-data?index=equities&params={r['params']}&seq_id={r['seqNumber']}"
                    f"&industry={r.get('industry') or '-'}&frOldNewFlag={r.get('oldNewFlag') or ('N' if r.get('format') == 'New' else 'O')}"
                    f"&ind=N&format={r.get('format') or 'Old'}")
            x = d.get("resultsData2") or d.get("resultsData") or {}
        except Exception:
            continue
        sales, profit = _num(x, "re_net_sale"), _num(x, *PROFIT_KEYS)
        cap, res = _num(x, "re_pdup"), _num(x, "re_res_reval")
        equity = cap + res if cap is not None and res is not None else None
        if sales is None and profit is None:
            continue
        out.append((symbol, end.date().isoformat(), basis, None if sales is None else sales * LAKH_TO_CRORE,
                    None if profit is None else profit * LAKH_TO_CRORE, None if equity is None else equity * LAKH_TO_CRORE,
                    filed.isoformat() if filed else None, datetime.now().isoformat(timespec="seconds")))
    with closing(_connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO annual_results VALUES (?, ?, ?, ?, ?, ?, ?, ?)", out)
    return len(out)


def fetched_at(symbol: str) -> str | None:
    with closing(_connect()) as conn:
        return conn.execute("SELECT MAX(fetched_at) FROM annual_results WHERE symbol=?", (symbol,)).fetchone()[0]


def _stored_statements(symbol: str, kind: str) -> pd.DataFrame:
    from stock_research import fundamentals
    return fundamentals.load_statement(symbol, kind)


def _yf_years(symbol: str, stmt_fn) -> pd.DataFrame:
    from stock_research import fundamentals
    inc, bal = stmt_fn(symbol, "income"), stmt_fn(symbol, "balance")
    if inc is None or len(inc) == 0:
        return pd.DataFrame()
    sales = fundamentals.series(inc, "Total Revenue", "Operating Revenue")
    profit = fundamentals.series(inc, "Net Income Common Stockholders", "Net Income")
    equity = fundamentals.series(bal, "Stockholders Equity", "Common Stock Equity") if bal is not None and len(bal) else pd.Series(dtype=float)
    df = pd.DataFrame({"sales": sales / 1e7, "net_profit": profit / 1e7, "equity": equity / 1e7})
    df.index = pd.to_datetime(df.index)
    return df


def _drop_unit_slips(equity: pd.Series) -> pd.Series:
    """Equity under a fifth or over 5 times the median of its neighbours (2 years each side) is a unit slip in the filing:
    left out (unknown) rather than read as a real collapse or jump."""
    out = equity.copy()
    for i in range(len(equity)):
        near = pd.concat([equity.iloc[max(0, i - 2):i], equity.iloc[i + 1:i + 3]]).dropna()
        v = equity.iloc[i]
        if len(near) >= 2 and pd.notna(v) and v > 0 and near.median() > 0 and not 0.2 <= v / near.median() <= 5:
            out.iloc[i] = None
    return out


def history(symbol: str, stmt_fn=None, before: str | None = None) -> pd.DataFrame:
    """Index year_end (ascending); cols sales, net_profit, equity (₹ crore), basis, filed. One basis; newest years from yfinance.
    `before` (ISO date) keeps only filings broadcast before it, for the past test, and then adds no yfinance years."""
    with closing(_connect()) as conn:
        df = pd.read_sql_query("SELECT year_end, basis, sales, net_profit, equity, filed FROM annual_results WHERE symbol=?",
                               conn, params=(symbol,))
    if before:
        df = df[df["filed"].notna() & (df["filed"] < before)]
    if df.empty and before:
        return df
    years = {b: set(df.loc[df["basis"] == b, "year_end"]) for b in ("Consolidated", "Non-Consolidated")}
    basis = "Consolidated" if years["Consolidated"] and years["Consolidated"] >= years["Non-Consolidated"] else "Non-Consolidated"
    out = df[df["basis"] == basis].drop(columns="basis").assign(basis=basis)
    out.index = pd.to_datetime(out.pop("year_end"))
    out = out.sort_index()
    out["equity"] = _drop_unit_slips(out["equity"])
    if before:
        return out
    if len(out) and basis != "Consolidated":      # yfinance's figures are group-wide: never appended to a standalone series
        return out
    yf = _yf_years(symbol, stmt_fn or _stored_statements)
    if len(yf):
        newer = yf[yf.index > (out.index.max() if len(out) else pd.Timestamp.min)].assign(basis=basis if len(out) else "yfinance", filed=None)
        out = pd.concat([out, newer]).sort_index()
    return out
