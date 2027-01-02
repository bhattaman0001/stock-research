"""Years of intraday history from two public GitHub repos, kept in their own database (data/bars.db) so they never bloat
research.db: the Nifty 50 index in 1-minute bars from 2017 (technovusin) and about 100 F&O shares in 1-minute bars up to Feb
2023 (aeron7), turned into checked 5-minute bars. intraday.load_5m joins them with the app's own saved days; the app's own day
wins. Personal research only: the data is never committed or shared, nothing from the repos is run, and the app never places
orders (Plan 19)."""

import json
import sqlite3
import zlib
from contextlib import closing
from datetime import date

import pandas as pd

from stock_research import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (symbol TEXT, day TEXT, source TEXT, data BLOB, PRIMARY KEY (symbol, day));
CREATE TABLE IF NOT EXISTS history_runs (at TEXT, source TEXT, report TEXT);
"""


def _connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(config.BARS_DB)
    conn.executescript(_SCHEMA)
    return conn


def save(symbol: str, day: date, source: str, bars: pd.DataFrame) -> None:
    """One day's 5-minute bars, compressed, in the same JSON layout intraday.load_5m reads."""
    text = bars.to_json(orient="split", date_format="iso")
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO bars VALUES (?, ?, ?, ?)", (symbol, day.isoformat(), source, zlib.compress(text.encode())))


def rows(symbol: str) -> list[tuple[str, str]]:
    """(day, JSON text) of every history day of the share, oldest first; none when bars.db does not exist."""
    if not config.BARS_DB.exists():
        return []
    with closing(_connect()) as conn:
        got = conn.execute("SELECT day, data FROM bars WHERE symbol = ? ORDER BY day", (symbol,)).fetchall()
    return [(d, zlib.decompress(b).decode()) for d, b in got]


def load(symbol: str) -> pd.DataFrame:
    """The share's history days alone, as one frame."""
    got = rows(symbol)
    if not got:
        return pd.DataFrame()
    cols, index, data = None, [], []
    for _, text in got:                                  # decoded as load_5m does, so prices and volumes stay floats
        d = json.loads(text)
        cols = cols or d["columns"]
        index += d["index"]
        data += d["data"]
    return pd.DataFrame(data, columns=cols, index=pd.to_datetime(index)).astype(float).sort_index()


def symbols() -> list[str]:
    if not config.BARS_DB.exists():
        return []
    with closing(_connect()) as conn:
        return [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM bars ORDER BY symbol")]
