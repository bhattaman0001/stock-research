"""Fixed income: bond maths and questions, fixed deposits, government small-savings schemes, bond terms and online bond lookup.

Parts (each section below keeps its own notes):
  bonds: Bond maths and two-path questions for any Indian bond: G-Sec, state loan (SDL), Sovereign Gold Bond, corporate bond/NCD, tax-free bond.
  deposits: Fixed deposits: what you get back, after tax and after rising prices. Pure arithmetic on the terms you type.
  savings_schemes: Government small-savings schemes (Post Office and banks): official rates built in, each worked out the way it really pays.
  bond_terms: A listed bond's own terms (coupon, yield, rating, payout frequency, maturity, minimum lot), read from its public page on
  bond_lookup: What can be fetched about a bond from the internet, in parallel:
"""

import html
import logging
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime

from stock_research import config, market_data, news


# ====================================================================================================
# bonds
# Bond maths and two-path questions for any Indian bond: G-Sec, state loan (SDL), Sovereign Gold Bond, corporate bond/NCD, tax-free bond.
#
# The bond's own terms (coupon, maturity, price) have no free, reliable public feed, so the user types them. What IS fetched online
# (see bond_lookup.py) is the context around it: the issuer's financial health, rating and borrowing news, and the government
# bond yield to compare against. Python does every number; no model is involved here.
# ====================================================================================================

BOND_TYPES = {
    "corporate": "Company bond or NCD",
    "gsec": "Government security (G-Sec)",
    "sdl": "State government loan (SDL)",
    "taxfree": "Tax-free bond",
    "sgb": "Sovereign Gold Bond (SGB)",
}
RATINGS = ["Not sure", "Sovereign (government)", "AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB or below"]
_SAFE = {"Sovereign (government)", "AAA"}
_RISKY = {"A", "A-", "BBB or below"}

BOND_HELP = {
    "ytm": "The yearly return you earn if you buy at this price and hold until the bond is repaid, counting every interest payment and any gain or loss between what you pay and what you get back. Like the interest rate on a bank FD, but worked out from the price you actually pay.",
    "current_yield": "Yearly interest divided by the price you pay. A bond paying ₹80 a year that you buy for ₹1,000 gives 8%. It ignores any gain or loss when the bond is repaid.",
    "coupon": "The fixed interest the bond pays each year, as a percentage of its printed value.",
    "duration": "How much the price reacts when interest rates change, measured in years. 5 means the price falls about 5% if market interest rates rise by 1 point, and rises about 5% if they fall by 1 point.",
    "shock": "What the price would do if market interest rates moved by 1 percentage point. This only matters if you sell before the bond is repaid.",
    "aftertax": "The yearly return after income tax on the interest, at the tax rate you entered. Compare it with a bank FD's after-tax return for a fair comparison.",
    "spread": "How much more or less the bond pays than a bank FD each year.",
    "price_gap": "Bought below the printed value, you gain the difference when it is repaid. Bought above it, you lose the difference.",
    "years": "Years left until the issuer repays the printed value. You can sell earlier on the exchange, but the price that day may be lower or higher.",
    "rating": "A credit rating is an agency's opinion of how likely the borrower is to pay on time. AAA is strongest. Below A the chance of missed payments rises a lot.",
    "gsec": "The yield on the Government of India's 10-year bond: what lending to the government pays. A company bond should pay more than this, because a company is riskier than the government.",
    "issuer": "How financially healthy the company behind the bond is, using the same health score as on the Company page. A bond is only as safe as the borrower's ability to repay.",
}


@dataclass
class Bond:
    kind: str
    face: float            # printed value repaid at maturity, usually 100 or 1,000
    coupon_pct: float      # yearly interest, % of face
    price: float           # what you would pay now, per face value
    years: float           # years left to maturity
    freq: int = 2          # interest payments a year (G-Sec: 2, many corporates: 1 or 12)
    rating: str = "Not sure"
    tax_pct: float = 30.0  # your income-tax slab, %
    fd_pct: float = 7.0    # what a bank FD pays you, %




def price_at_yield(b: Bond, y: float) -> float:
    """Price per face value when the market yield is `y` (a fraction, e.g. 0.07)."""
    n = b.years * b.freq                             # periods left, possibly fractional
    c = b.face * b.coupon_pct / 100 / b.freq
    r = y / b.freq
    pv, t = 0.0, n
    while t > 1e-9:                                  # interest dates counted back from maturity: n, n-1, n-2, ...
        pv += c / (1 + r) ** t
        t -= 1
    return pv + b.face / (1 + r) ** n


