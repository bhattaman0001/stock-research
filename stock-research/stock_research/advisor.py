"""Advisor agents: compare several investments side by side, and plan where a sum could go. Python decides everything; the model only
writes it up (with the self-checking loop in the app).

  compare(names, amount, slab)  -> each name is found and analysed with the same tools as a single lookup (government scheme, mutual
                                   fund, bond, FD, listed share), then one side-by-side fact sheet is built: return before and after tax,
                                   risk, getting money out, lock-in, and each option's own facts.
  plan(profile)                 -> a rule-based split of the amount across government schemes, deposits and an equity index fund,
                                   chosen from the horizon, goal and risk level; every fixed part is worked out to the rupee. The rules
                                   are written below in plain sight; they are a starting point, to be checked against past results.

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


# ---------------------------------------------------------------- "invest X in bonds": the bond options themselves
# A money question about a type of investment ('I want to put 20,000 in bonds') is answered by comparing the main options of that type
# for that amount, after tax, instead of the general three-plan split. Each option is built from live or ranked data, not guessed.

BOND_CHOICES = ["Government bond (G-Sec)", "RBI Floating Rate Savings Bond", "Best short duration debt fund", "Best corporate bond fund"]
FRSB_SPREAD = 0.35            # RBI Floating Rate Savings Bonds pay the NSC rate + 0.35 points, reset every 6 months


def _bond_choice(name: str, amount: float, slab: float) -> dict | None:
    tax = slab / 100 * (1 + assistant.TAX["cess"])
    row = {"name": name, "matched": name, "category": "bond", "before_tax": None, "after_tax": None, "lines": []}
    if name == BOND_CHOICES[0]:
        try:
            y, as_of = fixed_income.gsec_yield()
        except Exception:
            y, as_of = None, None
        row.update(kind="gsec", before_tax=y, after_tax=y * (1 - tax) if y else None, lines=[
            f"Government of India 10-year bond yield: {y:.2%} (as of {as_of})." if y else "The government bond yield could not be fetched just now.",
            "Bought through RBI Retail Direct or a broker; no default risk. Interest is taxed at your slab every year. You can sell before maturity, "
            "but the price moves with interest rates (rates up, price down)."])
    elif name == BOND_CHOICES[1]:
        r = (fixed_income.SCHEMES["nsc"].rate + FRSB_SPREAD) / 100
        # not traded: it behaves like a government savings scheme (locked, no price swings), not a market bond
        row.update(kind="scheme", before_tax=r, after_tax=r * (1 - tax), lines=[
            f"RBI Floating Rate Savings Bond: {r:.2%} a year now (NSC rate + {FRSB_SPREAD} points, reset every 6 months), paid every 6 months.",
            "Issued by the Government of India: no default risk. Locked for 7 years (earlier exit only for senior citizens). Minimum ₹1,000; "
            "interest taxed at your slab. Bought from banks such as SBI, HDFC, ICICI or Axis."])
    else:
        from stock_research import fund_rank
        cat = "Short Duration Debt" if "short" in name.lower() else "Corporate Bond"
        try:
            f = fund_rank.top(cat, 1)[0]
        except Exception:
            row.update(kind="fund_debt", lines=[f"{name}: the fund ranking could not be worked out just now."])
            return row
        past = f.get("cagr3")
        row.update(kind="fund_debt", matched=f"{f['name']} (#1 {cat})", past=past, lines=[
            f"{f['name']}: #1 of the {cat} funds ranked (score {f['score']:.0f}/100); {past:.1%} a year over the last 3 years after its fees"
            + (f", worst fall in 5 years {f['max_drawdown']:.1%}" if f.get("max_drawdown") is not None else "") + ".",
            "A debt fund holds many bonds; any day you can take money out (a small exit charge in the first months for some). Gains are "
            "taxed at your slab, whatever the holding period. Past returns are not a promise."])
    return row


def option_facts(name: str, amount: float, slab: float, find=None, analyse_listed=None) -> dict:
    """Find and analyse one option the same way a single lookup would, and summarise it for the side-by-side table."""
    if name in BOND_CHOICES:
        row = _bond_choice(name, amount, slab)
        row["type_line"] = assistant.facts_for(row["kind"], amount, slab)[:1]
        return row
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
             "use the same tax for every option, so they compare fairly).",
             f"The investor's own income-tax slab is {slab:g}% (they chose it); every after-tax figure here already uses it, so the slab is worked out."]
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


def plan(p: Profile, share: float | None = None) -> dict:
    """The split for one profile. `share` overrides the equity share the rules would pick (the three-plan view passes its own)."""
    if p.amount <= 0 or p.years <= 0:
        raise ValueError("Give an amount and a number of years above zero.")
    share = equity_share(p) if share is None else share
    eq = round(p.amount * share, -3)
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
             f"Rules used (Python, fixed): equity share for {RISKS[p.risk]} risk is "
             f"{EQUITY_BY_RISK[p.risk]:.0%}; none under 3 years, half for 3-5 years, at most 20% for income and 10% for safety goals. "
             f"Here that gives {share:.0%} in equity. Fixed parts go to government options in this order, each up to its limit: "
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
    return {"parts": parts, "subject": subject, "equity_share": share}


# ---------------------------------------------------------------- three plans, each with a range of outcomes
# The same profile is planned three ways (Safe, Balanced, Growth) that differ only in how much goes into equity. The fixed part uses
# the planner's own government choices; the equity part goes into the top-ranked funds (fund_rank) of a few categories; simulate.run
# then replays those funds' real past returns to show a bad, typical and good case for every year.

STYLES = {"safe": "Safe", "balanced": "Balanced", "growth": "Growth"}
SLEEVES = {   # how each plan's equity part is shared between fund categories (the best-ranked fund of each is used)
    "safe": {"Nifty 50 Index": 1.0},
    "balanced": {"Nifty 50 Index": 0.5, "Flexi Cap": 0.5},
    "growth": {"Flexi Cap": 0.5, "Mid Cap": 0.3, "Nifty 50 Index": 0.2},
}


def plan_mixes(p: Profile) -> dict[str, float]:
    """The share of the amount that goes into equity in each of the three plans: {'safe': .., 'balanced': .., 'growth': ..}, each 0 to 1."""
    balanced = equity_share(p)                         # the planner's own rule: 0 under 3 years, halved for 3-5, capped for income/safety
    if balanced == 0:
        return {"safe": 0.0, "balanced": 0.0, "growth": 0.0}
    cap = {"income": 0.35, "safety": 0.20}.get(p.goal, 0.90)        # even the Growth plan keeps most of an income or safety goal fixed
    return {"safe": round(balanced / 2, 2), "balanced": balanced, "growth": round(min(cap, balanced * 1.5 + 0.10), 2)}


def three_plans(p: Profile, top_fn=None, nav_fn=None, paths: int | None = None, mood_fn=None) -> dict:
    """{'plans': [{'style', 'label', 'equity_share', 'parts', 'funds', 'sim'}...], 'subject'}: three versions of the plan, each with
    the funds it would use and its simulated range."""
    from stock_research import fund_rank, simulate
    top_fn = top_fn or (lambda cat: fund_rank.top(cat, 1)[0])
    nav_fn = nav_fn or fund_rank.sim_history
    mixes = plan_mixes(p)
    plans, picked = [], {}
    for style, label in STYLES.items():
        share = max(0.0, min(1.0, float(mixes[style])))
        base = plan(p, share=share)
        fixed = [x for x in base["parts"] if x["rate"] is not None]
        equity = sum(x["amount"] for x in base["parts"] if x["rate"] is None)
        funds, returns, weights = [], None, None
        if equity > 0:
            for cat, w in SLEEVES[style].items():
                if cat not in picked:
                    picked[cat] = top_fn(cat)
                f = picked[cat]
                funds.append({"category": cat, "weight": w, "amount": round(equity * w, -2), **{k: f.get(k) for k in
                              ("code", "name", "rank", "score", "sip_xirr", "cagr3", "cagr5", "max_drawdown")}})
            returns = simulate.joint_returns({f["name"]: nav_fn(f["code"], f["category"]) for f in funds})
            weights = {f["name"]: f["weight"] for f in funds}
        sim = simulate.run(fixed, equity, returns, weights, p.years, **({"paths": paths} if paths else {}))
        plans.append({"style": style, "label": label, "equity_share": share, "equity": equity, "parts": fixed, "funds": funds, "sim": sim})
    from stock_research import market_mood
    try:
        mood = (mood_fn or market_mood.mood)()
    except Exception:
        mood = None
    subject = _plans_subject(p, plans)
    if mood:                                          # how fast the equity part should go in, given the market today
        subject["notes"] = subject["notes"][:-1] + market_mood.mood_lines(mood)
    return {"plans": plans, "subject": subject, "mood": mood}


def _plans_subject(p: Profile, plans: list[dict]) -> dict:
    lines = [f"Profile: ₹{p.amount:,.0f} for {p.years:g} years, goal {GOALS[p.goal]}, risk {RISKS[p.risk]}, tax slab {p.slab:g}%"
             + (", aged 60 or over" if p.senior else "") + ".",
             "Three plans differ only in the equity share. Ranges come from replaying the chosen funds' real monthly returns of up to the "
             "last 10 years (before a fund existed, its category's average) in random 12-month blocks (5,000 paths), after tax; bad case = 1 path in 10 did worse, good case = 1 in 10 did better."]
    for pl in plans:
        f = pl["sim"]["final"]
        safe = f"the bad case is above the money put in from year {f['safe_year']:g}" if f["safe_year"] else "the bad case stays below the money put in"
        lines.append(f"{pl['label']} plan: {pl['equity_share']:.0%} in equity (₹{pl['equity']:,.0f}), ₹{p.amount - pl['equity']:,.0f} fixed. After "
                     f"{p.years:g} years, after tax: bad case ₹{f['p10']:,.0f}, typical ₹{f['p50']:,.0f} (about {f['yearly_p50']:.1%} a year), good case "
                     f"₹{f['p90']:,.0f}; chance of ending below the ₹{f['put_in']:,.0f} put in: {f['loss_chance']:.0%}; {safe}.")
        if pl["equity"] > 0:
            lines.append(f"{pl['label']} plan, equity fall along the way: in the bad case the equity part drops {-f['equity_dip']:.0%} from a high at some point.")
        for x in pl["parts"]:
            again = (f"; the range assumes it is reinvested at the same rate for the remaining {p.years - x['years']:g} years"
                     if x["years"] and x["years"] < p.years else "")
            lines.append(f"{pl['label']} plan, fixed: ₹{x['amount']:,.0f} in {x['part']} at {x['rate']}% for {x['years']:g} years{again}.")
        for fd in pl["funds"]:
            lines.append(f"{pl['label']} plan, equity: ₹{fd['amount']:,.0f} in {fd['name']} (#{fd['rank']} in {fd['category']}, score {fd['score']:.0f}/100; "
                         f"3-year SIP return {fd['sip_xirr']:.1%}, worst fall in 5 years {fd['max_drawdown']:.0%}).")
    lines.append("Put the equity part in through monthly instalments over 6-12 months (an STP from a liquid fund) rather than all on one day.")
    return {"symbol": None, "name": f"Three plans for ₹{p.amount:,.0f} over {p.years:g} years", "sector": "Plan", "kind": "plan",
            "amount": p.amount, "slab": p.slab, "notes": lines, "format": PLANS_FORMAT, "required": PLAN_REQUIRED}


PLANS_FORMAT = """ANSWER FORMAT (plain words, short sentences, Indian number style):
**Bottom line:** which of the three plans fits this profile best and why, in one or two sentences; name its funds and amounts; bold the plan.
**Key numbers:** one bullet per plan: equity share, typical and bad-case value after tax, chance of ending below the money put in, with fact ids.
**Watch out:** 1 to 3 bullets: the bad case, the equity fall along the way, lock-ins, and that the ranges replay the past, with fact ids.
**Not covered:** one line on what is missing (leave out if nothing)."""


PLAN_FIELDS = ("amount", "years", "goal", "risk", "slab", "senior")


def plan_change(used: dict, text: str) -> dict:
    """What a follow-up message changes in the plan that was made: {field: new value}, or {} to keep the plan and just answer.

    `used` holds the inputs the last plan ran with (the PLAN_FIELDS). `text` is the follow-up, e.g. "what if I keep it 10 years?",
    "make it safer", "I am in the 20% slab", "add 50,000 more", or "why so much in NSC?" (no change)."""
    said = profile_from_text(text)                       # what the message states; None for anything it does not mention
    low = text.lower()
    if not said["senior"]:
        said["senior"] = None                            # never mentioned is not 'under 60'
    if said["amount"] and re.search(r"\b(more|another|extra|add|additional|top up)\b", low):
        said["amount"] += used["amount"]                 # 'add 50,000 more' adds to the plan
    if said["risk"] is None and (step := -1 if re.search(r"\b(safer|less risk|lower risk)\b", low) else
                                 1 if re.search(r"\b(riskier|more risk|higher risk|more aggressive)\b", low) else 0):
        keys = list(RISKS)
        said["risk"] = keys[max(0, min(len(keys) - 1, keys.index(used["risk"]) + step))]
    return {k: said[k] for k in PLAN_FIELDS if said.get(k) is not None and said[k] != used.get(k)}


def profile_from_text(text: str) -> dict:
    """What can be read from the message; the app asks for the rest in a small form."""
    low = text.lower()
    return {"amount": parse_amount(text), "years": parse_years(text), "goal": parse_goal(text), "risk": parse_risk(text), "slab": parse_slab(text),
            "senior": bool(re.search(r"\b(retired|retiree|senior|6\d|7\d) ?(years? old|yrs? old)?\b", low)) and any(w in low for w in ("retire", "senior", "old"))}
