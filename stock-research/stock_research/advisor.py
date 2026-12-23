"""Advisor agents: compare several investments side by side, and plan where a sum could go. Python decides everything; the model only
writes it up (with the self-checking loop in the app).

  compare(names, amount, slab)  -> each name is found and analysed with the same tools as a single lookup (government scheme, mutual
                                   fund, bond, FD, listed share), then one side-by-side fact sheet is built: return before and after tax,
                                   risk, getting money out, lock-in, and each option's own facts.
  plan(profile)                 -> a rule-based split of the amount across government schemes, deposits and an equity index fund,
                                   chosen from the horizon, goal and risk level; every fixed part is worked out to the rupee. The rules
                                   are written below in plain sight; they are a starting point to discuss, not advice.

Parsing helpers read amounts ("5 lakh", "₹10,00,000", "50k", "1.5 cr"), years ("3 years", "18 months"), the tax slab, goal and risk.
"""
import re
from dataclasses import dataclass

from stock_research import assistant, config, fixed_income, products, research

GOALS = {"income": "regular income", "growth": "growth over the years", "safety": "keeping the money safe", "tax_saving": "saving tax"}
RISKS = {"low": "low", "medium": "medium", "high": "high"}
COMPARE_FORMAT = """ANSWER FORMAT (plain words, short sentences, Indian number style):
**Bottom line:** one or two sentences: which option keeps the most after tax and who each one suits; bold the key option.
**Key numbers:** one bullet per option: return before and after tax, risk, getting money out, with fact ids.
**Watch out:** 1 to 3 bullets: lock-ins, limits, assumed rates, risks, with fact ids.
**Not covered:** one line on what is missing (leave out if nothing)."""
COMPARE_REQUIRED = ["**Bottom line:**", "**Key numbers:**", "**Watch out:**"]
PLAN_FORMAT = """ANSWER FORMAT (plain words, short sentences, Indian number style):
**Bottom line:** one or two sentences: the sample split and why it fits this profile; bold the largest part.
**Key numbers:** one bullet per part (amount, what it pays or how it grows) and one for what the fixed parts come to after tax, with fact ids.
**Watch out:** 1 to 3 bullets: limits, lock-ins, tax, the equity part having no fixed result, the rules being a starting point.
**Not covered:** one line on what is missing (leave out if nothing)."""
PLAN_REQUIRED = ["**Bottom line:**", "**Key numbers:**", "**Watch out:**"]


# ---------------------------------------------------------------- reading what was typed

def parse_amount(text: str) -> float | None:
    low = text.lower().replace(",", "")
    for m in re.finditer(r"(?:₹|rs\.?\s*|inr\s*)?(\d+(?:\.\d+)?)\s*(crores?|cr\b|lakhs?|lacs?|lac\b|l\b|k\b|thousand)?", low):
        num, unit = float(m.group(1)), (m.group(2) or "")
        mult = 1e7 if unit.startswith("cr") else 1e5 if unit.startswith(("lakh", "lac", "l")) else 1e3 if unit in ("k", "thousand") else 1
        value = num * mult
        nearby = low[m.end():m.end() + 8]
        if unit or "₹" in low[max(0, m.start() - 1):m.start() + 1] or "rs" in low[max(0, m.start() - 3):m.start()] or value >= 1000:
            if not re.match(r"\s*(years?|yrs?|months?|%|percent)", nearby):
                return value
    return None


def parse_years(text: str) -> float | None:
    low = text.lower()
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(years?|yrs?|y)\b(?!\s*old)", low):          # "65 years old" is an age, not a horizon
        return float(m.group(1))
    if m := re.search(r"(\d+)\s*months?", low):
        return int(m.group(1)) / 12
    return None


def parse_slab(text: str) -> float | None:
    m = re.search(r"(\d{1,2})\s*%\s*(tax|slab|bracket)", text.lower())
    return float(m.group(1)) if m else None


def parse_goal(text: str) -> str | None:
    low = text.lower()
    for goal, words in (("income", ("income", "monthly", "pension", "retire")), ("tax_saving", ("tax sav", "80c", "save tax")),
                        ("safety", ("safe", "emergency", "no risk", "secure")), ("growth", ("grow", "wealth", "long term", "long-term", "child", "education"))):
        if any(w in low for w in words):
            return goal
    return None