def ytm(b: Bond) -> float | None:
    """Yield to maturity (a fraction) found by bisection; None if the price implies no sensible yield."""
    lo, hi = -0.5, 1.0
    if price_at_yield(b, lo) < b.price or price_at_yield(b, hi) > b.price:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if price_at_yield(b, mid) > b.price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2






def _q(question: str, light: str, answer: str, help_: str = "", strength: int = 1) -> dict:
    """light: 'pro' supports the action of that path, 'con' argues against it, 'neutral' is information only.
    strength: 2 when the facts are clearly one-sided (shaded darker on screen), 1 when they only lean."""
    return {"q": question, "light": light, "answer": answer, "help": help_, "strength": strength if light != "neutral" else 0}


def _money(v: float) -> str:
    return f"₹{v:,.2f}"














# ====================================================================================================
# deposits
# Fixed deposits: what you get back, after tax and after rising prices. Pure arithmetic on the terms you type.
# ====================================================================================================

COMPOUNDING = {"Every 3 months (most banks)": 4, "Every month": 12, "Every 6 months": 2, "Once a year": 1}


@dataclass
class Deposit:
    amount: float
    rate_pct: float
    years: float
    per_year: int = 4
    tax_pct: float = 30.0
    inflation_pct: float = 5.0




# ====================================================================================================
# savings_schemes
# Government small-savings schemes (Post Office and banks): official rates built in, each worked out the way it really pays.
#
# The Finance Ministry resets these rates every quarter. UPDATE `RATES` and `RATES_AS_OF` when a new quarter is announced
# (indiapost.gov.in or the Ministry of Finance notification, usually published on the last working day before the quarter).
#
# How each one pays (`how`):
#   payout      : interest paid out to you every period, the deposit comes back at the end (MIS, SCSS)
#   cumulative  : interest added to the deposit and paid at the end (NSC: once a year; Time Deposit: every quarter)
#   doubling    : KVP doubles in a fixed number of months
#   yearly      : you put money in every year (PPF, Sukanya Samriddhi), it compounds once a year
#   monthly     : you put money in every month (Recurring Deposit), it compounds every quarter
# ====================================================================================================

RATES_AS_OF = "October to December 2026 (unchanged for many quarters)"


@dataclass(frozen=True)
class Scheme:
    key: str
    name: str
    aliases: tuple[str, ...]
    rate: float                    # % a year
    how: str
    years: float
    per_year: int = 1              # payouts (payout) or compounding (cumulative) per year
    pay_years: int = 0             # yearly schemes: how many years you pay in
    months_to_double: int = 0
    min_amount: float = 1000
    max_amount: float | None = None
    tax_free: bool = False         # interest free of income tax
    sec80c: bool = False           # the deposit counts for the ₹1.5 lakh Section 80C deduction (old tax regime)
    who: str = "Any resident Indian adult; joint accounts allowed."
    note: str = ""
    lock_years: float | None = None  # how long money is locked, when not the whole term (None: the term)


