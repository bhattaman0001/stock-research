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
RATINGS = ["Not sure", "Sovereign (government)", "AAA", "AA+", "AA", "AA-", "A+", "A", "BBB or below"]
_SAFE = {"Sovereign (government)", "AAA"}
_RISKY = {"A", "BBB or below"}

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


def validate(b: Bond) -> None:
    if b.face <= 0 or b.price <= 0:
        raise ValueError("Printed value and price must be above zero.")
    if b.years <= 0:
        raise ValueError("Years to maturity must be above zero.")
    if not 0 <= b.coupon_pct <= 40:
        raise ValueError("Interest rate (coupon) should be between 0% and 40%.")
    if b.freq not in (1, 2, 4, 12):
        raise ValueError("Payments per year must be 1, 2, 4 or 12.")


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


def modified_duration(b: Bond, y: float) -> float:
    """Approximate % price change per 1 point of yield, found by nudging the yield (robust for part periods)."""
    h = 0.0001
    p_up, p_dn = price_at_yield(b, y + h), price_at_yield(b, y - h)
    return (p_dn - p_up) / (2 * h * price_at_yield(b, y))


def analyse_bond(b: Bond, ctx: dict | None = None) -> dict:
    """Numbers, plus the two sets of questions. `ctx` is what bond_lookup found online (may be None or partly empty):
    {'benchmark': (yield, as_of) | None, 'issuer': card | None, 'issuer_name': str, 'news': [...]}."""
    validate(b)
    ctx = ctx or {}
    out: dict = {"bond": b, "type_name": BOND_TYPES[b.kind], "ctx": ctx}
    out["current_yield"] = b.face * b.coupon_pct / 100 / b.price
    out.update(ytm=None, duration=None, down_1pt=None, up_1pt=None, after_tax=None, spread=None)
    if b.kind != "sgb":                              # an SGB is repaid at the gold price, not the face value, so a yield would mislead
        y = ytm(b)
        out["ytm"] = y
        if y is not None:
            p0 = price_at_yield(b, y)
            out["duration"] = modified_duration(b, y)
            out["down_1pt"] = price_at_yield(b, y + 0.01) / p0 - 1       # market yield +1 point: price falls
            out["up_1pt"] = price_at_yield(b, y - 0.01) / p0 - 1
            out["after_tax"] = y * (1 - (0.0 if b.kind == "taxfree" else b.tax_pct / 100))
            out["spread"] = y - b.fd_pct / 100
    out["buy"], out["sell"] = _buy_view(b, out), _sell_view(b, out)
    out["hold"] = _holding(b, out)
    return out


def _q(question: str, light: str, answer: str, help_: str = "", strength: int = 1) -> dict:
    """light: 'pro' supports the action of that path, 'con' argues against it, 'neutral' is information only.
    strength: 2 when the facts are clearly one-sided (shaded darker on screen), 1 when they only lean."""
    return {"q": question, "light": light, "answer": answer, "help": help_, "strength": strength if light != "neutral" else 0}


def _money(v: float) -> str:
    return f"₹{v:,.2f}"


def _after_tax_gap(b: Bond, o: dict) -> float | None:
    """Bond yield minus what a bank FD would leave you, both after your income tax (tax-free bonds pay none)."""
    if o.get("after_tax") is None:
        return None
    return o["after_tax"] - b.fd_pct / 100 * (1 - b.tax_pct / 100)


def _issuer_line(ctx: dict) -> tuple[str, str] | None:
    """(light, answer) describing the company behind the bond from its stock-pipeline card, or None if it could not be matched."""
    card = ctx.get("issuer")
    if not card or card["quality"].get("score") is None:
        return None
    from stock_research import assistant
    score, flags = card["quality"]["score"], card["flags"]
    word = "strong" if score >= 65 else "okay" if score >= 45 else "weak"
    light = "pro" if score >= 65 and not flags else "con" if score < 45 or len(flags) >= 2 else "neutral"
    ans = (f"We matched the borrower to {card['name']}, a listed company. Its health score is {score:.0f} out of 100, which is {word}."
           + (" Things to check: " + " ".join(assistant.flag(f) for f in flags) if flags else "")
           + " Check that this is really the company behind your bond.")
    return light, ans


