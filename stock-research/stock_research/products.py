"""Mutual funds (AMFI NAVs via mfapi.in) and the finder that lists everything a typed name could be.

Parts (each section below keeps its own notes):
  funds: Indian mutual funds from mfapi.in (free, no key; it republishes AMFI's daily NAVs).
  finder: One search box for every kind of investment: work out what the typed name could be, and list every match.
"""

import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from stock_research import sources
from stock_research import config, fixed_income, market_data, news


# ====================================================================================================
# funds
# Indian mutual funds from mfapi.in (free, no key; it republishes AMFI's daily NAVs).
#
# search(text)  -> [{code, name}]
# analyse(code) -> a fund card: latest NAV, returns over 1/3/5 years, worst fall, and plain facts for the chat model.
# ====================================================================================================

API = "https://api.mfapi.in/mf"


@sources.track("amfi")
def _get(url: str):
    req = urllib.request.Request(url, headers=news.UA)
    with urllib.request.urlopen(req, timeout=15, context=config.SSL_CONTEXT) as r:
        return json.loads(r.read().decode("utf-8"))


GENERIC = {"fund", "funds", "debt", "plan", "direct", "regular", "growth", "scheme", "the", "mutual", "mf", "option", "of", "india"}


def amfi_search(text: str, limit: int = 8) -> list[dict]:
    """Fund names from AMFI's own daily list that contain every meaningful word typed ('HDFC Short Term Debt' finds 'HDFC Short Term
    Fund'), Direct-Growth first. Used when mfapi.in's search finds nothing for the exact wording."""
    from stock_research import fund_rank
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in GENERIC]
    if not words:
        return []
    out, seen = [], set()
    for line in fund_rank._navall_text().splitlines():
        parts = line.split(";")
        if len(parts) < 6 or not parts[0].strip().isdigit():
            continue
        name = parts[3].strip()
        low = name.lower()
        if all(re.search(rf"\b{re.escape(w)}", low) for w in words):
            plan, option = (parts[4].strip(), parts[5].strip()) if len(parts) >= 8 else ("", "")
            label = f"{name} - {plan} - {option}" if plan else name
            if label not in seen:
                seen.add(label)
                out.append({"code": int(parts[0]), "name": label})
    out.sort(key=lambda r: ("direct" not in r["name"].lower(), "growth" not in r["name"].lower() or "idcw" in r["name"].lower()))
    return out[:limit]


def search_funds(text: str, get=None, limit: int = 8) -> list[dict]:
    rows = (get or _get)(f"{API}/search?q={urllib.parse.quote(text.strip())}") or []
    if not rows and get is None:
        try:
            return amfi_search(text, limit)
        except Exception:
            return []
    rows = sorted(rows, key=lambda r: ("direct" not in r["schemeName"].lower(), "growth" not in r["schemeName"].lower()))   # Direct-Growth first: the usual choice
    return [{"code": int(r["schemeCode"]), "name": r["schemeName"]} for r in rows[:limit]]


def _cagr(navs: list[tuple[datetime, float]], years: float) -> float | None:
    """Yearly growth over the last `years`, or None when the fund is younger than that."""
    end_d, end_v = navs[-1]
    target = end_d.replace(year=end_d.year - int(years)) if years >= 1 else end_d
    past = [(d, v) for d, v in navs if d <= target]
    if not past:
        return None
    d0, v0 = past[-1]
    span = (end_d - d0).days / 365.25
    return (end_v / v0) ** (1 / span) - 1 if span > 0 and v0 > 0 else None


def analyse_fund(code: int, get=None) -> dict:
    raw = (get or _get)(f"{API}/{code}")
    data = raw.get("data") or []
    if not data:
        raise ValueError("No NAV history was published for this fund.")
    navs = sorted((datetime.strptime(r["date"], "%d-%m-%Y"), float(r["nav"])) for r in data if float(r["nav"]) > 0)
    peak, worst = 0.0, 0.0
    for _, v in navs:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    meta = raw.get("meta", {})
    name = meta.get("scheme_name", str(code))
    card = {"code": code, "name": name, "house": meta.get("fund_house", ""), "category": meta.get("scheme_category", ""),
            "nav": navs[-1][1], "as_of": navs[-1][0].strftime("%d %b %Y"), "since": navs[0][0].strftime("%b %Y"),
            "returns": {f"{y} year{'s' if y > 1 else ''}": _cagr(navs, y) for y in (1, 3, 5)}, "worst_fall": worst,
            "direct": "direct" in name.lower(), "growth": "growth" in name.lower(),
            "history": [(d.strftime("%Y-%m-%d"), v) for d, v in navs[-5 * 252:]]}
    card["notes"] = [f"Fund house: {card['house']}. Category: {card['category']}.", f"Latest NAV ₹{card['nav']:.2f} on {card['as_of']}, history since {card['since']}."]
    try:
        official = news.amfi_nav(code)
    except Exception:
        official = None
    card["official_nav"] = official
    if official:
        card["notes"].append(f"Official NAV from AMFI (the industry body): ₹{official['nav']:.4f} on {official['date']}.")
    card["notes"] += [f"Yearly return over {k}: {v:.1%}." for k, v in card["returns"].items() if v is not None]
    card["notes"].append(f"Worst fall from a peak in its history: {worst:.0%}.")
    card["notes"].append("Direct plan (lower yearly fee)." if card["direct"] else "Regular plan: the yearly fee includes a distributor commission; a Direct plan of the same fund costs less.")
    card["rank"] = None
    if get is None:                                   # where it stands in its category (fund_rank); skipped when the history was passed in
        from stock_research import fund_rank
        try:
            card["rank"] = fund_rank.position(code, card["category"], name)
        except Exception:
            card["rank"] = None
        if card["rank"]:
            card["notes"] += fund_rank.rank_lines(card["rank"])
    return card