SCHEMES = {s.key: s for s in [
    Scheme("mis", "Post Office Monthly Income Scheme (MIS)", ("monthly income scheme", "mis", "pomis", "monthly income"), 7.4, "payout", 5, per_year=12,
           max_amount=900000, note="Limit ₹9 lakh single, ₹15 lakh joint. Closing before 1 year is not allowed; 1-3 years costs 2% of the deposit, 3-5 years 1%."),
    Scheme("scss", "Senior Citizens Savings Scheme (SCSS)", ("senior citizen savings", "senior citizens savings", "scss", "senior citizen"), 8.2, "payout", 5, per_year=4,
           max_amount=3000000, sec80c=True, who="Age 60 or above (55-60 for some retired employees).",
           note="Limit ₹30 lakh. Can be extended by 3 years. Interest above ₹50,000 a year has tax deducted (TDS)."),
    Scheme("nsc", "National Savings Certificate (NSC)", ("national savings certificate", "nsc"), 7.7, "cumulative", 5, per_year=1, sec80c=True,
           note="No upper limit. Locked for 5 years. The interest earned each year (except the last) also counts for 80C because it is reinvested."),
    Scheme("kvp", "Kisan Vikas Patra (KVP)", ("kisan vikas patra", "kvp"), 7.5, "doubling", 115 / 12, months_to_double=115,
           note="No upper limit. Doubles your money in 115 months (9 years 7 months). Can be closed after 2 years 6 months."),
    Scheme("ppf", "Public Provident Fund (PPF)", ("public provident fund", "ppf"), 7.1, "yearly", 15, pay_years=15, min_amount=500, max_amount=150000,
           tax_free=True, sec80c=True, note="₹500 to ₹1.5 lakh a year. 15 years, then extendable in 5-year blocks. Partial withdrawal from year 7; loans from year 3. "
           "Tax-free at all three stages (deposit, interest, maturity)."),
    Scheme("ssy", "Sukanya Samriddhi Yojana (SSY)", ("sukanya samriddhi", "sukanya", "ssy"), 8.2, "yearly", 21, pay_years=15, min_amount=250, max_amount=150000,
           tax_free=True, sec80c=True, who="Opened by a parent for a daughter under 10 years old.",
           note="₹250 to ₹1.5 lakh a year for 15 years; matures 21 years after opening. Up to half can be taken out for education after she turns 18. Tax-free."),
    Scheme("td1", "Post Office Time Deposit, 1 year", ("time deposit 1", "1 year time deposit", "1 year td", "td 1"), 6.9, "cumulative", 1, per_year=4),
    Scheme("td2", "Post Office Time Deposit, 2 years", ("time deposit 2", "2 year time deposit", "2 year td", "td 2"), 7.0, "cumulative", 2, per_year=4),
    Scheme("td3", "Post Office Time Deposit, 3 years", ("time deposit 3", "3 year time deposit", "3 year td", "td 3"), 7.1, "cumulative", 3, per_year=4),
    Scheme("td5", "Post Office Time Deposit, 5 years", ("time deposit 5", "5 year time deposit", "5 year td", "td 5", "time deposit", "post office fd"), 7.5,
           "cumulative", 5, per_year=4, sec80c=True, note="Only the 5-year Time Deposit counts for 80C. Interest is worked out quarterly and paid once a year; "
           "here it is shown left in, which is what you get if you reinvest it."),
    Scheme("rd", "Post Office Recurring Deposit (RD)", ("recurring deposit", "post office rd", "rd"), 6.7, "monthly", 5, min_amount=100,
           note="A fixed amount every month for 5 years. Missing a month costs a small fee; four missed months in a row close the account."),
    Scheme("posa", "Post Office Savings Account", ("post office savings account", "post office savings", "posa"), 4.0, "cumulative", 1,
           per_year=1, min_amount=500, lock_years=0,
           note="A savings account: no lock, withdraw any time. Interest is added once a year; up to ₹10,000 a year of it is tax-free "
                "under Section 80TTA (old tax regime)."),
]}
SCHEMES["frsb"] = Scheme(       # its rate is the NSC rate plus 0.35%, reset every 1 January and 1 July
    "frsb", "RBI Floating Rate Savings Bonds", ("floating rate savings bonds", "rbi bonds", "frsb", "rbi floating rate"),
    round(SCHEMES["nsc"].rate + 0.35, 2), "payout", 7, per_year=2,
    who="Resident Indians (not NRIs).",
    note="Interest paid every 1 January and 1 July; the rate resets each half-year to the NSC rate plus 0.35%. Locked for 7 years "
         "(earlier only from age 60). No upper limit. Interest is taxed at your slab.")

AMOUNT_LABEL = {"payout": "Amount you deposit once (₹)", "cumulative": "Amount you deposit once (₹)", "doubling": "Amount you deposit once (₹)",
                "yearly": "Amount you put in each year (₹)", "monthly": "Amount you put in each month (₹)"}
DEFAULT_AMOUNT = {"payout": 500000.0, "cumulative": 100000.0, "doubling": 100000.0, "yearly": 150000.0, "monthly": 5000.0}
FAMILY_WORDS = ("post office", "small savings", "small saving", "government scheme", "govt scheme")


def match_schemes(text: str) -> list[Scheme]:
    """Schemes the text names; every scheme when it only says 'post office' or 'small savings'."""
    low = " " + " ".join(text.lower().replace("-", " ").split()) + " "
    hits = [s for s in SCHEMES.values() if any(f" {a} " in low for a in s.aliases)]
    if not hits and any(w in low for w in FAMILY_WORDS):
        hits = list(SCHEMES.values())
    return hits