def _buy_view(b: Bond, o: dict) -> list[dict]:
    """What someone thinking of BUYING asks: is the borrower safe, does it beat a bank FD and the government, is the price fair,
    how long is my money tied up."""
    out: list[dict] = []
    ctx = o["ctx"]
    if b.kind in ("gsec", "sdl", "sgb") or b.rating == "Sovereign (government)":
        out.append(_q("How safe is the borrower?", "pro", "It is a government borrowing. Government bonds are very unlikely to miss a payment." +
                      (" A state government can be a little riskier than the central one." if b.kind == "sdl" else ""), BOND_HELP["rating"], 2 if b.kind != "sdl" else 1))
    elif b.rating in _SAFE:
        out.append(_q("How safe is the borrower?", "pro", "It has the top credit rating (AAA), so missed payments are rare.", BOND_HELP["rating"]))
    elif b.rating in _RISKY:
        out.append(_q("How safe is the borrower?", "con", f"Its rating is '{b.rating}'. The chance of a late or missed payment is higher than for top-rated borrowers.", BOND_HELP["rating"],
                      2 if b.rating == "BBB or below" else 1))
    elif b.rating == "Not sure":
        out.append(_q("How safe is the borrower?", "neutral", "You did not give a credit rating. Look it up (the rating agencies are CRISIL, ICRA, CARE and India Ratings): "
                      "it is the single most useful fact about a company bond.", BOND_HELP["rating"]))
    else:
        out.append(_q("How safe is the borrower?", "neutral", f"Its rating is {b.rating}: fairly safe, but not as safe as a government.", BOND_HELP["rating"]))
    if (line := _issuer_line(ctx)) and b.kind == "corporate":
        out.append(_q("How strong is the company behind it?", line[0], line[1], BOND_HELP["issuer"]))
    y, gap = o.get("ytm"), _after_tax_gap(b, o)
    bench = ctx.get("benchmark")
    if y is not None and bench and b.kind == "corporate":
        prem = y - bench[0]
        out.append(_q("Does it pay more than the government?", "con" if prem < 0.0025 else "pro" if prem >= 0.01 and b.rating not in _RISKY else "neutral",
                      f"The government's 10-year bond pays about {bench[0]:.2%}. This bond would pay about {y:.2%}, which is {abs(prem) * 100:.2f} points {'more' if prem >= 0 else 'less'}. "
                      + ("A company is riskier than the government, so it should pay clearly more: here it pays almost nothing extra for that risk." if prem < 0.0025 else
                         "That extra is what you are paid for taking the company's risk instead of the government's." if prem >= 0.0025 else ""), BOND_HELP["gsec"]))
    if b.kind == "sgb":
        out.append(_q("Does it pay more than a bank FD?", "neutral", f"It pays {b.coupon_pct:g}% a year in interest, and at the end you get the gold price of that day. "
                      "So the total depends on what gold does: it can beat an FD or fall short.", BOND_HELP["coupon"]))
    elif y is not None and gap is not None:
        fd_after = b.fd_pct / 100 * (1 - b.tax_pct / 100)
        out.append(_q("Does it pay more than a bank FD?", "pro" if gap > 0.01 else "con" if gap < -0.005 else "neutral",
                      f"Held to the end it earns about {y:.2%} a year. After tax you would keep about {o['after_tax']:.2%}; a {b.fd_pct:g}% bank FD would leave you about {fd_after:.2%}."
                      + (" Paying more than an FD usually pays for extra risk, so ask what the risk is." if gap > 0.01 and b.rating in _RISKY else ""), BOND_HELP["ytm"]))
    gap_p = (b.price - b.face) / b.face
    out.append(_q("Is the price fair?", "pro" if gap_p < -0.02 else "con" if gap_p > 0.02 else "neutral",
                  f"You would pay {_money(b.price)} for something repaid at {_money(b.face)}: " +
                  (f"{abs(gap_p):.1%} less, so part of your return is the gain when it is repaid." if gap_p < -0.02 else
                   f"{gap_p:.1%} more, so you lose that extra when it is repaid." if gap_p > 0.02 else "about the same, so there is little to gain or lose from the price."), BOND_HELP["price_gap"]))
    out.append(_q("How long is your money tied up?", "con" if b.years > 10 else "pro" if b.years <= 3 else "neutral",
                  f"{b.years:g} years until it is repaid. You can sell sooner on the exchange, but the price that day can be higher or lower.", BOND_HELP["years"]))
    return out


