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


# ---- minutes to checked 5-minute bars

OPEN_MIN, LAST_MIN = "09:15", "15:29"
MIN_BARS = 70                                    # of 75: a day with more missing bars is left out
MATCH, STEADY, STRETCH = 0.01, 0.005, 3          # within 1% of the daily close; a steady ratio within 0.5% over 3+ days


def _minutes(df: pd.DataFrame) -> pd.DataFrame:
    t = df.index.strftime("%H:%M")
    df = df[(t >= OPEN_MIN) & (t <= LAST_MIN)]
    return df[~df.index.duplicated(keep="last")].sort_index()


def parse_nifty(text: str) -> pd.DataFrame:
    """technovusin's 1-minute rows (Epoch,Timestamp,Open,High,Low,Close), stamped at the minute's start, in IST."""
    df = pd.read_csv(__import__("io").StringIO(text))
    df.index = pd.to_datetime(df["Timestamp"]).dt.tz_localize(None)
    df = df.rename(columns=str.lower)[["open", "high", "low", "close"]].assign(volume=0.0)
    return _minutes(df.astype(float))


def parse_aeron(text: str) -> pd.DataFrame:
    """aeron7's 1-minute rows (SYMBOL,YYYYMMDD,HH:MM,O,H,L,C,V[,OI]), stamped at the minute's END: moved back one minute so
    09:16 becomes the 09:15 minute, then pre-open and after-hours minutes dropped."""
    rows = [r.split(",") for r in text.splitlines() if r.count(",") >= 7]
    if not rows:
        return pd.DataFrame()
    idx = pd.to_datetime([f"{r[1]} {r[2]}" for r in rows], format="%Y%m%d %H:%M") - pd.Timedelta(minutes=1)
    df = pd.DataFrame([[float(x) for x in r[3:8]] for r in rows], columns=["open", "high", "low", "close", "volume"], index=idx)
    return _minutes(df)


def to_5m(minutes: pd.DataFrame) -> dict:
    """{day: 5-minute bars labelled at each bar's start (09:15 … 15:25)}; days with fewer than 70 bars are left out."""
    if minutes is None or minutes.empty:
        return {}
    out = {}
    for day, m in minutes.groupby(minutes.index.date):
        b = m.resample("5min", label="left", closed="left").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["open"])
        if len(b) >= MIN_BARS:
            out[day] = b
    return out


def align(symbol: str, days: dict, daily: pd.DataFrame) -> tuple[dict, list, list]:
    """Check each day's last close against our daily close (Yahoo, split-adjusted, with the app's ADJUSTMENTS): within 1%
    it is kept as it is. Raw bars before a split or bonus differ by one steady ratio: a run of 3+ days whose ratio agrees
    within 0.5% is scaled to the daily prices (prices x ratio, volume / ratio) and reported. Anything else is left out."""
    close = daily["close"].groupby(daily.index.date).last() if daily is not None and not daily.empty else pd.Series(dtype=float)
    kept, left, stretches, run = {}, [], [], []

    def flush():
        if len(run) >= STRETCH:
            r = float(pd.Series([x for _, x in run]).median())
            for d, _ in run:
                b = days[d].copy()
                b[["open", "high", "low", "close"]] *= r
                b["volume"] /= r
                kept[d] = b
            stretches.append({"symbol": symbol, "from": run[0][0].isoformat(), "to": run[-1][0].isoformat(), "ratio": r,
                              "days": len(run)})
        else:
            left.extend({"day": d.isoformat(), "reason": "daily_mismatch"} for d, _ in run)
        run.clear()

    for d in sorted(days):
        if d not in close.index:
            flush()
            left.append({"day": d.isoformat(), "reason": "no_daily"})
            continue
        ratio = float(close[d]) / float(days[d]["close"].iloc[-1])
        if abs(ratio - 1) <= MATCH:
            flush()
            kept[d] = days[d]
        elif run and abs(ratio / run[0][1] - 1) <= STEADY:
            run.append((d, ratio))
        else:
            flush()
            run.append((d, ratio))
    flush()
    left.sort(key=lambda x: x["day"])
    return kept, left, stretches