def analyse_scheme(key: str, amount: float, tax_pct: float = 30.0) -> dict:
    s = SCHEMES[key]
    if amount < s.min_amount:
        raise ValueError(f"The smallest amount for {s.name} is ₹{s.min_amount:,.0f}.")
    if s.max_amount and amount > s.max_amount:
        raise ValueError(f"{s.name} takes at most ₹{s.max_amount:,.0f}" + (" a year." if s.how == "yearly" else "."))
    r = s.rate / 100
    periodic = None
    if s.how == "payout":
        invested, periodic = amount, amount * r / s.per_year
        maturity = amount
        interest = periodic * s.per_year * s.years
    elif s.how == "cumulative":
        invested = amount
        maturity = amount * (1 + r / s.per_year) ** (s.per_year * s.years)
        interest = maturity - amount
    elif s.how == "doubling":
        invested, maturity = amount, 2 * amount
        interest = amount
    elif s.how == "yearly":                               # paid at the start of each year, compounding once a year until maturity
        invested = amount * s.pay_years
        maturity = sum(amount * (1 + r) ** (s.years - k) for k in range(s.pay_years))
        interest = maturity - invested
    else:                                                 # monthly RD: each instalment compounds quarterly for the months it stays in
        months = int(s.years * 12)
        invested = amount * months
        maturity = sum(amount * (1 + r / 4) ** ((months - k) / 3) for k in range(months))
        interest = maturity - invested
    tax = 0.0 if s.tax_free else interest * tax_pct / 100
    every = {12: "month", 4: "3 months", 2: "6 months", 1: "year"}.get(s.per_year, "period")
    facts = [f"Rate {s.rate}% a year, fixed for the whole term when you open it, set by the government for {RATES_AS_OF}." if s.how not in ("yearly", "monthly") or key == "rd"
             else f"Rate {s.rate}% a year for {RATES_AS_OF}; it can change every quarter for money already in the account.",
             "Backed by the Government of India: the safest place for money in India." , s.who,
             "Interest is free of income tax." if s.tax_free else f"Interest is taxed at your income-tax slab ({tax_pct:g}% used here).",
             "Counts for the Section 80C deduction (old tax regime only)." if s.sec80c else "Does not count for Section 80C."]
    if s.note:
        facts.append(s.note)
    out = {"scheme": s, "slab": tax_pct, "amount": amount, "invested": invested, "maturity": maturity, "interest": interest, "tax": tax,
           "after_tax_interest": interest - tax, "periodic": periodic, "every": every, "facts": facts}
    out["notes"] = [f"{s.name}: {'₹%s %s' % (f'{amount:,.0f}', {'yearly': 'a year', 'monthly': 'a month'}.get(s.how, 'deposited once'))} for {s.years:g} years at {s.rate}%.",
                    f"Total put in ₹{invested:,.0f}; interest ₹{interest:,.0f}; tax on it ₹{tax:,.0f}; money back at the end ₹{maturity:,.0f}."]
    if periodic:
        out["notes"].append(f"Pays ₹{periodic:,.0f} every {every}, before tax.")
    out["notes"] += facts
    return out


# ====================================================================================================
# bond_terms
# A listed bond's own terms (coupon, yield, rating, payout frequency, maturity, minimum lot), read from its public page on
# thefixedincome.com (an NSE/BSE-registered bond platform whose robots.txt allows /search and /bonds/).
#
# find(issuer) -> [{isin, name, url, coupon, ytm, rating, agency, freq, maturity, years, face, price}], used to fill the bond form.
# The price is worked out from the quoted yield and includes interest built up since the last payout, so it is close to what you pay at checkout.
# ====================================================================================================

SITE = "https://www.thefixedincome.com"
FREQ = {"monthly": 12, "quarterly": 4, "half yearly": 2, "half-yearly": 2, "semi annually": 2, "semi-annually": 2, "annually": 1, "yearly": 1, "annual": 1}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers=news.UA)
    with urllib.request.urlopen(req, timeout=12, context=config.SSL_CONTEXT) as r:
        return r.read().decode("utf-8", "ignore")


def _flat(page: str) -> str:
    page = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " | ", page))
    return re.sub(r"(\s*\|\s*)+", " | ", text)