# ====================================================================================================
# finder
# One search box for every kind of investment: work out what the typed name could be, and list every match.
#
# Online, in parallel: NSE/BSE listings (Yahoo) and Indian mutual funds (mfapi.in). Then the kinds that have no public price feed
# (a bond or NCD, a fixed deposit, anything else) are always offered too, so the person can say what it is when the web finds nothing.
#
# Each match: {"category", "label", "detail", "payload"}. Categories: scheme (government small savings, matched offline), listed, fund, bond, fd, other.
# ====================================================================================================

LISTED_KIND = {"stock": "Company share", "bank": "Bank share", "reit": "Property or infrastructure trust (REIT/InvIT)", "etf": "Exchange-traded fund (ETF)",
               "bond_fund": "Bond or gold ETF", "index": "Market index"}
TYPED = {"bond": ("Bond, NCD, G-Sec or gold bond", "You type its printed terms; the app fetches the government yield, the company behind it and rating news"),
         "fd": ("Fixed deposit", "Bank or company FD: you type the rate and years; the app works out what you get after tax and inflation"),
         "other": ("Something else", "PPF, NPS, gold, property, insurance, crypto...: the local model explains it in the question section")}

HINT_WORDS = {   # whole words only, so "fd" never matches inside another word; phrases with a space count double
    "bond": {"bond", "bonds", "ncd", "ncds", "debenture", "debentures", "gsec", "sdl", "sgb", "tbill", "sovereign", "coupon", "perpetual", "tax free bond"},
    "fd": {"fd", "fds", "deposit", "deposits", "rd", "fixed deposit", "recurring deposit", "term deposit"},
    "other": {"ppf", "nps", "epf", "vpf", "elss", "ulip", "insurance", "crypto", "bitcoin", "gold", "silver", "property", "land", "pms", "aif",
              "nsc", "kvp", "scss", "sukanya", "annuity", "post office"},
}


def hint(text: str) -> list[str]:
    """Which typed-in categories the words point to, most likely first. Decides the order of the fallback options."""
    words = set(re.findall(r"[a-z]+", text.lower().replace("g-sec", "gsec").replace("t-bill", "tbill")))
    low = " " + " ".join(re.findall(r"[a-z]+", text.lower())) + " "
    score = {"bond": 0, "fd": 0, "other": 0}
    for cat, keys in HINT_WORDS.items():
        score[cat] += sum(1 for k in keys if (k in words) if " " not in k) + sum(2 for k in keys if " " in k and f" {k} " in low)
    if "gold" in words and words & {"sgb", "sovereign", "bond", "bonds"}:       # "gold bond" is a bond, plain "gold" is something else
        score["other"] -= 1
    return [c for c in sorted(score, key=lambda c: -score[c]) if score[c] > 0]


def find(text: str, listed_fn=None, fund_fn=None) -> dict:
    """{"matches": [...], "errors": [...]} for what was typed. Never raises: a failed source is reported, the others still count."""
    text = text.strip()
    if len(text) < 2:
        raise ValueError("Type at least two letters.")
    sources = {"listed shares and funds": lambda: (listed_fn or market_data.search_listed)(text), "mutual funds": lambda: (fund_fn or search_funds)(text)}
    results, errors = {}, []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {k: pool.submit(fn) for k, fn in sources.items()}
        for k, f in futures.items():
            try:
                results[k] = f.result() or []
            except Exception as exc:
                results[k] = []
                errors.append(f"{k}: {type(exc).__name__}: {str(exc)[:80]}")
    matches = [{"category": "scheme", "label": sc.name, "detail": f"Government small-savings scheme · {sc.rate}% a year", "payload": {"key": sc.key}}
               for sc in fixed_income.match_schemes(text)]
    matches += [{"category": "listed", "label": c["name"], "detail": f"{LISTED_KIND.get(c['kind'], 'Listed')} · {c['symbol']} · {c['exchange']}", "payload": c}
               for c in results["listed shares and funds"]]
    matches += [{"category": "fund", "label": f["name"], "detail": "Mutual fund (NAV from AMFI)", "payload": f} for f in results["mutual funds"]]
    order = hint(text)
    order += [k for k in TYPED if k not in order]
    matches += [{"category": k, "label": TYPED[k][0], "detail": TYPED[k][1], "payload": {"text": text}} for k in order]
    return {"matches": matches, "errors": errors}