def parse_risk(text: str) -> str | None:
    low = text.lower()
    if any(w in low for w in ("no risk", "low risk", "safe", "conservative", "retire")):
        return "low"
    if any(w in low for w in ("high risk", "aggressive")):
        return "high"
    if any(w in low for w in ("medium risk", "moderate", "balanced")):
        return "medium"
    return None


def split_names(text: str) -> list[str]:
    """'Compare MIS vs FD vs Navi Finserv NCD for 5 lakh' -> ['MIS', 'FD', 'Navi Finserv NCD']."""
    t = re.sub(r"\b(compare|comparison|between|which is better|what is better|better)\b", " ", text, flags=re.I)
    t = re.sub(r"\b(for|with|over|at)\b\s+(₹|rs\.?)?\s*[\d.,]+.*$", " ", t, flags=re.I)
    t = re.sub(r"[?]", " ", t)
    parts = re.split(r"\s+(?:vs\.?|versus|or|and)\s+|,", t, flags=re.I)
    parts = [re.sub(r"^(is|are|should i (choose|pick|take|go for)|which|what|do i|can i|choose|pick)\s+", "", p.strip(), flags=re.I) for p in parts]
    return [p.strip(" .:-") for p in parts if len(p.strip(" .:-")) >= 2][:4]


# ---------------------------------------------------------------- comparison agent

def _pct(v: float | None) -> str:
    return "no fixed return" if v is None else f"{v:.2%}"


def option_facts(name: str, amount: float, slab: float, find=None, analyse_listed=None) -> dict:
    """Find and analyse one option the same way a single lookup would, and summarise it for the side-by-side table."""
    found = (find or products.find)(name)
    typed = products.hint(name)[:1]                    # "FD", "NCD", "bond": the words say what it is; a fund that has "FD" in its name is not meant
    best = next((m for m in found["matches"] if m["category"] == "scheme"), None)
    if best is None and typed and typed[0] in ("fd", "bond"):
        best = next((m for m in found["matches"] if m["category"] == typed[0]), {"category": typed[0], "label": name, "detail": "", "payload": {"text": name}})
    if best is None:
        best = next((m for m in found["matches"] if m["category"] in ("listed", "fund")), None)
    if best is None:
        best = next((m for m in found["matches"] if m["category"] in ("bond", "fd")), found["matches"][0] if found["matches"] else None)
    cat = best["category"] if best else "other"
    tax = slab / 100 * (1 + assistant.TAX["cess"])
    row = {"name": name, "matched": best["label"] if best else name, "category": cat, "before_tax": None, "after_tax": None, "lines": []}
    if cat == "scheme":
        s = fixed_income.SCHEMES[best["payload"]["key"]]
        amt = min(amount, s.max_amount or amount) if s.how not in ("yearly", "monthly") else (min(150000.0, s.max_amount or 150000.0) if s.how == "yearly" else 10000.0)
        o = fixed_income.analyse_scheme(s.key, max(amt, s.min_amount), slab)
        row.update(kind="scheme", before_tax=s.rate / 100, after_tax=s.rate / 100 * (1 if s.tax_free else 1 - tax), lines=o["notes"])
    elif cat == "fund":
        f = products.analyse_fund(best["payload"]["code"])
        past = next((v for k, v in reversed(list(f["returns"].items())) if v is not None), None)
        kind = assistant.kind_of_fund(f["category"])
        row.update(kind=kind, before_tax=None, past=past, lines=f["notes"])
    elif cat == "listed":
        card = (analyse_listed or research.analyse_listed)(best["payload"]["symbol"], best["payload"]["name"], best["payload"]["kind"])
        row.update(kind=best["payload"]["kind"], lines=research.card_lines(card)[:12])
    elif cat == "bond":
        issuer = fixed_income.parse_text(name)[0]
        terms = fixed_income.find_bond_terms(issuer) if issuer else []
        if terms:
            t = terms[fixed_income.best_bond(terms, name)]
            b = fixed_income.Bond("corporate", t["face"], t["coupon"], t["price"], t["years"], t["freq"], fixed_income.rating_choice(t["rating"]), slab)
            o = fixed_income.analyse_bond(b)
            row.update(kind="bond", matched=f"{t['name']} {t['coupon']:g}% {t['maturity']}", before_tax=o["ytm"], after_tax=o["ytm"] * (1 - tax), lines=fixed_income.bond_notes(o))
        else:
            row.update(kind="bond", lines=[f"{name}: this bond's terms were not found online, so its return is not worked out here."])
    elif cat == "fd":
        r = parse_rate(name) or config.FD_RATE_ASSUMED
        d = fixed_income.analyse_deposit(fixed_income.Deposit(amount, r, 1, 4, slab))
        assumed = "" if parse_rate(name) else " (an assumed rate set in config.py, not looked up: check your bank's own rate)"
        row.update(kind="fd", before_tax=d["effective"], after_tax=d["effective"] * (1 - tax), lines=[f"Fixed deposit at {r:g}% a year{assumed}."] + d["notes"])
    else:
        row.update(kind="other", lines=[f"{name}: no price feed or calculator for this here; only the general facts about its type apply."])
    row["type_line"] = assistant.facts_for(row["kind"], amount, slab)[:1]
    return row


