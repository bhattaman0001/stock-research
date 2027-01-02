"""Years of intraday history from two public GitHub repos, kept in their own database (data/bars.db) so they never bloat
research.db: the Nifty 50 index in 1-minute bars from 2017 (technovusin) and about 100 F&O shares in 1-minute bars up to Feb
2023 (aeron7), turned into checked 5-minute bars. intraday.load_5m joins them with the app's own saved days; the app's own day
wins. Personal research only: the data is never committed or shared, nothing from the repos is run, and the app never places
orders (Plan 19)."""

import json
import re
import sqlite3
import urllib.parse
import urllib.request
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
    save_many(symbol, source, {day: bars})


def save_many(symbol: str, source: str, days: dict, replace: bool = True) -> int:
    """Many days in one transaction; with replace=False a day already held (from another source) is kept."""
    verb = "INSERT OR REPLACE" if replace else "INSERT OR IGNORE"
    rows = [(symbol, d.isoformat(), source, zlib.compress(b.to_json(orient="split", date_format="iso").encode()))
            for d, b in sorted(days.items())]
    with closing(_connect()) as conn, conn:
        conn.executemany(f"{verb} INTO bars VALUES (?, ?, ?, ?)", rows)
    return len(rows)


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


def periods(days) -> list[list[str]]:
    """The stretches of days actually used, split wherever more than a week is missing: [[first, last], ...]."""
    out = []
    for d in sorted(set(days)):
        if out and (d - date.fromisoformat(out[-1][1])).days <= 7:
            out[-1][1] = d.isoformat()
        else:
            out.append([d.isoformat(), d.isoformat()])
    return out


def test_symbols(base: list[str]) -> list[str]:
    """The shares an intraday test runs on: today's list plus every share held only in the history (indices stay out)."""
    return sorted(set(base) | {s for s in symbols() if not s.startswith("^")})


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
    rows, stamps = [], []
    for line in text.splitlines():
        r = line.split(",")
        if len(r) < 8:
            continue
        try:                                             # a garbled value ('-1.#R', 'nan') loses its minute, never the import
            vals = [float(x) for x in r[3:8]]
        except ValueError:
            continue
        if all(v == v and v != float("inf") for v in vals):
            rows.append(vals)
            stamps.append(f"{r[1]} {r[2]}")
    if not rows:
        return pd.DataFrame()
    idx = pd.to_datetime(stamps, format="%Y%m%d %H:%M", errors="coerce") - pd.Timedelta(minutes=1)   # all at once: fast
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx)
    return _minutes(df[df.index.notna()])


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
    """Check each day's last close against our daily close (Yahoo, adjusted for dividends and splits, plus the app's
    ADJUSTMENTS): within 1%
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


# ---- listing, the approved download, and the import

REPOS = {"nifty": "technovusin/nifty50-historical-data", "shares": "aeron7/nifty-banknifty-intraday-data"}
INDEX = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK", "INDIAVIX": "^INDIAVIX"}   # aeron7's index files, in the app's names
_FUTURES = re.compile(r"_F\d+$")


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "stock-research"})
    with urllib.request.urlopen(req, timeout=60, context=config.SSL_CONTEXT) as r:
        return json.loads(r.read())


def _tree(repo: str) -> dict:
    """The repo's whole file tree; when GitHub cuts it short, each top folder's tree is fetched on its own."""
    base = f"https://api.github.com/repos/{repo}/git/trees"
    top = _get_json(f"{base}/main?recursive=1")
    if not top.get("truncated"):
        return top
    out = []
    for e in _get_json(f"{base}/main")["tree"]:
        if e["type"] == "tree":
            sub = _get_json(f"{base}/{e['sha']}?recursive=1")
            out += [x | {"path": f"{e['path']}/{x['path']}"} for x in sub["tree"]]
        else:
            out.append(e)
    return {"tree": out, "truncated": False}


def _wanted() -> tuple[set, dict]:
    """Every symbol that was ever a Nifty 200 member, in today's names, and the old-to-current name map."""
    from stock_research import members, scanner
    ren = members.renames()
    syms = set(members.changes()["symbol"])
    try:
        syms |= {m["symbol"] for m in scanner.members("nifty200")}
    except Exception:
        pass
    return {ren.get(x, x) for x in syms} | syms, ren


def listing(source: str, tree=None, wanted: set | None = None, ren: dict | None = None) -> list[dict]:
    """The files to download, with sizes: technovusin's 1-minute CSVs; aeron7's share and index .txt files of wanted symbols
    (futures, commodities, currencies and option dumps are skipped), each with the app's current symbol."""
    entries = (tree or (lambda: _tree(REPOS[source])))()["tree"]
    blobs = [e for e in entries if e.get("type") == "blob"]
    if source == "nifty":
        return sorted(({"path": e["path"], "size": e.get("size", 0), "symbol": "^NSEI"} for e in blobs
                       if e["path"].startswith("1min/") and e["path"].endswith(".csv")), key=lambda f: f["path"])
    if wanted is None or ren is None:
        w, r = _wanted()
        wanted, ren = wanted if wanted is not None else w, ren if ren is not None else r
    out = []
    for e in blobs:
        path = e["path"]
        if not path.endswith(".txt") or path.startswith("Upto_2011"):
            continue
        name = path.rsplit("/", 1)[-1][:-4]
        if _FUTURES.search(name):
            continue
        sym = INDEX.get(name) or ren.get(name, name)
        if name in INDEX or sym in wanted:
            out.append({"path": path, "size": e.get("size", 0), "symbol": sym})
    day_months = {tuple(f["path"].split("/")[:2]) for f in out if f["path"].count("/") >= 3 and f["path"].split("/")[2][:2].isdigit()}
    out = [f for f in out if tuple(f["path"].split("/")[:2]) not in day_months   # a month held twice: the day folders only
           or (f["path"].count("/") >= 3 and f["path"].split("/")[2][:2].isdigit())]
    return sorted(out, key=lambda f: f["path"])


