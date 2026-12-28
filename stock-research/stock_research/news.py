"""News and documents: Google News headlines, your PDFs (data/filings/<SYMBOL>/), and official sources (NSE filings, AMFI NAVs, SEBI)."""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

import pdfplumber

from stock_research import sources
from stock_research import config, llm, storage


# ====================================================================================================
# news
# Headlines from Google News with a simple keyword tone, and your PDF filings read into the research database.
# ====================================================================================================

# ---------------------------------------------------------------- RSS news

UA = {"User-Agent": "Mozilla/5.0 (personal research script)"}


RETRY_WAITS = (2, 5)                                   # seconds before the 2nd and 3rd try; Google sometimes answers 429/503 for a moment


@sources.track("news")
def _fetch(url: str) -> bytes:
    for wait in (*RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30, context=config.SSL_CONTEXT) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if wait is None or exc.code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {exc.code} {exc.reason} from {urllib.parse.urlparse(url).netloc}") from exc
        except urllib.error.URLError:
            if wait is None:
                raise
        time.sleep(wait)
    raise RuntimeError("unreachable")


def _items(url: str) -> list[dict]:
    root = ET.fromstring(_fetch(url))
    out = []
    for it in root.iter("item"):
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate", "")).date().isoformat()
        except (TypeError, ValueError):
            pub = ""
        out.append({"title": (it.findtext("title") or "").strip(), "url": (it.findtext("link") or "").strip(),
                    "published": pub, "source": (it.findtext("source") or "").strip(),
                    "snippet": (it.findtext("description") or "").strip()})
    return out


def google_news(symbol: str, name: str, days: int = 30) -> int:
    q = urllib.parse.quote(f'"{name}" when:{days}d')
    items = _items(f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en")
    return sum(storage.add_document(symbol, "news", i["title"], i["published"], i["url"],
                                        i["source"] or "Google News", i["title"]) for i in items)


# ---------------------------------------------------------------- PDF filings

# Slide decks carry template instructions as hidden text; they pollute retrieval, so drop those lines.
_BOILERPLATE = re.compile(r"macabacus|shift \+ alt|master shapes|confidential stamp|footnote placeholder|"
                          r"bx global template|#[0-9a-f]{6}\b|slide title|all caps; one line|presentation title|"
                          r"modified date and time|primary = main takeaway|secondary = shift|introduces body content|"
                          r"\d+ lines? maximum|remember to update top alignment", re.I)


def clean(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not _BOILERPLATE.search(l))


def _marked(pages) -> str:
    """The pages' text, each page headed by its number ([p. 3]) so a reader can cite the page."""
    return "\n\n".join(f"[p. {i}]\n{clean(p.extract_text() or '')}" for i, p in enumerate(pages, 1))


def pdf_text(path: Path) -> str:
    with pdfplumber.open(path) as pdf:
        return _marked(pdf.pages)


FILE_KINDS = {"earnings": "results", "results": "results", "result": "results", "concall": "transcript", "transcript": "transcript",
              "call": "transcript", "presentation": "presentation", "deck": "presentation", "investor": "presentation",
              "annual": "annual_report", "ar": "annual_report", "rating": "rating"}


def ingest_pdf(symbol: str, path: Path) -> bool:
    """Name files like concall_2026-11-03_Q2FY27.pdf: the first word picks the kind (results, transcript, presentation, annual
    report, rating; anything else is a 'filing') and the date sets when it was published."""
    m = re.match(r"([a-z]+)_(\d{4}-\d{2}-\d{2})_", path.name.lower())
    doc_type, published = (FILE_KINDS.get(m.group(1), "filing"), m.group(2)) if m else ("filing", "")
    text = pdf_text(path)
    if not text.strip():
        raise ValueError(f"{path.name}: no extractable text (scanned PDF? needs OCR)")
    return storage.add_document(symbol, doc_type, path.stem, published, str(path), "local PDF", text)


def ingest_folder(symbol: str | None = None) -> dict[str, str]:
    """Read the PDFs you dropped into data/filings/<SYMBOL>/ (all shares, or one) into the research database."""
    out = {}
    for pdf in sorted(config.FILINGS_DIR.glob(f"{symbol or '*'}/*.pdf")):
        try:
            out[f"{pdf.parent.name}/{pdf.name}"] = "added" if ingest_pdf(pdf.parent.name, pdf) else "already had"
        except Exception as exc:
            out[f"{pdf.parent.name}/{pdf.name}"] = f"failed: {exc}"
    return out


# ---------------------------------------------------------------- headline tone (a keyword check, no model)

POS = ("surge", "jumps", "rallies", "beats", "record", "upgrade", "wins", "order win", "profit rises", "growth", "raises guidance")
NEG = ("falls", "plunge", "slumps", "misses", "downgrade", "fraud", "probe", "resigns", "default", "loss widens", "penalty", "cuts guidance")


def baseline_sentiment(text: str) -> str:
    t = text.lower()
    p, n = sum(w in t for w in POS), sum(w in t for w in NEG)
    return "positive" if p > n else "negative" if n > p else "neutral"


# ---------------------------------------------------------------- official sources
# NSE (the exchange itself): a listed company's filings with PDF links: results, investor presentations, concall transcripts, press
#   releases, credit ratings, dividends, and the annual report. Its website API answers a browser-like request; its terms restrict
#   automated access, so this asks at most once per share per day (config.OFFICIAL_REFRESH_HOURS) and reads a few files.
# AMFI (the mutual fund industry body): the official NAV of every scheme, published daily as one text file.
# SEBI (the regulator): its RSS feed of circulars, orders and press releases.
# The PDFs are not kept: their text goes into the research database and its vectors into LanceDB, ready for retrieval.

NSE = "https://www.nseindia.com"
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
           "Accept": "application/json, text/plain, */*", "Accept-Language": "en-IN,en;q=0.9"}