def parse_bond_page(page: str, url: str = "", today: date | None = None) -> dict | None:
    t = _flat(page)
    head = re.search(r"\| ([^|]{2,80}?) \| (INE[0-9A-Z]{9}) \| YTM \| ([\d.]+)%", t)
    coupon = re.search(r"Coupon \|? ?([\d.]+)%", t)
    if not head or not coupon:
        return None
    rating = re.search(r"Bond Rating \| ([A-D][A-Z]*[+-]?|SOV) \(([^)]+)\)", t)
    freq = re.search(r"Interest to be paid \| ([A-Za-z -]+?) \|", t)
    mat = re.search(r"Maturity \| ([A-Z][a-z]{2})[a-z]* (\d{4})", t)
    left = re.search(r"(\d+)y (\d+)m (\d+)d left", t)
    lot = re.search(r"Min\. ₹([\d,]+)", t)
    if left:
        years = int(left.group(1)) + int(left.group(2)) / 12 + int(left.group(3)) / 365
    elif mat:
        today = today or date.today()
        years = (date(int(mat.group(2)), MONTHS.index(mat.group(1).lower()) + 1, 15) - today).days / 365.25
    else:
        return None
    out = {"isin": head.group(2), "name": head.group(1).strip().title(), "url": url, "ytm": float(head.group(3)), "coupon": float(coupon.group(1)),
           "rating": rating.group(1) if rating else "", "agency": rating.group(2) if rating else "",
           "freq": FREQ.get(freq.group(1).strip().lower(), 1) if freq else 1, "freq_text": freq.group(1).strip() if freq else "",
           "maturity": f"{mat.group(1)} {mat.group(2)}" if mat else "", "years": round(max(years, 0.1), 2),
           "face": float(lot.group(1).replace(",", "")) if lot else 1000.0}
    b = Bond("corporate", out["face"], out["coupon"], out["face"], out["years"], out["freq"])
    out["price"] = round(price_at_yield(b, out["ytm"] / 100), 2)
    return out


def find_bond_terms(issuer: str, get=None, limit: int = 5) -> list[dict]:
    get = get or _get
    page = get(f"{SITE}/search?q={urllib.parse.quote(issuer)}")
    links = list(dict.fromkeys(re.findall(r"/bonds/[A-Z0-9]+/INE[0-9A-Z]{9}/[a-z0-9-]+", page)))[:limit]
    with ThreadPoolExecutor(max_workers=max(1, len(links))) as pool:
        rows = list(pool.map(lambda h: parse_bond_page(get(SITE + h), SITE + h), links))
    return [r for r in rows if r]


def best_bond(terms: list[dict], typed: str) -> int:
    """Index of the bond whose maturity or coupon matches what was typed ('May 28', '2028', '10.3%'), else 0."""
    i = bond_match(terms, typed)
    return 0 if i is None else i


def typed_terms(typed: str) -> bool:
    """Did the person type a maturity or a coupon ('dec 27', '2028', '10.3%') that the found bonds should match?"""
    low = typed.lower()
    return bool(re.search(r"\b(20\d\d|'?\d\d)\b|\d%", low) and (re.search(r"20\d\d|\d%", low) or any(m in low.split() for m in MONTHS)))


def bond_match(terms: list[dict], typed: str) -> int | None:
    """Index of the bond matching the typed maturity or coupon, None when none does."""
    low = typed.lower()
    for i, t in enumerate(terms):
        mon, yr = (t["maturity"].lower().split() + ["", ""])[:2]
        if yr and (yr in low or f"'{yr[2:]}" in low or f" {yr[2:]}" in low) and (not mon or mon in low or not any(m in low for m in MONTHS)):
            return i
        if f"{t['coupon']:g}%" in low:
            return i
    return None


# ====================================================================================================
# government yield and bond terms
# benchmark : the Government of India 10-year bond yield (CNBC's quote feed, then Trading Economics, then worldgovernmentbonds.com:
#             the first one that answers wins)
# terms     : a bond's own terms (coupon, yield, rating, maturity) from a bond platform's public page and NSE's list of bonds traded
#             today. Both are used by bond_research.py, which also reads the bond's documents online.
# ====================================================================================================

log = logging.getLogger(__name__)

BENCH_URLS = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=IN10Y&requestMethod=itv&noform=1&partnerId=2&fund=1&output=json",
              "https://tradingeconomics.com/india/government-bond-yield",
              "https://www.worldgovernmentbonds.com/country/india/")
