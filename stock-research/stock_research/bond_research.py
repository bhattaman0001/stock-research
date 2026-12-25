"""Bond research: search the web for a bond's documents, read them into the RAG store, and decide buy or not with fixed rules.

  1. search   : keyless DuckDuckGo searches for the borrower's rating rationales, offer documents and terms
  2. read     : each page or PDF found is fetched and its text kept (official sources first: rating agencies, NSE, BSE, SEBI, the borrower)
  3. index    : the text goes into research.db as documents and chunks, and is embedded into LanceDB (llm.embed_pending)
  4. retrieve : the passages closest to the questions a bond buyer asks (rating, terms, security, defaults, finances)
  5. decide   : Python reads the ratings, outlook and warning words out of the text, adds the bond's terms and the government yield,
                and calls it with fixed rules; the local model then writes the answer from these facts and passages only
"""

import io
import logging
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from stock_research import sources
from stock_research import config, fixed_income, news, storage

log = logging.getLogger(__name__)

SEARCH_URL = "https://lite.duckduckgo.com/lite/?q="
SEARCHES = ("{n} NCD credit rating rationale", "{n} NCD prospectus pdf", "{n} NCD coupon maturity tranche", "{n} rating downgrade default")
OFFICIAL = {"crisil.com": "CRISIL (rating agency)", "icra.in": "ICRA (rating agency)", "careratings.com": "CARE (rating agency)",
            "careedge.in": "CARE (rating agency)", "indiaratings.co.in": "India Ratings (rating agency)", "acuite.in": "Acuité (rating agency)",
            "infomerics.com": "Infomerics (rating agency)", "brickworkratings.com": "Brickwork (rating agency)", "nseindia.com": "NSE",
            "bseindia.com": "BSE", "sebi.gov.in": "SEBI"}