WORKERS = 16                     # parallel downloads: many small files are limited by round trips, not bandwidth


class _Raw:
    """GET for raw.githubusercontent.com that keeps one connection open per worker thread: a new HTTPS handshake per file
    cost most of each file's time. A dropped connection is reopened once; a reply other than 200 raises."""

    def __init__(self):
        import threading
        self._local = threading.local()

    def _conn(self, host: str, fresh: bool = False):
        import http.client
        c = getattr(self._local, "conn", None)
        if fresh or c is None:
            if c is not None:
                c.close()
            c = self._local.conn = http.client.HTTPSConnection(host, timeout=120, context=config.SSL_CONTEXT)
        return c

    def __call__(self, url: str) -> bytes:
        import http.client
        u = urllib.parse.urlsplit(url)
        for attempt in (0, 1):
            c = self._conn(u.netloc, fresh=attempt == 1)
            try:
                c.request("GET", u.path, headers={"User-Agent": "stock-research", "Connection": "keep-alive"})
                r = c.getresponse()
                body = r.read()                          # read it all, so the connection can carry the next file
            except (http.client.HTTPException, OSError):
                if attempt == 1:
                    raise
                continue
            if r.status != 200:
                raise OSError(f"HTTP {r.status} for {u.path}")
            return body
        raise OSError(f"could not fetch {u.path}")


def download(source: str, files: list[dict], get=None, workers: int = WORKERS) -> dict:
    """Each listed file into data/imports/<source>/, `workers` at a time over kept-open connections; a file already there
    is kept, a failure is counted."""
    from concurrent.futures import ThreadPoolExecutor
    get = get or _Raw()
    root = config.IMPORTS_DIR / source

    def one(f):
        dest = root / f["path"]
        if dest.exists():
            return "kept"
        try:
            data = get(f"https://raw.githubusercontent.com/{REPOS[source]}/main/{urllib.parse.quote(f['path'])}")
        except Exception:
            return "failed"
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")       # written whole, then renamed: a stopped download leaves no half file
        part.write_bytes(data)
        part.replace(dest)
        return "downloaded"
    with ThreadPoolExecutor(workers) as ex:
        got = list(ex.map(one, files))
    return {k: got.count(k) for k in ("downloaded", "kept", "failed")}


def import_source(source: str, files: list[dict]) -> dict:
    """Read the downloaded files, one symbol at a time: minutes, 5-minute bars, checked against our daily prices, saved.
    The Nifty from technovusin replaces other Nifty days; aeron7's index days only fill days not held yet."""
    from datetime import datetime
    from stock_research import market_data
    parse = parse_nifty if source == "nifty" else parse_aeron
    by_sym: dict[str, list] = {}
    for f in files:
        by_sym.setdefault(f["symbol"], []).append(config.IMPORTS_DIR / source / f["path"])
    kept_total, left_out, splits, days_all, n_syms = 0, {}, [], [], 0
    for sym, paths in sorted(by_sym.items()):
        parts = [parse(p.read_text(errors="ignore")) for p in paths if p.exists()]
        parts = [x for x in parts if x is not None and not x.empty]
        if not parts:
            continue
        days = to_5m(_minutes(pd.concat(parts)))
        daily = market_data.load_prices(sym)
        if daily is None or daily.empty:
            try:
                market_data.update_prices(sym)
                daily = market_data.load_prices(sym)
            except Exception:
                daily = pd.DataFrame()
        kept, left, stretches = align(sym, days, daily)
        for x in left:
            left_out[x["reason"]] = left_out.get(x["reason"], 0) + 1
        splits += stretches
        if kept:
            n_syms += 1
            kept_total += save_many(sym, source, kept, replace=(source == "nifty" or sym not in INDEX.values()))
            days_all += list(kept)
    report = {"source": source, "at": datetime.now().isoformat(timespec="seconds"), "symbols": n_syms,
              "days_kept": kept_total, "left_out": left_out, "splits": splits,
              "period": [min(days_all).isoformat(), max(days_all).isoformat()] if days_all else None}
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT INTO history_runs VALUES (?, ?, ?)", (report["at"], source, json.dumps(report)))
    return report


def runs() -> list[dict]:
    """Every import report, newest first."""
    if not config.BARS_DB.exists():
        return []
    with closing(_connect()) as conn:
        return [json.loads(r[0]) for r in conn.execute("SELECT report FROM history_runs ORDER BY at DESC")]


def main(argv: list[str]) -> None:
    """python -m stock_research.history list|download|import nifty|shares. `list` saves the file list and prints its size;
    `download` needs that list and --yes, the user's approval of it; `import` reads what was downloaded."""
    cmd, source = argv[0], argv[1]
    saved = config.IMPORTS_DIR / f"{source}-listing.json"
    if cmd == "list":
        files = listing(source)
        config.IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(files))
        print(f"{source}: {len(files)} files, {sum(f['size'] for f in files) / 1e6:.1f} MB, "
              f"{len({f['symbol'] for f in files})} symbols, from github.com/{REPOS[source]}")
        return
    if not saved.exists() or (cmd == "download" and "--yes" not in argv):
        raise PermissionError("run `list` first, show the user the size, and pass --yes only after their approval")
    files = json.loads(saved.read_text())
    print(download(source, files) if cmd == "download" else import_source(source, files))


if __name__ == "__main__":
    import sys
    main(sys.argv[1:])