def _sell_view(b: Bond, o: dict) -> list[dict]:
    """What someone thinking of SELLING asks: what if rates change, what would I get today, is the borrower getting weaker or in the news,
    what would I give up, is something better, what does selling cost."""
    out: list[dict] = []
    ctx = o["ctx"]
    dur = o.get("duration")
    if b.kind == "sgb":
        out.append(_q("What moves its price?", "neutral", "Mostly the gold price, and how many buyers there are on the exchange (SGBs are thinly traded, so the price can be below gold's value).", BOND_HELP["years"]))
    elif dur is not None:
        out.append(_q("What happens to the price if interest rates change?", "pro" if dur >= 6 else "con" if dur <= 3 else "neutral",
                      f"If market interest rates rise by 1 point, the price would fall about {abs(o['down_1pt']):.1%}. If they fall by 1 point, it would rise about {o['up_1pt']:.1%}. "
                      + ("That is a big swing for a bond." if dur >= 6 else "That is a small swing for a bond." if dur <= 3 else ""), BOND_HELP["shock"]))
    gap_p = (b.price - b.face) / b.face
    out.append(_q("What would you get if you sold early?", "pro" if gap_p > 0.02 else "con" if gap_p < -0.02 else "neutral",
                  f"The market price is {_money(b.price)} for each {_money(b.face)} of printed value. Held to the end you get the printed value back (if the borrower pays); "
                  "selling earlier gets whatever the price is that day." + (" The price is above the printed value now, and that extra fades by the end." if gap_p > 0.02 else
                                                                            " The price is below the printed value now, which holding to the end would recover." if gap_p < -0.02 else ""), BOND_HELP["price_gap"]))
    card = ctx.get("issuer")
    if card and b.kind == "corporate":
        trend = card["snap"].get("trend")
        weak = bool(card["flags"]) or (card["quality"].get("score") or 100) < 45
        out.append(_q("Is the company behind it getting weaker?", "pro" if weak or trend == "downtrend" else "neutral",
                      f"For {card['name']}: " + ("its share price has been sliding; " if trend == "downtrend" else "") +
                      ("the health check raised warnings. " if card["flags"] else "") +
                      ("Nothing alarming showed up in its share price or health check." if not weak and trend != "downtrend" else ""), BOND_HELP["issuer"]))
    rating_news = [n for n in ctx.get("news", []) if n.get("rating")]
    if "news" in ctx:
        shown = (rating_news or ctx["news"])[:3]
        bad = any(n["tone"] == "negative" for n in shown)
        out.append(_q("Is there news about its rating or borrowing?", "pro" if bad else "neutral",
                      ("Recent headlines: " + " · ".join(n["title"] for n in shown)) if shown else "No recent headlines about this borrower's bonds were found.",
                      "Headlines from Google News. Rating changes (upgrade or downgrade) and delayed payments matter most."))
    left = b.face * b.coupon_pct / 100 * b.years
    out.append(_q("What would you give up by selling?", "con" if left > 0 else "neutral",
                  f"About {_money(left)} of interest still to come for each {_money(b.face)} of printed value over the {b.years:g} years left" + (", tax-free" if b.kind == "taxfree" else "") + ", plus the repayment at the end."))
    gap = _after_tax_gap(b, o)
    if gap is not None:
        out.append(_q("Is there something better to move to?", "pro" if gap < -0.005 else "con" if gap > 0.01 else "neutral",
                      f"After tax this bond leaves you about {o['after_tax']:.2%} a year, against about {b.fd_pct / 100 * (1 - b.tax_pct / 100):.2%} from a {b.fd_pct:g}% bank FD.", BOND_HELP["spread"]))
    out.append(_q("What does selling cost?", "neutral",
                  ("Held for the full 8 years, the gold gain is tax-free; selling early on the exchange is taxed. " if b.kind == "sgb" else
                   "Interest you earn is taxed at your slab" + (" (not for tax-free bonds)" if b.kind == "taxfree" else "") + ". ") +
                  "Selling on the exchange also has brokerage and small charges, and a gain over what you paid is taxed. Check the current rates."))
    return out