MONTHS_bond_lookup = "january february march april may june july august september october november december".split()
BENCH_MAX_AGE_S = 6 * 3600
BENCH_FAIL_WAIT_S = 600                     # after a failed read, do not make the next lookup wait on the same slow page
BENCH_TIMEOUT_S = 8
_bench_cache: dict = {}

NOISE = {"bond", "bonds", "ncd", "ncds", "debenture", "debentures", "secured", "unsecured", "non", "convertible", "series", "tranche", "issue",
         "public", "of", "the", "ltd", "limited", "pvt", "private", "co", "sgb",
         "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", *MONTHS_bond_lookup, "gsec", "sdl", "tax", "free", "government", "security", "securities", "g", "sec"}
KIND_WORDS = (("sgb", ("sgb", "sovereign gold")), ("gsec", ("gsec", "g-sec", "g sec", "government security", "government securities")),
              ("sdl", ("sdl", "state development", "state government loan")), ("taxfree", ("tax free", "tax-free")))


def parse_text(query: str) -> tuple[str, str]:
    """'Jio Credit 8.5% NCD 2030' -> ('Jio Credit', 'corporate'): the borrower's name with bond words, rates and years removed, and a guess at the type."""
    low = query.lower()
    kind = next((k for k, words in KIND_WORDS if any(w in low for w in words)), "corporate")
    words = [w.rstrip(".") for w in re.findall(r"[A-Za-z&][A-Za-z&.\-]*|\d[\d.,]*%?", query) if not re.fullmatch(r"\d[\d.,]*%?", w) and w.lower().strip(".-") not in NOISE]
    return " ".join(words), kind


def _quick_get(url: str) -> bytes:
    """One short attempt: the benchmark is a nice extra and must never hold up the rest of the lookup."""
    req = urllib.request.Request(url, headers=news.UA)
    with urllib.request.urlopen(req, timeout=BENCH_TIMEOUT_S, context=config.SSL_CONTEXT) as r:
        return r.read()


def _parse_yield(text: str) -> tuple[float, str] | None:
    """(yield as a fraction, as-of date) from any of the three pages, or None."""
    m = re.search(r'"symbol":"IN10Y".*?"last":"([\d.]+)%".*?"last_time":"(\d{4}-\d{2}-\d{2})', text)                          # CNBC
    if m:
        value, when = float(m.group(1)), m.group(2)
    else:
        m = re.search(r"India 10Y Bond Yield\s+\w+\s+(?:to|at)\s+([\d.]+)\s*%", text)                                     # the other two
        if not m:
            return None
        value = float(m.group(1))
        iso = re.findall(r"\d{4}-\d{2}-\d{2}/(\d{4}-\d{2}-\d{2})", text)
        said = re.search(r"\bon (" + "|".join(MONTHS_bond_lookup) + r") (\d{1,2}), (\d{4})", text, re.I)
        when = iso[-1] if iso else (f"{said.group(3)}-{MONTHS_bond_lookup.index(said.group(1).lower()) + 1:02d}-{int(said.group(2)):02d}" if said else "")
    return (value / 100, when) if 0.01 <= value / 100 <= 0.20 else None


def gsec_yield(fetch=None) -> tuple[float, str] | None:
    """(yield as a fraction, as-of date) for the India 10-year G-Sec from the first source that answers, or None when none has it.
    A good read is cached for six hours; when every source fails, that is remembered for ten minutes (it then raises again)."""
    now = time.time()
    if not fetch and _bench_cache:
        age = now - _bench_cache["at"]
        if _bench_cache.get("error") and age < BENCH_FAIL_WAIT_S:
            raise RuntimeError(_bench_cache["error"])
        if not _bench_cache.get("error") and age < BENCH_MAX_AGE_S:
            return _bench_cache["value"]
    errors, value = [], None
    for url in BENCH_URLS:
        try:
            value = _parse_yield((fetch or _quick_get)(url).decode("utf-8", "ignore"))
        except Exception as exc:
            errors.append(f"{urllib.parse.urlparse(url).netloc}: {type(exc).__name__}")
            continue
        if value:
            break
    if not value and len(errors) == len(BENCH_URLS):
        if not fetch:
            _bench_cache.clear()
            _bench_cache.update(at=now, error="; ".join(errors))
        raise RuntimeError("; ".join(errors))
    if not fetch:
        _bench_cache.clear()
        _bench_cache.update(at=now, value=value)
    return value