SKIP = ("youtube.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "linkedin.com", "duckduckgo.com")
MAX_DOCS = 8
RATING_YEARS = 3              # a rating older than this is out of date
MAX_PAGES = 25
MAX_CHARS = 60_000
TIMEOUT_S = 20
QUESTIONS = ("credit rating and outlook of the debentures", "coupon interest rate, tenure and maturity of the NCD issue",
             "secured or unsecured, security cover and who ranks first", "default, delay, downgrade or rating watch",
             "capital adequacy, bad loans (NPA), profit and liquidity of the company")


def _get(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers=news.UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=config.SSL_CONTEXT) as r:
        return r.read(8_000_000), r.headers.get("Content-Type", "")


class SearchBlocked(RuntimeError):
    """The search engine answered with a bot check: wait, never try to get past it."""


SEARCH_CACHE_S = 24 * 3600
SEARCH_GAP_S = 1.5            # searches go one at a time with a pause, so a normal lookup never looks like a flood


def _cached(query: str) -> list[dict] | None:
    import json
    import time
    from contextlib import closing
    with closing(storage.connect()) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS search_cache (query TEXT PRIMARY KEY, ts REAL, results TEXT)")
        row = conn.execute("SELECT ts, results FROM search_cache WHERE query=?", (query,)).fetchone()
    return json.loads(row[1]) if row and row[0] > time.time() - SEARCH_CACHE_S else None


def _remember(query: str, results: list[dict]) -> None:
    import json
    import time
    from contextlib import closing
    with closing(storage.connect()) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS search_cache (query TEXT PRIMARY KEY, ts REAL, results TEXT)")
        conn.execute("INSERT OR REPLACE INTO search_cache VALUES (?, ?, ?)", (query, time.time(), json.dumps(results)))


@sources.track("web")
def web_search(query: str, get=None) -> list[dict]:
    """[{url, title}] from one DuckDuckGo search (the lite page needs no key). Raises SearchBlocked on a bot check."""
    body = (get or _get)(SEARCH_URL + urllib.parse.quote(query))[0].decode("utf-8", "ignore")
    if "anomaly" in body and "result-link" not in body:
        raise SearchBlocked("the search engine asked for a bot check")
    out = []
    for href, title in re.findall(r"<a[^>]+href=\"([^\"]+)\"[^>]*class=.result-link.[^>]*>(.*?)</a>", body, re.S):
        m = re.search(r"uddg=([^&]+)", href)
        url = urllib.parse.unquote(m.group(1)) if m else href
        if url.startswith("http") and not any(s in url for s in SKIP):
            out.append({"url": url, "title": re.sub(r"<[^>]+>|\s+", " ", title).strip()})
    return out


def source_of(url: str, issuer: str = "") -> tuple[str, bool]:
    """('CARE (rating agency)', True) for an official source; (domain, False) for the rest (bond platforms, news, blogs)."""
    host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    for dom, name in OFFICIAL.items():
        if host == dom or host.endswith("." + dom):
            return name, True
    first = (issuer.split() or [""])[0].lower()
    if first and len(first) > 2 and first in host:
        return f"{issuer} (the borrower's own site)", True
    return host, False


def rank(results: list[dict], issuer: str) -> list[dict]:
    """Unique links, official ones first, PDFs before pages, and only those that name the borrower."""
    words = [w for w in re.findall(r"[a-z]+", issuer.lower()) if len(w) > 2]
    seen, out = set(), []
    for r in results:
        key = r["url"].split("#")[0]
        text = (r["url"] + " " + r["title"]).lower().replace("_", " ").replace("-", " ")
        if key in seen or (words and not any(w in text for w in words)):
            continue
        seen.add(key)
        name, official = source_of(key, issuer)
        out.append({**r, "url": key, "source": name, "official": official, "pdf": key.lower().endswith(".pdf")})
    return sorted(out, key=lambda r: (not r["official"], not r["pdf"]))


def text_of(body: bytes, ctype: str, url: str) -> str:
    """Plain text from a PDF (first pages) or a web page."""
    if "pdf" in ctype.lower() or url.lower().endswith(".pdf") or body[:5] == b"%PDF-":
        import pdfplumber
        with pdfplumber.open(io.BytesIO(body)) as pdf:
            return "\n\n".join((p.extract_text() or "") for p in pdf.pages[:MAX_PAGES])[:MAX_CHARS]
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(body, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n")
    return re.sub(r"\n\s*\n+", "\n\n", text)[:MAX_CHARS]


DATE_TOKEN = r"(?:[A-Z][a-z]{2}-\d{1,2}-\d{2,4}|\d{1,2}[-/ ][A-Z][a-z]{2,8}[-/ ,]+\d{2,4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})"
ISIN_ROW = re.compile(rf"(INE[0-9A-Z]{{9}})[^\n%]{{0,80}}?({DATE_TOKEN})?[^\n%]{{0,20}}?(\d{{1,2}}(?:\.\d{{1,3}})?)\s*%[^\n]{{0,20}}?({DATE_TOKEN})")


def _when(token: str) -> date | None:
    from datetime import datetime
    t = re.sub(r"[ ,]+", " ", token.replace("/", "-").replace(".", "-")).strip()
    for fmt in ("%b-%d-%y", "%b-%d-%Y", "%d-%b-%y", "%d-%b-%Y", "%d %B %Y", "%d %b %Y", "%d-%m-%Y", "%d-%m-%y", "%d-%B-%Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def doc_terms(docs: list[dict], today: date | None = None) -> list[dict]:
    """NCDs still running, from the instrument tables in rating reports: [{'isin', 'coupon', 'maturity', 'years', 'source'}], newest maturity first."""
    today, out, seen = today or date.today(), [], set()
    for d in docs:
        for m in ISIN_ROW.finditer(d["text"]):
            mat = _when(m.group(4))
            coupon = float(m.group(3))
            if m.group(1)[7:9] not in ("07", "08"):                  # ISIN code 07/08: debentures; 14 is commercial paper, 16 a deposit
                continue
            if m.group(1) in seen or not mat or mat <= today or not 4 <= coupon <= 25:
                continue
            seen.add(m.group(1))
            out.append({"isin": m.group(1), "coupon": coupon, "maturity": mat.isoformat(), "years": round((mat - today).days / 365.25, 2),
                        "source": d["source"], "url": d["url"]})
    return sorted(out, key=lambda x: x["maturity"], reverse=True)


def stored_docs(key: str) -> list[dict]:
    """Every document kept for this borrower from earlier runs too: the research store grows, so one run's search luck matters less."""
    from contextlib import closing
    with closing(storage.connect()) as conn:
        rows = conn.execute("SELECT doc_id, title, source, url FROM documents WHERE symbol=? AND doc_type='bond_doc'", (key,)).fetchall()
        return [{"title": t, "source": s, "url": u, "official": source_of(u)[1] or "(rating agency)" in s or "own site" in s or s in OFFICIAL.values(), "pdf": u.lower().endswith(".pdf"),
                 "text": "\n\n".join(c[0] for c in conn.execute("SELECT text FROM chunks WHERE doc_id=? ORDER BY idx", (i,)))} for i, t, s, u in rows]


def doc_key(issuer: str) -> str:
    """The 'symbol' the bond's documents are stored under in research.db and LanceDB."""
    return "BOND:" + re.sub(r"[^A-Z0-9]+", "_", issuer.upper()).strip("_")


# ---------------------------------------------------------------- facts read out of the documents

RATING_RE = re.compile(r"\b(CRISIL|ICRA|CARE|IND|ACUITE|ACUITÉ|INFOMERICS|IVR|BWR|BRICKWORK)\s*\]?\s*\(?\s*"
                       r"(AAA|AA\+|AA-|AA|A\+|A-|A|BBB\+|BBB-|BBB|BB\+|BB-|BB|B\+|B-|B|C|D)(?![A-Za-z0-9+\-])"      # not 'A1+' (a short-term rating)
                       r"(?:\s*\(?\s*[;/,(]?\s*(Stable|Positive|Negative|Developing|CE)?)?", re.I)
SCALE = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-", "C", "D"]
AGENCY = {"IND": "India Ratings", "IVR": "Infomerics", "BWR": "Brickwork", "ACUITÉ": "Acuité", "ACUITE": "Acuité", "INFOMERICS": "Infomerics",
          "BRICKWORK": "Brickwork"}
# Real events only: rating rationales always list what 'could lead to a downgrade' and cite the 'policy on default recognition'.
WARN_RE = re.compile(r"\b(downgraded (?:to|from)|revised (?:downwards|down) (?:to|from)|has defaulted|defaulted on|default on (?:its|the) |"
                     r"delays? in (?:debt )?servicing|delayed (?:payment|servicing)|placed (?:on|under) (?:rating |credit )?watch with negative|"
                     r"outlook (?:has been )?revised to negative|issuer not cooperating|moved to (?:the )?non-cooperating)", re.I)
SECURED_RE = re.compile(r"\b(secured|unsecured|subordinated)\b(?:[^.]{0,40})\b(redeemable )?(non[- ]convertible debentures|ncds?|debentures)\b", re.I)


def ratings_in(text: str) -> list[dict]:
    """Every rating mention: [{'agency', 'rating', 'outlook'}], in the order found."""
    out = []
    for m in RATING_RE.finditer(text):
        ag, r, outlook = m.group(1).upper(), m.group(2).upper(), (m.group(3) or "").capitalize()
        if r in SCALE:
            out.append({"agency": AGENCY.get(ag, ag), "rating": r, "outlook": outlook})
    return out


DATE_RE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(20\d\d)\b")


def dated(text: str) -> str:
    """The date a rationale opens with ('October 09, 2026' -> '2026-10-09'), '' when none is in its first lines."""
    m = DATE_RE.search(text[:600])
    if not m:
        return ""
    from datetime import datetime
    return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date().isoformat()


def withdrawn_agencies(docs: list[dict]) -> set[str]:
    """Agencies whose newest rationale for the borrower withdraws its rating: their older ratings no longer apply."""
    newest: dict = {}
    for d in docs:
        if "(rating agency)" not in d["source"] or re.search(r"\bPTCs?\b|securiti[sz]ation", d["title"], re.I):
            continue
        a = d["source"].split(" (")[0]
        when = dated(d["text"])
        if a not in newest or when > newest[a][0]:
            newest[a] = (when, d["title"])
    return {a for a, (_, title) in newest.items() if re.search(r"withdrawn", title, re.I)}


def read_facts(docs: list[dict], skip: set[str] = frozenset()) -> dict:
    """What fixed rules can read from the documents: each agency's rating, warning events, secured or not.

    A rationale opens with its date and the current rating (its history table repeats old ones), so each agency's rating is the first
    one in its newest document. The agencies' own documents count first; ratings quoted elsewhere are used only when no rationale was
    read. The call uses the lowest rating any agency gave in the last 3 years: a friendlier agency cannot hide a stricter one."""
    warnings, secured = [], set()
    own_docs = [d for d in docs if "(rating agency)" in d["source"]]
    by_agency: dict = {}
    for d in sorted(own_docs or docs, key=lambda d: dated(d["text"]), reverse=True):     # newest first; undated last
        firsts = {}
        for r in ratings_in(d["text"]):
            firsts.setdefault(r["agency"], r)
        for a, r in firsts.items():
            if a in skip:                               # that agency has since withdrawn its rating
                continue
            by_agency.setdefault(a, {"rating": r["rating"], "outlook": r["outlook"], "source": d["source"], "url": d["url"], "date": dated(d["text"])})
    for d in docs:
        for m in WARN_RE.finditer(d["text"]):
            line = d["text"][max(0, m.start() - 120): m.end() + 120].replace("\n", " ")
            if not re.search(r"\bno (instance of )?(default|delay)|not defaulted|without any delay|could lead|would lead|may lead", line, re.I):
                warnings.append({"word": m.group(1).lower(), "context": re.sub(r"\s+", " ", line).strip(), "source": d["source"], "url": d["url"]})
        secured |= {m.group(1).lower() for m in SECURED_RE.finditer(d["text"])}
    cutoff = date.today().replace(year=date.today().year - RATING_YEARS).isoformat()
    current = [r for r in by_agency.values() if not r["date"] or r["date"] >= cutoff]   # older ones are out of date
    lowest = max(current, key=lambda r: SCALE.index(r["rating"]), default=None)          # the cautious reading: the lowest current rating
    return {"ratings": by_agency, "worst": lowest, "warnings": warnings[:8], "secured": sorted(secured)}


def verdict(facts: dict, terms: dict | None, gsec: float | None) -> dict:
    """Buy or not, by fixed rules. Returns {'call', 'colour', 'reasons'}.

    No rating found: not enough to judge. Default, delay, downgrade or a negative watch in the documents: do not buy.
    BBB or below: do not buy. AAA: buy. AA+ to AA-: buy if it pays at least 1 point over the government bond. A+ to A-: only a small
    part, and only if it pays at least 3 points more, the price for the extra risk. A rating over a year old: not enough to judge. Unsecured or subordinated: one step stricter."""
    w, reasons = facts["worst"], []
    spread = (terms["ytm"] / 100 - gsec) if terms and terms.get("ytm") is not None and gsec else None
    if not w:
        old = max((r for r in facts["ratings"].values() if r.get("date")), key=lambda r: r["date"], default=None)
        why = (f"The newest rating found is {old['rating']} from {old['source']}, dated {old['date']}: more than {RATING_YEARS} years old, so it may have "
               "changed. Find the latest rating rationale before deciding." if old else
               "No credit rating was found in the documents read. Find the rating rationale before deciding.")
        return {"call": "Not enough to judge", "colour": "gray", "reasons": [why]}
    step = SCALE.index(w["rating"])
    others = [f"{a} {r['rating']}" for a, r in facts["ratings"].items() if r is not w and r["rating"] != w["rating"]]
    reasons.append(f"Credit rating {w['rating']}" + (f" ({w['outlook']})" if w["outlook"] else "") + f" from {w['source'].replace(' (rating agency)', '')}"
                   + (f", dated {w['date']}" if w.get("date") else "") + "."
                   + (f" Other agencies: {', '.join(others)}; the call uses the lowest current one, to be safe." if others else ""))
    serious = facts["warnings"]
    if serious or w["outlook"] == "Negative":                   # a warning counts even when the rating is old
        reasons.append("The documents mention " + (f"'{serious[0]['word']}'" if serious else "a negative outlook") + ": a warning sign.")
        return {"call": "Do not buy", "colour": "red", "reasons": reasons}
    if w.get("date") and (date.today() - date.fromisoformat(w["date"])).days > 365:
        return {"call": "Not enough to judge", "colour": "gray",
                "reasons": reasons + [f"That rating is from {w['date']}, over a year old: ratings of NBFCs can fall fast. Find the latest "
                                      "rating rationale before deciding."]}
    weaker = bool(set(facts["secured"]) & {"unsecured", "subordinated"}) and "secured" not in facts["secured"]
    if weaker:
        step += 1
        reasons.append("The debentures are unsecured or subordinated: repaid after secured lenders if things go wrong.")
    if spread is not None:
        reasons.append(f"Pays {terms['ytm']:.2f}% a year if held to the end, {spread * 100:+.2f} points over the government bond ({gsec:.2%}).")
    if step >= SCALE.index("BBB+"):
        reasons.append(f"{w['rating']} is in the BBB range or below (the lowest investment grade or worse): late or missed payments are a real risk, "
                       "and the extra interest does not change that.")
        return {"call": "Do not buy", "colour": "red", "reasons": reasons}
    if step <= SCALE.index("AA-"):
        need = 0.0 if step <= SCALE.index("AAA") else 0.01        # AAA needs no extra; AA+ to AA- at least 1 point
        if spread is not None and spread < need:
            reasons.append("It pays too little over the government bond for a company's risk (AA-rated bonds should pay at least 1 point more).")
            return {"call": "Do not buy", "colour": "orange", "reasons": reasons}
        return {"call": "Buy", "colour": "green", "reasons": reasons + ([] if spread is not None else ["Its yield was not found: check the price before buying."])}
    if spread is None:
        reasons.append("Its yield was not found, so the extra pay for the risk cannot be checked.")
        return {"call": "Only a small part, after checking the yield", "colour": "orange", "reasons": reasons}
    if spread >= 0.03:                                          # the A range needs at least 3 points for its extra risk
        reasons.append("A-range ratings carry more risk; the extra pay covers it, so keep it to a small part of your money.")
        return {"call": "Buy a small part", "colour": "orange", "reasons": reasons}
    reasons.append("For an A-range rating it should pay at least 3 points over the government bond; it does not.")
    return {"call": "Do not buy", "colour": "red", "reasons": reasons}


# ---------------------------------------------------------------- the pipeline

def research(name: str, progress=None, *, get=None, embed=None, search=None, terms_fn=None, gsec_fn=None) -> dict:
    """Run the whole pipeline for a bond named in plain words ('Navi Finserv NCD May 2028'). `progress(step, detail)` is called as it goes."""
    say = progress or (lambda step, detail="": None)
    issuer, _ = fixed_income.parse_text(name)
    if not issuer:
        raise ValueError("Type the borrower's name, for example 'Navi Finserv NCD' or 'Muthoot Finance NCD 2028'.")
    key = doc_key(issuer)
    import time
    from stock_research import agencies
    direct, down = agencies.all_docs(issuer, get=get)       # the rating agencies' own sites first: no search engine, no bot checks
    say("agencies", f"{len(direct)} rating document{'s' if len(direct) != 1 else ''} straight from "
        + ", ".join(sorted({d['source'].replace(' (rating agency)', '') for d in direct}) or ["no agency"])
        + (f" ({', '.join(down)} did not answer)" if down else ""))
    found, blocked = [], False
    for n, q in enumerate(x.format(n=issuer) for x in SEARCHES):
        res = None if get else _safe(lambda: _cached(q), None)
        if res is None and not blocked:
            if n and not get:
                time.sleep(SEARCH_GAP_S)
            try:
                res = web_search(q, get=get)
                if not get:
                    _safe(lambda: _remember(q, res), None)
            except SearchBlocked:
                blocked, res = True, []
                say("search", "the search engine is asking for a bot check, so searching stops for now (it clears by itself; try again later)")
            except Exception as exc:
                res = []
                say("search", f"“{q}”: failed ({type(exc).__name__})")
        found += res or []
        if res:
            say("search", f"“{q}”: {len(res)} results")
    web = [l for l in rank(found, issuer) if l["url"] not in {d["url"] for d in direct}]
    links = direct + web[:max(0, MAX_DOCS - len(direct))]
    say("found", f"{len(links)} documents to read ({sum(l['official'] for l in links)} official)" if links else
        "nothing found this time: using the documents kept from earlier searches")

    def read(link):
        if link.get("text"):                                  # already read as data (India Ratings' current ratings)
            return {**link, "error": None}
        try:
            body, ctype = (get or _get)(link["url"])
            return {**link, "text": text_of(body, ctype, link["url"]), "error": None}
        except Exception as exc:
            return {**link, "text": "", "error": f"{type(exc).__name__}: {str(exc)[:80]}"}
    with ThreadPoolExecutor(max_workers=max(1, len(links))) as pool:
        tried = list(pool.map(read, links))
    docs = tried
    for d in docs:
        say("read", ("✓ " if d["text"] else "✗ ") + f"{d['source']}: {d['title'][:70] or d['url']}" + (f" ({d['error']})" if d["error"] else ""))
    phrase = re.compile(r"\s+".join(map(re.escape, issuer.split())), re.I)            # 'Muthoot Finance', not 'Muthoot Fincorp'
    about = lambda d: bool(phrase.search(d["title"] + " " + d["text"][:400]))       # about this borrower, not its parent or a namesake
    direct_urls = {d["url"] for d in direct}
    keep = lambda d: d["url"] in direct_urls or len(d["text"]) > 200                  # an agency's short ratings document still counts
    docs = [d for d in docs if keep(d) and d["text"] and about(d)]
    today = date.today().isoformat()
    for d in docs:
        storage.add_document(key, "bond_doc", d["title"] or d["url"], today, d["url"], d["source"], d["text"])
    from stock_research import llm
    added = _safe(lambda: llm.embed_pending(embed=embed), 0)
    say("index", f"{len(docs)} documents in the research store, {added} new passages embedded")
    passages = []
    for q in QUESTIONS:
        for p in _safe(lambda: (search or llm.search)(q, symbol=key, k=2, doc_types=("bond_doc",)), []):
            if p["text"] not in {x["text"] for x in passages}:
                passages.append({**p, "question": q})
    say("retrieve", f"{len(passages)} passages picked for the questions a buyer asks")
    terms = _safe(lambda: (terms_fn or fixed_income.all_bond_terms)(issuer), [])
    tm = terms[fixed_income.best_bond(terms, name)] if terms else None
    gsec = _safe(lambda: (gsec_fn or fixed_income.gsec_yield)(), None)
    gsec = gsec[0] if gsec else None
    known = {d["url"] for d in docs}
    every = docs + [d for d in _safe(lambda: stored_docs(key), []) if d["url"] not in known and about(d)]
    gone = withdrawn_agencies(every)                                 # an agency whose newest word is a withdrawal no longer rates it
    every = [d for d in every if agencies._own(d["title"])]          # pooled-loan (PTC) and withdrawn ratings are not the borrower's own
    facts = read_facts(every, skip=gone)
    facts["from_docs"] = len(every)
    say("decide", f"reading {len(every)} documents about {issuer} ({len(every) - len(docs)} kept from earlier searches)")
    from_reports = doc_terms(every)
    if not tm and from_reports:                                # not traded anywhere we can see: the terms its rating report lists
        x = from_reports[0]
        tm = {"name": f"{issuer} NCD {x['isin']}", "isin": x["isin"], "coupon": x["coupon"], "ytm": x["coupon"], "maturity": x["maturity"],
              "years": x["years"], "price": None, "face": None, "rating": "", "source": x["source"],
              "check": "from its rating report, not a market price: the yield assumes you buy at face value"}
    call = verdict(facts, tm, gsec)
    say("decide", call["call"])
    from stock_research import allocation
    size = _safe(lambda: allocation.size_bond(issuer, call["call"], (facts["worst"] or {}).get("rating"), allocation.profile()), None)
    return {"issuer": issuer, "key": key, "report_terms": from_reports, "blocked": blocked, "size": size, "docs": [{k: d[k] for k in ("url", "title", "source", "official", "pdf")} for d in every],
            "new_docs": len(docs),
            "failed": [{"url": d["url"], "source": d["source"], "error": d["error"] or "too little text"} for d in tried if d not in docs],
            "passages": passages, "terms": terms, "picked": tm, "gsec": gsec, "facts": facts, "verdict": call}


def _safe(fn, default):
    try:
        return fn()
    except Exception as exc:
        log.info("bond research step failed: %s", exc)
        return default


BOND_FORMAT = """Write for someone deciding whether to buy this bond. Use only the fact sheet, and quote the documents only through it.

**Bottom line:** one sentence that states the call exactly as the fact sheet gives it (Buy / Buy a small part / Do not buy / Not enough to judge)
and the main reason.

**Key numbers:**
- rating(s) with agency and outlook, the yield and what it pays over the government bond, maturity, secured or not

**Watch out:**
- the risks the documents name (cite the fact), and what to check before buying

**Not covered:** what the documents did not say that matters (leave out if nothing)"""
BOND_REQUIRED = ["**Bottom line:**", "**Key numbers:**", "**Watch out:**"]


def subject(r: dict, name: str) -> dict:
    """The fact sheet subject the local model writes from: Python's call and reasons, the terms, and the retrieved passages."""
    v, f, tm = r["verdict"], r["facts"], r["picked"]
    lines = [f"Bond researched: {name} (borrower {r['issuer']}). The call, decided by fixed Python rules: {v['call']}."]
    lines += [f"Reason for the call: {x}" for x in v["reasons"]]
    if r.get("size"):
        lines.append(f"How much (Python rules): {r['size']['line']}.")
    lines += [f"Rating found: {a} rated it {x['rating']}" + (f" ({x['outlook']})" if x["outlook"] else "") + f", in a document from {x['source']}."
              for a, x in f["ratings"].items()]
    if f["secured"]:
        lines.append("The documents describe the debentures as: " + ", ".join(f["secured"]) + ".")
    lines += [f"Warning word '{w['word']}' in {w['source']}: \"{w['context'][:220]}\"" for w in f["warnings"][:4]]
    if tm and fixed_income.typed_terms(name) and fixed_income.bond_match(r["terms"], name) is None:
        lines.append("No bond matching the maturity or coupon typed was found; the terms below are of this borrower's closest listed bond.")
    if tm:
        price = f", price ₹{tm['price']:,.2f} for ₹{tm['face']:,.0f} face value" if tm.get("price") else ""
        lines.append(f"Bond terms ({tm.get('source', 'bond platform')}): {tm['coupon']:g}% coupon, matures {tm['maturity']}, yield {tm['ytm']:g}% a year{price}"
                     + (f" ({tm['check']})" if tm.get("check") else "") + ".")
    else:
        lines.append("The bond's own terms (coupon, price, maturity) were not found on the bond platform, NSE or in its rating reports.")
    lines += [f"NCD still running, from {x['source']}: {x['isin']}, {x['coupon']:g}% coupon, matures {x['maturity']}." for x in r.get("report_terms", [])[:4]]
    if r["gsec"]:
        lines.append(f"The government's 10-year bond pays {r['gsec']:.2%} a year.")
    lines += [f"From the document '{p['title'][:80]}' ({p['source']}), about {p['question']}: \"{re.sub(r'\s+', ' ', p['text'])[:600]}\""
              for p in r["passages"][:8]]
    if not r["docs"]:
        lines.append("No documents about this bond could be read online.")
    return {"symbol": None, "name": name, "sector": "Bond", "kind": "bond", "notes": lines, "format": BOND_FORMAT, "required": BOND_REQUIRED,
            "own_facts_only": True}


TAX_CESS = 0.04


def after_tax(rate_pct: float, slab: float) -> float:
    """A yearly rate after income tax at your slab plus 4% cess (bond and NCD interest is taxed at the slab)."""
    return rate_pct * (1 - slab / 100 * (1 + TAX_CESS))


def fact_rows(r: dict, slab: float = 30.0) -> list[dict]:
    """The bond in five facts: rating, what it pays (before and after your tax), until when, against the government bond, selling."""
    f, tm, w = r["facts"], r.get("picked"), (r["facts"] or {}).get("worst")
    rows = []
    if w:
        same = [a for a, x in f["ratings"].items() if x["rating"] == w["rating"]]
        rows.append({"Fact": "Rating", "Value": f"{w['rating']}" + (f" {w['outlook'].lower()}" if w.get("outlook") else "")
                     + (f" · {', '.join(same)} agree" if len(same) > 1 else f" · {w['source'].replace(' (rating agency)', '')}")})
    if tm and tm.get("ytm") is not None:
        rows.append({"Fact": "Pays", "Value": f"{tm['ytm']:g}% a year · {after_tax(tm['ytm'], slab):.1f}% after your {slab:g}% tax"
                     + (f" · {tm['freq_text']}" if tm.get("freq_text") and "not shown" not in tm["freq_text"] else "")})
        years = tm.get("years")
        rows.append({"Fact": "Until", "Value": f"{tm['maturity']}" + (f" (about {years:.1f} years)" if years else "")})
        if r.get("gsec"):
            gap = tm["ytm"] - r["gsec"] * 100
            rows.append({"Fact": "vs govt bond", "Value": f"{gap:+.1f} points before tax · {after_tax(gap, slab):+.1f} after"})
        from stock_research import fixed_income
        ppf = fixed_income.SCHEMES["ppf"].rate
        rows.append({"Fact": "vs tax-free PPF", "Value": f"PPF pays {ppf:g}% tax-free; this pays {after_tax(tm['ytm'], slab):.1f}% after your tax"})
    if f.get("secured"):
        rows.append({"Fact": "Security", "Value": "secured" if "secured" in f["secured"] else ", ".join(f["secured"])})
    rows.append({"Fact": "Selling early", "Value": "listed NCDs often trade little: it may be hard to sell before maturity, or only at a discount"})
    return rows