def parse_rate(text: str) -> float | None:
    m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%", text)
    return float(m.group(1)) if m else None


def compare(names: list[str], amount: float = 100000.0, slab: float = 30.0, find=None, analyse_listed=None) -> dict:
    """{'rows': [...], 'subject': fact-sheet subject}. A failing option is reported, the others still compare."""
    rows = []
    for n in names:
        try:
            rows.append(option_facts(n, amount, slab, find, analyse_listed))
        except Exception as exc:
            rows.append({"name": n, "matched": n, "category": "error", "kind": "other", "before_tax": None, "after_tax": None,
                         "lines": [f"{n}: could not be analysed ({type(exc).__name__})."], "type_line": []})
    lines = [f"Comparing {len(rows)} options for ₹{amount:,.0f} at a {slab:g}% tax slab plus 4% cess (worked out by Python; after-tax returns "
             "use the same tax for every option, so they compare fairly)."]
    for i, r in enumerate(rows, 1):
        risk = assistant.INVESTMENT_TYPES.get(assistant.KIND_ROW.get(r["kind"], r["kind"]), (None, "not known", None, "not known"))
        ret = (f"return {_pct(r['before_tax'])} a year before tax, {_pct(r['after_tax'])} after tax" if r["before_tax"] is not None
               else f"no fixed return; past yearly return {r['past']:.1%} (not a promise)" if r.get("past") is not None else "no fixed return")
        lines.append(f"Option {i}, {r['matched']}: {ret}; risk {risk[1]}; getting money out: {risk[3]}.")
    for i, r in enumerate(rows, 1):
        lines += [f"Option {i} ({r['matched']}): {line}" for line in (r["type_line"] + r["lines"])[:10]]
    subject = {"symbol": None, "name": " vs ".join(r["matched"] for r in rows), "sector": "Comparison", "kind": "compare", "amount": amount,
               "slab": slab, "notes": lines, "format": COMPARE_FORMAT, "required": COMPARE_REQUIRED}
    return {"rows": rows, "subject": subject}


# ---------------------------------------------------------------- planner agent

@dataclass
class Profile:
    amount: float
    years: float
    goal: str = "growth"          # income | growth | safety | tax_saving
    risk: str = "medium"          # low | medium | high
    slab: float = 30.0
    senior: bool = False          # 60 or older: SCSS is open to them


EQUITY_BY_RISK = {"low": 0.10, "medium": 0.40, "high": 0.70}


def equity_share(p: Profile) -> float:
    """The rules, in plain sight: no equity under 3 years; half the usual share for 3-5 years; income and safety goals cap it."""
    share = EQUITY_BY_RISK[p.risk]
    if p.years < 3:
        return 0.0
    if p.years < 5:
        share /= 2
    if p.goal in ("income", "safety"):
        share = min(share, 0.20 if p.goal == "income" else 0.10)
    return share


def _fixed_choices(p: Profile) -> list[str]:
    """Government options in the order they are filled, each up to its own limit; what is left goes to the last one."""
    if p.years < 1.5:
        return ["td1"]
    if p.goal == "income":
        return (["scss"] if p.senior else []) + ["mis", "td5" if p.years >= 5 else "td2"]
    if p.goal == "tax_saving":
        return ["ppf", "nsc", "td5"] if p.years >= 15 else ["nsc", "td5"]
    if p.years >= 15:
        return ["ppf", "nsc", "td5"]
    if p.years >= 5:
        return ["nsc", "td5"]
    return ["td3" if p.years >= 3 else "td2"]