NSE_BONDS_PATH = "/api/liveBonds-traded-on-cm?type=bonds"
NSE_SYMBOL = re.compile(r"^(\d{2,4})([A-Z]+?)(\d{2})[A-Z]?$")       # '1065NFL27': 10.65% coupon, issuer 'NFL', matures 2027
_nse_bonds: dict = {}


def nse_bond_rows(get=None) -> list[dict]:
    """Every bond traded on NSE's cash market today (coupon, maturity, last price, rating, ISIN), kept for 6 hours."""
    if get is None and _nse_bonds.get("t", 0) > time.time() - BENCH_MAX_AGE_S:
        return _nse_bonds["rows"]
    rows = __import__("json").loads((get or news._nse)(news.NSE + NSE_BONDS_PATH)).get("data", [])
    if get is None:
        _nse_bonds.update(t=time.time(), rows=rows)
    return rows


def _initials(issuer: str) -> set[str]:
    """'Navi Finserv' -> {'NFL', 'NF'}: the short names NSE bond symbols use for a borrower."""
    first = "".join(w[0] for w in issuer.upper().split() if w[:1].isalpha())
    return {first + "L", first} if len(first) >= 2 else set()


def nse_bond_terms(issuer: str, isin_prefixes: set[str] = frozenset(), get=None, today: date | None = None) -> list[dict]:
    """The borrower's bonds trading on NSE. Matched by ISIN issuer code when another source gave one (exact), else by the symbol's
    short name (the same short name can belong to another borrower, so those are marked 'check the ISIN')."""
    today, out = today or date.today(), []
    for r in nse_bond_rows(get):
        m, isin = NSE_SYMBOL.match(str(r.get("symbol", ""))), str(r.get("isin") or "")
        by_isin = bool(isin_prefixes) and isin[:7] in isin_prefixes
        if not m or not (by_isin or (not isin_prefixes and m.group(2) in _initials(issuer))):
            continue
        try:
            mat = datetime.strptime(r["maturity_date"], "%d-%b-%Y").date()
            coupon, face = float(r["coupr"]), float(r["face_value"])
        except (KeyError, TypeError, ValueError):
            continue
        years = (mat - today).days / 365.25
        if years <= 0:
            continue
        price = next((float(str(v).replace(",", "")) for v in (r.get("ltP"), r.get("close")) if v not in (None, "", "-", "0")), None)
        no_trade, price = price is None, price or face
        b = Bond("corporate", face, coupon, price, round(years, 2), 12)
        y = ytm(b)
        odd = y is None or abs(y * 100 - coupon) > 5                    # a cumulative series (interest paid at the end) or a thin trade
        rating = str(r.get("credit_rating") or "").split("/")[0].strip()
        out.append({"isin": isin, "name": f"{issuer.title()} {coupon:g}% {mat:%b %Y} (NSE {r['symbol']}, series {r.get('series', '')})",
                    "url": "https://www.nseindia.com/market-data/bonds-traded-in-capital-market", "ytm": coupon if odd else round(y * 100, 2),
                    "coupon": coupon, "rating": rating, "agency": "", "freq": 12, "freq_text": "not shown by NSE: check it (set to monthly)",
                    "maturity": f"{mat:%b %Y}", "years": round(years, 2), "face": face, "price": round(price, 2), "source": "NSE",
                    "check": "; ".join(x for x in ("" if by_isin else "matched by the NSE short name only: check the ISIN is your borrower's",
                                                       f"the last price's yield looks wrong (perhaps interest is paid at the end): the coupon is used, check the price" if odd else "",
                                                       "no trade today: the price is set to face value, check your broker app" if no_trade else "") if x)})
    return out


def all_bond_terms(issuer: str, get=None, nse_get=None) -> list[dict]:
    """Bond terms from the bond platform and from NSE together; NSE rows are tied to the borrower by the platform's ISIN codes when it found any."""
    site = []
    try:
        site = find_bond_terms(issuer, get=get)
    except Exception as exc:
        log.info("bond platform lookup failed: %s", exc)
    try:
        nse = nse_bond_terms(issuer, {t["isin"][:7] for t in site if t.get("isin")}, get=nse_get)
    except Exception as exc:
        log.info("NSE bond lookup failed: %s", exc)
        nse = []
    seen = {t["isin"] for t in site}
    return site + [t for t in nse if t["isin"] not in seen]