def _holding(b: Bond, o: dict) -> dict:
    """The holding period the bond's own structure points to. Holding to maturity removes price risk; selling early reintroduces it."""
    dur = o.get("duration")
    if b.kind == "sgb":
        return {"range": "5 to 8 years", "why": "SGBs run 8 years. Early exit is allowed after year 5 (on interest dates), and the gold gain is tax-free only if held the full 8 years."}
    if dur is None:
        return {"range": f"about {b.years:g} years (to maturity)", "why": "A bond's return is only certain if held to the end."}
    if b.years <= 1:
        return {"range": f"until it is repaid ({b.years:g} years)", "why": "Short enough that holding to the end avoids price swings."}
    return {"range": f"about {max(round(dur), 1)} to {b.years:g} years",
            "why": f"Holding to the end ({b.years:g} years) gives the return shown. Selling earlier is possible, but the price that day can be higher or lower. "
                   f"Holding for about the bond's duration ({dur:.0f} years) roughly cancels out the effect of rate changes on your return."}


def bond_notes(o: dict) -> list[str]:
    """The analysis as fact lines for the model."""
    b: Bond = o["bond"]
    pct = lambda v: "not worked out" if v is None else f"{v:.2%}"
    out = [f"Bond terms: printed value {_money(b.face)}, price {_money(b.price)}, {b.coupon_pct:g}% yearly interest paid {b.freq} times a year, "
           f"{b.years:g} years left, credit rating {b.rating}, your tax slab {b.tax_pct:g}%, bank FD rate {b.fd_pct:g}%.",
           f"Yearly return if held to the end (yield to maturity): {pct(o['ytm'])}. Interest as % of price: {pct(o['current_yield'])}. "
           f"Yearly return after tax: {pct(o['after_tax'])}.",
           "Price sensitivity to interest rates (duration): " + ("not worked out" if o["duration"] is None else f"{o['duration']:.1f} years") + "."]
    if o["spread"] is not None:
        out.append(f"Compared with the bank FD: {o['spread'] * 100:+.2f} points a year.")
    out += [f"Buying, question '{q['q']}': {q['answer']}" for q in o["buy"]] + [f"Selling, question '{q['q']}': {q['answer']}" for q in o["sell"]]
    out.append(f"Holding period from the bond's terms: {o['hold']['range']}. {o['hold']['why']}")
    return out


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


def analyse_deposit(d: Deposit) -> dict:
    if d.amount <= 0 or d.years <= 0:
        raise ValueError("Amount and years must be above zero.")
    maturity = d.amount * (1 + d.rate_pct / 100 / d.per_year) ** (d.per_year * d.years)
    interest = maturity - d.amount
    after_tax = d.amount + interest * (1 - d.tax_pct / 100)       # FD interest is taxed at your slab every year; this simplifies to tax on the total
    yearly_after_tax = (after_tax / d.amount) ** (1 / d.years) - 1
    real = (1 + yearly_after_tax) / (1 + d.inflation_pct / 100) - 1
    return {"deposit": d, "maturity": maturity, "interest": interest, "after_tax": after_tax, "effective": (maturity / d.amount) ** (1 / d.years) - 1,
            "yearly_after_tax": yearly_after_tax, "real": real,
            "notes": [f"Fixed deposit of ₹{d.amount:,.0f} at {d.rate_pct}% for {d.years:g} years: ₹{maturity:,.0f} at maturity, ₹{after_tax:,.0f} after {d.tax_pct:g}% tax.",
                      f"After tax it grows {yearly_after_tax:.2%} a year; after {d.inflation_pct:g}% inflation that is {real:+.2%} a year in buying power.",
                      "Bank deposits are insured by DICGC up to ₹5 lakh per person per bank."]}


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
]}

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


