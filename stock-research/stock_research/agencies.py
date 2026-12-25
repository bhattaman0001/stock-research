"""A bond borrower's rating documents, fetched straight from the rating agencies' own sites: no search engine, so no bot checks.

  CARE          : company autocomplete -> the latest rating report PDF (securitisation pools left out)
  ICRA          : keyword search of its rating rationales -> each rationale PDF, newest first
  CRISIL        : its full company-name list (the exact name) -> the rationale feed -> rationale pages
  India Ratings : issuer search -> the issuer's current ratings as data, turned into a short dated document

Each returns [{'url', 'title', 'source', 'official', 'pdf'}] (India Ratings also gives 'text'). A failing agency is reported, never fatal.
"""

import json
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from stock_research import sources

CARE_URL = "https://www.careratings.com"
ICRA_URL = "https://www.icra.in"
CRISIL_FEED = ("https://www.crisilratings.com/content/crisilratings/en/home/our-business/ratings/rating-rationale/_jcr_content/"
               "wrapper_100_par/ratingresultlisting")
CRISIL_DOCS = "https://www.crisilratings.com/mnt/winshare/Ratings/RatingList/RatingDocs/"
INDRA_URL = "https://www.indiaratings.co.in"
PER_AGENCY = 3
_crisil_names: dict = {}


@sources.track("agencies")
def _get(url: str) -> tuple[bytes, str]:
    from stock_research import bond_research
    return bond_research._get(url)


def _json(get, url: str):
    return json.loads((get or _get)(url)[0].decode("utf-8", "ignore"))


def _named(issuer: str) -> re.Pattern:
    """Matches the borrower's name as a phrase: 'Muthoot Finance' but not 'Muthoot Fincorp'."""
    return re.compile(r"\b" + r"\s+".join(map(re.escape, issuer.split())) + r"\b", re.I)


# Not the borrower's own current rating: pooled loans it sold (PTCs, securitisation) are rated separately and usually higher, and a
# withdrawn rating no longer applies.
NOT_ITS_OWN = re.compile(r"\bPTCs?\b|securiti[sz]ation|pass[- ]through|withdrawn|originat", re.I)


def _own(title: str) -> bool:
    return not NOT_ITS_OWN.search(title or "")


def _doc(url: str, title: str, source: str, **extra) -> dict:
    return {"url": url, "title": title, "source": source, "official": True, "pdf": url.lower().split("?")[0].endswith(".pdf"), **extra}


def care(issuer: str, get=None) -> list[dict]:
    found = _json(get, f"{CARE_URL}/api/autocomplete?q={urllib.parse.quote(issuer)}").get("companies") or []
    name = _named(issuer)
    hits = [c for c in found if name.search(c.get("companyName") or "") and _own(c["companyName"]) and _own(c.get("latestPr") or "")
            and c.get("latestPrPdfUrl")]
    return [_doc(CARE_URL + c["latestPrPdfUrl"], f"{c['companyName']} ({(c.get('latestPrDate') or '')[:10]})", "CARE (rating agency)")
            for c in hits[:PER_AGENCY]]


def icra(issuer: str, get=None) -> list[dict]:
    page = (get or _get)(f"{ICRA_URL}/Rating/AllRatingRationales?Keyword={urllib.parse.quote(issuer)}")[0].decode("utf-8", "ignore")
    name = _named(issuer)
    rows = {int(i): re.sub(r"\s+", " ", t).strip() for i, t in re.findall(r'href="/Rationale/ShowRationaleReport\?Id=(\d+)">([^<]+)</a>', page)}
    newest = sorted((i for i, t in rows.items() if name.search(t) and _own(t)), reverse=True)[:PER_AGENCY]
    return [_doc(f"{ICRA_URL}/Rating/GetRationalReportFilePdf?Id={i}", rows[i], "ICRA (rating agency)") | {"pdf": True} for i in newest]


def crisil(issuer: str, get=None) -> list[dict]:
    today = date.today().isoformat()
    if _crisil_names.get("day") != today or get is not None:           # the full list is about 1.6 MB: fetched once a day
        _crisil_names.update(day=today, names=[x["value"] for x in _json(get, f"{CRISIL_FEED}.suggest.RR.company_name.json")])
    name = _named(issuer)
    out = []
    for company in [n for n in _crisil_names["names"] if name.search(n)][:2]:
        feed = _json(get, f"{CRISIL_FEED}.results.json?cmd=RR&start=0&limit=10&filters="
                          + urllib.parse.quote(json.dumps({"company_name": company})))
        out += [_doc(CRISIL_DOCS + urllib.parse.quote(d["ratingFileName"]), f"{d.get('heading', company)} ({d.get('ratingDate', '')})",
                     "CRISIL (rating agency)") for d in feed.get("docs", [])
                if d.get("ratingFileName") and _own(d.get("heading", "")) and name.search(d.get("heading", ""))]
    return out[:PER_AGENCY]


def india_ratings(issuer: str, get=None, today: date | None = None) -> list[dict]:
    """India Ratings' issuer page is built in the browser, so its current ratings are read as data and written up as one short document,
    dated today (the day they were read), in the same wording its press releases use ('IND BBB+ / Stable')."""
    today = today or date.today()
    name = _named(issuer)
    found = _json(get, f"{INDRA_URL}/home/GetSearch?searchKey={urllib.parse.quote(issuer)}").get("issuerList") or []
    out = []
    for iss in [i for i in found if name.search(i.get("name") or "")][:1]:
        details = _json(get, f"{INDRA_URL}/home/GetIssuerDetails?issuerId={iss['issuerID']}&noOfShowEntry=20")
        ratings = (details[0] if details else {}).get("ratingsList") or []
        if not ratings:
            continue
        title = (details[0].get("name") or iss["name"]).split(" (Formerly")[0]
        lines = [f"India Ratings current ratings for {title}, {today:%B %d, %Y}."]
        lines += [f"{r['instrumentName']}: INR {r.get('amount')} million, {r['rating']}." for r in ratings]
        out.append(_doc(f"{INDRA_URL}/search/issuerid/{iss['issuerID']}", f"{title}: current ratings", "India Ratings (rating agency)",
                        text="\n".join(lines)))
    return out


AGENCIES = {"CARE": care, "ICRA": icra, "CRISIL": crisil, "India Ratings": india_ratings}


def all_docs(issuer: str, get=None) -> tuple[list[dict], list[str]]:
    """(documents from every agency that answered, names of those that failed), asked all at once."""
    def ask(item):
        label, fn = item
        try:
            return label, fn(issuer, get=get), None
        except Exception as exc:
            return label, [], f"{type(exc).__name__}"
    with ThreadPoolExecutor(max_workers=len(AGENCIES)) as pool:
        results = list(pool.map(ask, AGENCIES.items()))
    return [d for _, docs, _ in results for d in docs], [label for label, _, err in results if err]