def plan(p: Profile) -> dict:
    if p.amount <= 0 or p.years <= 0:
        raise ValueError("Give an amount and a number of years above zero.")
    eq = round(p.amount * equity_share(p), -3)
    left = p.amount - eq
    parts = []
    choices = _fixed_choices(p)
    for n, key in enumerate(choices):
        if left <= 0:
            break
        s = fixed_income.SCHEMES[key]
        cap = 150000.0 if s.how == "yearly" else (s.max_amount or left)
        put = left if n == len(choices) - 1 else min(left, cap)
        if s.how == "yearly":
            put = min(put, 150000.0)                 # PPF: one year's deposit now; the facts say it repeats yearly
        if put < s.min_amount:
            continue
        o = fixed_income.analyse_scheme(key, put, p.slab)
        parts.append({"part": s.name, "amount": put, "rate": s.rate, "after_tax_interest": o["after_tax_interest"], "at_end": o["maturity"],
                      "periodic": o["periodic"], "every": o["every"], "years": s.years, "lines": o["notes"][:4]})
        left -= put
    if left > 0 and parts:                            # whatever is left (a PPF year's cap) goes into the last fixed choice too
        key = choices[-1]
        o = fixed_income.analyse_scheme(key, left, p.slab)
        parts.append({"part": fixed_income.SCHEMES[key].name + " (the rest)", "amount": left, "rate": fixed_income.SCHEMES[key].rate,
                      "after_tax_interest": o["after_tax_interest"], "at_end": o["maturity"], "periodic": o["periodic"], "every": o["every"],
                      "years": fixed_income.SCHEMES[key].years, "lines": o["notes"][:2]})
    if eq > 0:
        parts.append({"part": "Equity index fund (Nifty 50), invested monthly over 6-12 months", "amount": eq, "rate": None, "after_tax_interest": None,
                      "at_end": None, "periodic": None, "every": None, "years": p.years,
                      "lines": assistant.facts_for("fund_equity", eq, p.slab)[:2]})
    lines = [f"Profile: ₹{p.amount:,.0f} for {p.years:g} years, goal {GOALS[p.goal]}, risk {RISKS[p.risk]}, tax slab {p.slab:g}%"
             + (", aged 60 or over" if p.senior else "") + ".",
             f"Rules used (Python, fixed, a starting point to discuss, not advice): equity share for {RISKS[p.risk]} risk is "
             f"{EQUITY_BY_RISK[p.risk]:.0%}; none under 3 years, half for 3-5 years, at most 20% for income and 10% for safety goals. "
             f"Here that gives {equity_share(p):.0%} in equity. Fixed parts go to government options in this order, each up to its limit: "
             + ", ".join(fixed_income.SCHEMES[k].name for k in choices) + "."]
    for i, part in enumerate(parts, 1):
        if part["rate"] is None:
            lines.append(f"Part {i}: ₹{part['amount']:,.0f} in {part['part']}: no fixed return; its value moves with the market.")
        else:
            pay = f", paying ₹{part['periodic']:,.0f} every {part['every']}" if part["periodic"] else ""
            lines.append(f"Part {i}: ₹{part['amount']:,.0f} in {part['part']} at {part['rate']}%{pay}; ₹{part['at_end']:,.0f} back after {part['years']:g} years; "
                         f"interest after tax ₹{part['after_tax_interest']:,.0f}.")
        lines += [f"Part {i} detail: {line}" for line in part["lines"]]
    fixed = [x for x in parts if x["rate"] is not None]
    if fixed:
        total = sum(x["amount"] for x in fixed)
        interest = sum(x["after_tax_interest"] for x in fixed)
        lines.append(f"Fixed parts together: ₹{total:,.0f} put in, ₹{interest:,.0f} of interest after tax over their terms.")
    subject = {"symbol": None, "name": f"Plan for ₹{p.amount:,.0f} over {p.years:g} years", "sector": "Plan", "kind": "plan", "amount": p.amount,
               "slab": p.slab, "notes": lines, "format": PLAN_FORMAT, "required": PLAN_REQUIRED}
    return {"parts": parts, "subject": subject, "equity_share": equity_share(p)}


def profile_from_text(text: str) -> dict:
    """What can be read from the message; the app asks for the rest in a small form."""
    low = text.lower()
    return {"amount": parse_amount(text), "years": parse_years(text), "goal": parse_goal(text), "risk": parse_risk(text), "slab": parse_slab(text),
            "senior": bool(re.search(r"\b(retired|retiree|senior|6\d|7\d) ?(years? old|yrs? old)?\b", low)) and any(w in low for w in ("retire", "senior", "old"))}