def rating_choice(rating: str) -> str:
    """The agency's grade ('A+', 'AA-', 'BBB+') mapped onto the form's list."""
    r = rating.upper().strip()
    if r in RATINGS:
        return r
    if r.startswith("BB") or r[:1] in "CD":
        return "BBB or below"
    return {"A-": "A", "SOV": "Sovereign (government)"}.get(r, "Not sure")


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
# bond_lookup
# What can be fetched about a bond from the internet, in parallel:
#
# benchmark : the Government of India 10-year bond yield (CNBC's quote feed, then Trading Economics, then worldgovernmentbonds.com:
#             the first one that answers wins)
# candidates: the listed company that could be behind the bond, found through the same Yahoo search as the Company page
# news      : Google News headlines about the borrower's bonds, ratings and borrowing
#
# terms     : the bond's own terms (coupon, yield, rating, payouts, maturity) from its public page on a bond platform (bond_terms.py),
#             used to fill the form. Not every bond is on it; then the person types the terms from the offer document or broker app.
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
RATING_WORDS = re.compile(r"crisil|icra|care ratings|care edge|india ratings|acuite|brickwork|rating|downgrad|upgrad|default|delay", re.I)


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


def bond_news(issuer: str, items_fn=None, limit: int = 6) -> list[dict]:
    q = urllib.parse.quote(f'"{issuer}" (NCD OR bond OR debenture OR rating) when:180d')
    items = (items_fn or news._items)(f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en")
    seen, out = set(), []
    for it in items:
        title = it["title"].rsplit(" - ", 1)[0]
        if title.lower() in seen:
            continue
        seen.add(title.lower())
        out.append({"title": title, "source": it["source"], "published": it["published"], "url": it["url"],
                    "tone": news.baseline_sentiment(title), "rating": bool(RATING_WORDS.search(title))})
    out.sort(key=lambda n: not n["rating"])                               # rating-related first; the sort is stable, so Google's recency order is kept
    return out[:limit]


def lookup(query: str, progress=None, *, search_fn=None, fetch=None, items_fn=None, exists=None, terms_get=None) -> dict:
    """Run the three online lookups at the same time. `progress(step)` is called from the calling thread as each finishes."""
    issuer, kind = parse_text(query)
    company_bond = kind in ("corporate", "taxfree")           # a G-Sec, SDL or SGB has no company behind it to look up
    if company_bond and not issuer:
        raise ValueError("Type the borrower's name, for example 'Jio Credit' or 'Muthoot Finance NCD'.")
    tasks = {"government bond yield": lambda: gsec_yield(fetch)}
    if company_bond:
        tasks["listed company behind it"] = lambda: [c for c in market_data.search_listed(issuer, search_fn=search_fn, exists=exists) if c["kind"] in ("stock", "bank", "reit")][:5]
        tasks["bond and rating news"] = lambda: bond_news(issuer, items_fn)
        tasks["the bond's own terms"] = lambda: all_bond_terms(issuer, get=terms_get, nse_get=terms_get and (lambda u: "{\"data\": []}"))

    def run(label, fn):
        t0 = time.time()
        try:
            return {"step": label, "ok": True, "value": fn(), "seconds": round(time.time() - t0, 3)}
        except Exception as exc:
            return {"step": label, "ok": False, "value": None, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": round(time.time() - t0, 3)}

    steps = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for fut in as_completed([pool.submit(run, label, fn) for label, fn in tasks.items()]):
            r = fut.result()
            steps[r["step"]] = r
            if progress:
                progress(r)
    get = lambda label: (steps.get(label) or {}).get("value")
    return {"issuer": issuer, "kind_guess": kind, "benchmark": get("government bond yield"), "candidates": get("listed company behind it") or [],
            "news": get("bond and rating news"), "terms": get("the bond's own terms") or [], "steps": list(steps.values())}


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