IMPORTANT = re.compile(r"financial result|investor presentation|transcript|earnings call|analyst|press release|credit rating|dividend|"
                       r"acquisition|amalgamation|merger|order|outcome of board", re.I)
SKIP = re.compile(r"trading window|loss of share certificate|duplicate share|esop|esps|newspaper|compliance certificate|"
                  r"regulation 74|book closure|change in director|intimation of record|schedule of (analyst|investor|the )?meet|"
                  r"participation in (an |the )?investor conference|audio recording", re.I)   # notices about a meeting, not its content
FILE_TIMEOUT = 120                                   # seconds to download a filing (an annual report can be tens of MB)
MAX_PDF_BYTES = 30_000_000
_nse_opener = None


def _nse(url: str, accept_json: bool = True) -> bytes:
    """One request to NSE with a browser-like session (cookies kept), as its website makes."""
    global _nse_opener
    import http.cookiejar
    if _nse_opener is None:
        _nse_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
                                                  urllib.request.HTTPSHandler(context=config.SSL_CONTEXT))
        try:
            _nse_opener.open(urllib.request.Request(NSE, headers=BROWSER), timeout=15).read()     # sets the session cookies (may refuse; fine)
        except Exception:
            pass
    from stock_research import nse_gateway
    nse_gateway.space()                                   # one shared pace for every NSE request
    headers = BROWSER | {"Referer": f"{NSE}/get-quotes/equity"} | ({} if accept_json else {"Accept": "application/pdf,*/*"})
    with _nse_opener.open(urllib.request.Request(url, headers=headers), timeout=30 if accept_json else FILE_TIMEOUT) as r:
        data = r.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("file too large")
    return data


def _nse_date(text: str) -> str:
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y", "%d-%B-%Y %H:%M:%S"):
        try:
            return datetime.strptime(text.strip().title(), fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def nse_filings(symbol: str, get=None, limit: int = 8) -> list[dict]:
    """The newest important filings for a listed share: [{title, date, url, kind}], newest first. Routine notices are skipped."""
    get = get or _nse
    out = []
    to = date.today()
    span = f"&from_date={(to - timedelta(days=365)):%d-%m-%Y}&to_date={to:%d-%m-%Y}"       # NSE's default list is only the latest few
    ann = json.loads(get(f"{NSE}/api/corporate-announcements?index=equities&symbol={urllib.parse.quote(symbol)}{span}"))
    for a in ann if isinstance(ann, list) else ann.get("data", []):
        text = f"{a.get('desc', '')} {a.get('attchmntText', '')}"
        url = a.get("attchmntFile") or ""
        if not url.lower().endswith(".pdf") or SKIP.search(text) or not IMPORTANT.search(text):
            continue
        low = text.lower()
        kind = ("transcript" if "transcript" in low else "results" if "financial result" in low else "presentation" if "presentation" in low
                else "rating" if "credit rating" in low else "announcement")  # a call's transcript mentions results too: transcript first
        out.append({"title": (a.get("desc") or "Announcement").strip()[:120] + (": " + a["attchmntText"][:160] if a.get("attchmntText") else ""),
                    "date": _nse_date(a.get("an_dt", "")), "url": url, "kind": kind})
    try:
        ar = json.loads(get(f"{NSE}/api/annual-reports?index=equities&symbol={urllib.parse.quote(symbol)}")).get("data", [])
        for r in ar[:1]:
            if str(r.get("fileName", "")).lower().endswith(".pdf"):
                out.append({"title": f"Annual report {r.get('fromYr')}-{r.get('toYr')}", "date": _nse_date(str(r.get("broadcast_dttm", ""))),
                            "url": r["fileName"], "kind": "annual_report"})
    except Exception:
        pass
    out.sort(key=lambda x: x["date"], reverse=True)
    picked, kinds = [], set()
    for f in out:                                       # variety first: the newest of each kind, then the rest by date
        if f["kind"] not in kinds:
            picked.append(f); kinds.add(f["kind"])
    calls = [f for f in out if f["kind"] == "transcript"]
    if len(calls) > 1:                                  # the call before the latest too, so the two can be compared
        picked.append(calls[1])
    rank = {"results": 0, "transcript": 1, "presentation": 2, "rating": 3, "annual_report": 4}
    picked.sort(key=lambda f: rank.get(f["kind"], 5))   # what is read first when only a few files are fetched
    picked += [f for f in out if f not in picked]
    return picked[:limit]


def _pdf_text_from_bytes(data: bytes, max_pages: int) -> str:
    import io
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return _marked(pdf.pages[:max_pages])


def _fetched_recently(source: str, key: str, hours: float) -> bool:
    with closing(storage.connect()) as conn:
        row = conn.execute("SELECT fetched_at FROM fetch_log WHERE source = ? AND key = ?", (source, key)).fetchone()
    return bool(row) and (datetime.now() - datetime.fromisoformat(row[0])).total_seconds() < hours * 3600


def _mark_fetched(source: str, key: str) -> None:
    with closing(storage.connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO fetch_log VALUES (?, ?, ?)", (source, key, datetime.now().isoformat(timespec="seconds")))


def fetch_official(symbol: str, get=None, progress=None, embed=None, force: bool = False) -> dict:
    """Fetch the newest important NSE filings for a share, read their text, store and embed them. Once a day per share.
    Returns {'status', 'added': [titles], 'failed': [..], 'docs': [{title, date, url, kind}]} for the screen."""
    say = progress or (lambda m: None)
    if not config.USE_NSE_FILINGS:
        return {"status": "off", "added": [], "failed": [], "docs": official_docs(symbol)}
    if not force and _fetched_recently("nse", symbol, config.OFFICIAL_REFRESH_HOURS):
        return {"status": "cached", "added": [], "failed": [], "docs": official_docs(symbol)}
    get = get or _nse
    added, failed = [], []
    filings = nse_filings(symbol, get)
    for f in filings[:config.OFFICIAL_MAX_PDFS]:
        doc_id = storage.make_id(symbol, f["kind"], f["url"])
        with closing(storage.connect()) as conn:
            if conn.execute("SELECT 1 FROM documents WHERE doc_id = ?", (doc_id,)).fetchone():
                continue
        try:
            say(f"Reading {f['kind'].replace('_', ' ')} of {f['date']}...")
            text = _pdf_text_from_bytes(get(f["url"], False) if get is _nse else get(f["url"]), config.OFFICIAL_MAX_PAGES)
            if text.strip() and storage.add_document(symbol, f["kind"], f["title"], f["date"], f["url"], "NSE filing", text):
                added.append(f["title"])
        except Exception as exc:
            failed.append(f"{f['title'][:60]}: {type(exc).__name__}")
    _mark_fetched("nse", symbol)
    if added:
        say("Indexing the new text for search...")
        llm.embed_pending(embed=embed)
    return {"status": "fetched", "added": added, "failed": failed, "docs": official_docs(symbol)}


OFFICIAL_KINDS = ("results", "presentation", "transcript", "rating", "announcement", "annual_report", "filing")


def refetch_unmarked(symbol: str) -> int:
    """Clear this share's official documents stored without page markers, so the next fetch stores them page by page.
    Returns how many were cleared."""
    with closing(storage.connect()) as conn:
        ids = [r[0] for r in conn.execute(f"SELECT doc_id FROM documents WHERE symbol = ? AND source = 'NSE filing' AND doc_type IN "
                                          f"({','.join('?' * len(OFFICIAL_KINDS))})", (symbol, *OFFICIAL_KINDS)).fetchall()]   # never your own PDFs
    gone = 0
    for doc_id in ids:
        text = storage.document_text(doc_id)
        if text is None or "[p. " not in text:
            storage.delete_document(doc_id)
            gone += 1
    return gone


def official_docs(symbol: str) -> list[dict]:
    """Official documents already stored for a share (NSE filings and PDFs dropped into data/filings), newest first."""
    with closing(storage.connect()) as conn:
        rows = conn.execute(f"SELECT title, published, url, doc_type, source FROM documents WHERE symbol = ? AND doc_type IN "
                            f"({','.join('?' * len(OFFICIAL_KINDS))}) ORDER BY published DESC", (symbol, *OFFICIAL_KINDS)).fetchall()
    return [{"title": t, "date": p, "url": u, "kind": k, "source": s} for t, p, u, k, s in rows]


AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
_amfi_cache: dict = {}


def amfi_nav(code: int, get=None) -> dict | None:
    """The official NAV for one scheme from AMFI's daily file: {'nav', 'date', 'name'}. The file is read at most every 6 hours."""
    if get or not _amfi_cache or time.time() - _amfi_cache.get("at", 0) > 6 * 3600:
        text = (get or _fetch)(AMFI_NAV_URL).decode("utf-8", "ignore")
        navs = {}
        for line in text.splitlines():
            parts = line.split(";")
            if len(parts) >= 6 and parts[0].strip().isdigit():
                try:
                    navs[int(parts[0])] = {"name": parts[3].strip(), "nav": float(parts[-2]), "date": parts[-1].strip()}   # NAV and date are the last two columns
                except ValueError:
                    continue
        _amfi_cache.clear()
        _amfi_cache.update(at=time.time(), navs=navs)
    return _amfi_cache["navs"].get(int(code))




