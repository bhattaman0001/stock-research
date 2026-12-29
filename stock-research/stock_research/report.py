"""The share report as plain data: what to say, section by section, with no Streamlit in it.

Each section is {'key', 'heading', 'mark', 'lines', 'tables': [{'title', 'rows', 'alt'}], 'chart': {...} | None, 'note'}.
report_view.py draws them. Marks come only from the scorecard rows (tested or long-standing rules) and cash against
profit's own rule of thumb; untested numbers get no mark. Display only: nothing here changes a call.
"""

from stock_research import verdict

FII = "FII (Foreign Institutional Investors)"
DII = "DII (Domestic Institutional Investors)"


def _pct(x, signed: bool = False) -> str:
    if x is None:
        return "n/a"
    if signed and abs(x) < 0.005:                         # rounds to nothing: '0%', not '-0%'
        return "0%"
    return f"{x:+.0%}" if signed else f"{x:.0%}"


def _rs(x) -> str:
    from stock_research.allocation import indian
    return "n/a" if x is None else indian(round(x)) if abs(x) >= 1000 else f"₹{x:,.0f}"     # indian() already adds the ₹


def _crore(x) -> str:
    return f"₹{abs(x):,.0f} crore"


def _first_upper(text: str) -> str:
    """Capitalise the first letter only, so ROE, FII and NSE keep their capitals."""
    return text[:1].upper() + text[1:]


def _mark(marks: list[str]) -> str:
    marks = [m for m in marks if m]
    return "" if not marks else "❌" if "❌" in marks else "⚠️" if "⚠️" in marks else "✅"


def _section(key, heading, mark="", lines=None, tables=None, chart=None, note=None) -> dict:
    return {"key": key, "heading": heading, "mark": mark, "lines": [l for l in (lines or []) if l], "tables": tables or [],
            "chart": chart, "note": note}


def _call(card) -> dict:
    v, s, t = card["verdict"], card.get("short") or {}, card.get("three") or {}
    act = verdict.action(s.get("call"), v["call"])
    size = (card.get("size") or {}).get("line", "")
    calls = " · ".join(x for x in (f"3m: {t['call']} (weaker)" if t else "", f"6m: {s['call']}" if s else "",
                                   f"long run: {v['call']}") if x)
    heading = f"{act['action']}: {size[0].lower() + size[1:]}" if size else act["action"]
    hold = v.get("hold") or ("6 months" if act["action"].startswith("Short-term") else "")
    if (card.get("size") or {}).get("shares") == 0:          # cannot afford one share: no hold period next to 'put in nothing'
        hold = ""
    return {**_section("call", heading, lines=[act["says"] + ".", f"Hold {hold}." if hold else "", calls]), "colour": act["colour"]}


def _business(card, rows) -> dict | None:
    want = ("Business health", "Return on equity", "Debt", "Profit growth")
    mine = [rows[k] for k in want if k in rows]
    cp = card.get("cash_profit")
    if not mine and not cp:
        return None
    line = " · ".join(f"{r['label'].replace('Return on equity', 'ROE (return on equity)')} {r['value']}" for r in mine)
    tables = []
    if cp:
        tables.append({"title": "Cash against profit", "alt": "Operating cash flow as a share of profit, each year",
                       "rows": [{"Year": y["year"], "Cash ÷ profit": _pct(y["ratio"])} for y in cp["years"]],
                       "caption": f"Typical year {_pct(cp['typical'])} {cp['mark']} · {cp['note']}"})
    return _section("business", "The business", _mark([r["mark"] for r in mine] + [(cp or {}).get("mark", "")]), [line], tables)


def _price(card, rows) -> dict | None:
    v = card.get("value") or {}
    pv = rows.get("Price vs worth") if v.get("ok") else None
    lines = [f"Price {pv['value']} (likely worth). {_first_upper(pv['note'])}." if pv else ""]
    tables = []
    pe = card.get("pe") or {}
    if pe.get("today") or pe.get("history"):
        tables.append({"title": "P/E (price to earnings)", "alt": "P/E today from NSE against each past year end",
                       "rows": ([{"When": f"Today ({pe['today']['date']})", "P/E": f"{pe['today']['pe']:.1f}"}] if pe.get("today") else [])
                       + [{"When": h["year"], "P/E": "n/a" if h["pe"] is None else f"{h['pe']:.1f}"} for h in pe.get("history", [])]})
    if (g := v.get("sensitivity")):
        tables.append({"title": "What moves the worth", "alt": "Worth per share at three growth rates and three discount rates",
                       "rows": [{"Growth a year": f"{gr:.1%}"} | {f"Discount {d:.0%}": _rs(val) for d, val in zip(g["discounts"], row)}
                                for gr, row in zip(g["growths"], g["values"])]})
    if card.get("range"):
        tables.append({"title": "What happened before", "alt": "Past returns over each holding period: worst 1 in 10, middle, best 1 in 10",
                       "rows": [{"Held for": r["horizon"], "Worst 1 in 10": _pct(r["worst_10"], True), "Middle": _pct(r["middle"], True),
                                 "Best 1 in 10": _pct(r["best_10"], True), "Ended in a loss": _pct(r["loss_share"])} for r in card["range"]],
                       "caption": "Every past stretch of the share's own history; not a forecast."})
    if not pv and not tables:
        return None
    return {**_section("price", "The price", pv["mark"] if pv else "", lines, tables), "ruler": verdict.ruler(v) if v.get("ok") else ""}


def _who(card) -> dict | None:
    from stock_research import nse_data
    n = card.get("nse") or {}
    d, h, e, ins, flows = n.get("delivery"), n.get("holding") or [], n.get("effect"), n.get("insiders"), card.get("market_flows")
    m = card.get("metrics") or {}
    owners = (f"Owners: founders {_pct(m['promoter_holding'])}, institutions {_pct(m.get('institutional_holding'))}."
              if not h and m.get("promoter_holding") is not None else "")
    if not (d or h or ins or owners):
        return None
    lines = [owners]
    if d:
        lines.append(f"Delivery {d['latest']:.0f}% bought to keep (usual {d['average']:.0f}%).")
    if len(h) >= 2 and None not in (h[0]["fii"], h[1]["fii"], h[0]["dii"], h[1]["dii"]):
        lines.append(f"{FII} {h[0]['fii']:.1f}% ({h[0]['fii'] - h[1]['fii']:+.1f}), {DII} {h[0]['dii']:.1f}% "
                     f"({h[0]['dii'] - h[1]['dii']:+.1f}), {h[0]['quarter']}.")
    if e:
        parts = [f"{'bought more' if g == 'rose' else 'sold'}, next quarter {_pct(e[g]['next_return'], True)} ({e[g]['quarters']}q)"
                 for g in ("rose", "fell") if e[g]["quarters"]]
        lines.append("When institutions " + "; when they ".join(parts) + ". Past pattern, not a tested rule.")
    flow = lambda who, x: (f"{who} {'sold' if x < 0 else 'bought'} {_crore(x)}" if x else "") if x is not None else ""
    if flows and (said := ", ".join(p for p in (flow("FII", flows.get("fii_net")), flow("DII", flows.get("dii_net"))) if p)):
        lines.append(f"Market today: {said}.")
    if ins:
        b, sl = ins["buys"], ins["sells"]
        side = lambda x, word: f"{x['count']} {word} {_crore(x['value'] / 1e7)}" if x["count"] else ""
        moves = ", ".join(p for p in (side(b, "buys"), side(sl, "sells")) if p) or "no buys or sells"
        big = ins["big_holders"][0] if ins["big_holders"] else None
        lines.append(f"Insiders (12 months): {moves}" + (f"; {big['name']} {big['side']} {big['change']}%, now {big['after']}%." if big else "."))
    chart = None
    if len([q for q in h if None not in (q["fii"], q["dii"])]) >= 2:
        chart = {"title": "FII and DII holding by quarter", "alt": "FII and DII holding, % of shares, by quarter",
                 "rows": [{"Quarter": q["quarter"], "FII": q["fii"], "DII": q["dii"]} for q in reversed(h) if None not in (q["fii"], q["dii"])]}
    return _section("who", "Who is buying", "", lines, chart=chart)


def _reading(card) -> dict | None:
    if "reading" not in card:
        return None
    return reading_section(card)


def reading_section(card, heading: str = "What the filings and news say", empty: str = "Not read yet: use Read news and filings.",
                    source: str = "filings and headlines", what: str = "filings",
                    source_none: str | None = None) -> dict:
    """The model's checked points (good, bad, notice, watch) with document and page, its tone, and when it was read."""
    r, running = card.get("reading"), card.get("reading_running")
    if not r:
        note = f"Reading the {what} now; this section fills in when it is done." if running else empty
        return _section("reading", heading, note=note)
    s = r["summary"]
    rows = [{"": label, "Point": p["text"], "From": f"{p['doc']}, p. {p['page']}"}
            for f, label in (("good", "Good"), ("bad", "Bad"), ("notice", "Notice"), ("watch", "Watch")) for p in s.get(f, [])]
    tone = s.get("tone") or {}
    if source == "filings and headlines":
        note = f"Read {r['at'][:10]} from {len(r['docs'])} {source} (news is not verified)."
    else:
        note = f"Read {r['at'][:10]} from {source_none if source_none and not r['docs'] else source} (news is not verified)."
    if running:
        note = f"Reading newer {what} now. " + note
    return _section("reading", heading, lines=[f"Tone: {tone.get('word', 'unclear')}."],
                    tables=[{"title": "Points", "rows": rows, "alt": "Good, bad, notice and watch points with their document and page"}] if rows else [],
                    note=note)


def _today(card, rows) -> dict | None:
    f = card.get("facts") or {}
    if not f.get("close"):
        return None
    lines = [f"{_rs(f['close'])}" + (f" ({f['change_pct']:+.2f}%)" if f.get("change_pct") is not None else "") + f" on {f.get('as_of', '')}."]
    p = (card.get("nse") or {}).get("price") or {}
    if p.get("differences"):
        g = p["differences"][0]
        lines.append(f"NSE and Yahoo closes differ {g['gap']:+.1%} ({g['date']}).")
    if (r6 := rows.get("Last 6 months")):
        lines.append(f"Last 6 months: {r6['value']}, {r6['note']}.")
    from stock_research.card_view import _giving_back
    lines.append("Dividends: " + _giving_back(card).replace(" a share in dividends over the last year", " a share last year").replace(" of the price", "") + ".")
    return _section("today", "Price today", lines=lines)


def _checks(card) -> dict | None:
    from stock_research import checklists
    ck = card.get("checklists")
    if not ck:
        return None
    from stock_research import investor_backtest
    past = investor_backtest.load()
    return _section("checks", "Famous investors' checks", lines=[" · ".join(checklists.summary(k, r) for k, r in ck.items())]
                    + ([investor_backtest.summary(past, short=True)] if past else []))


def _risks(card) -> dict | None:
    flags = card.get("flags") or []
    return _section("risks", "Risks", lines=[_first_upper("; ".join(flags[:3])) + "."]) if flags else None


def _news(card) -> dict | None:
    from stock_research import news
    heads = card.get("headlines") or []
    docs = [d for d in card.get("official") or [] if not news.SKIP.search(d.get("title", ""))]     # meeting notices say nothing
    rows = [{"Date": d.get("date", ""), "What": d["title"][:90], "Kind": "Filing"} for d in docs if d.get("title")][:3]
    rows += [{"Date": h.get("published", "")[:10], "What": h["title"][:90], "Kind": "News"} for h in heads if h.get("title")][:3]
    if not rows:
        return None
    return _section("news", "News and filings", tables=[{"title": "Latest", "rows": rows, "alt": "Newest filings and headlines with their dates"}])


def _sources(card) -> dict:
    from stock_research import sources
    worked = [r for r in sources.status() if r["ok"]]
    line = "Sources: " + (", ".join(r["what"].split(":")[0] + (f" ({r['route']})" if r.get("route") not in ("", "own", None) else "")
                                    for r in worked) or "saved data") + "."
    return _section("sources", "Sources", lines=[line])


def sections(card: dict) -> list[dict]:
    """The report's sections for a company share, in reading order; a section with nothing to show is left out."""
    rows = {r["label"]: r for r in verdict.scorecard(card)}
    out = [_call(card), _business(card, rows), _price(card, rows), _who(card), _reading(card), _today(card, rows),
           _checks(card), _risks(card), _news(card), _sources(card)]
    return [s for s in out if s]


def prose_words(secs: list[dict]) -> int:
    """Words of prose in the report (tables and chart labels not counted)."""
    import re
    return sum(len([w for w in " ".join(s["lines"] + [s.get("note") or ""]).split() if re.search(r"\w", w)]) for s in secs)   # '·' is not a word


# ---------------------------------------------------------------- the other types: same section shape, their own facts

def _call_section(v: dict, size: dict | None, extra: list[str] | None = None) -> dict:
    line = (size or {}).get("line", "")
    short = line and len(line) <= 40                        # a short size line reads well in the heading; a long one goes below
    heading = f"{v['call']}: {line[0].lower() + line[1:]}" if short else v["call"]
    hold = v.get("hold") if (size or {}).get("shares") != 0 else ""      # nothing to buy: no hold period next to it
    lines = ["" if short else line, f"Hold {hold}." if hold else "", *(extra or []), *v.get("reasons", [])[:2]]
    return {**_section("call", heading, lines=lines), "colour": v["colour"]}


def fund_sections(f: dict, v: dict, size: dict | None, rank_rows: list[dict] | None) -> list[dict]:
    """A mutual fund's report: the call, its returns, its worst fall, its rank in its category, the plan type, the source."""
    from stock_research import config
    example = config.MODEL_CAPITAL
    rets = f.get("returns") or {}
    rows = [{"Period": p, "Yearly return": "too new" if r is None else f"{r:.1%}",
             f"{_rs(example)} then is now": "" if r is None else _rs(example * (1 + r) ** int(p.split()[0]))} for p, r in rets.items()]
    ret_lines = [f"NAV (net asset value) ₹{f['nav']:,.2f} on {f.get('as_of', '')}, after the fund's own fees."]
    if rets.get("3 years") is None:
        ret_lines.append("It is too new for a 3-year return.")
    out = [_call_section(v, size),
           _section("returns", "How it has done", lines=ret_lines,
                    tables=[{"title": "Returns", "rows": rows, "alt": "Yearly return over each period and what an example amount grew to"}])]
    wf = f.get("worst_fall")
    if wf is not None:
        out.append(_section("falls", "The rough patches", lines=[f"At its worst it fell {-wf:.0%} from a high: {_rs(example)} would have dropped to "
                                                                 f"about {_rs(example * (1 + wf))} for a while. A fall like this can happen again."]))
    rk = f.get("rank") or {}
    if rk.get("rank"):
        share = rk["rank"] / rk["count"]
        table = []
        if rank_rows:
            show = rank_rows[:5] + [r for r in rank_rows[5:] if r["code"] == f["code"]]
            table = [{"title": f"Top of {rk['category']}", "alt": "The best funds in its category with this fund marked",
                      "rows": [{"Rank": r["rank"], "Fund": ("▶ " if r["code"] == f["code"] else "") + r["name"], "Score": f"{r['score']:.0f}",
                                "3-yr SIP return": _pct(r.get("sip_xirr")), "Worst fall": _pct(r.get("max_drawdown"))} for r in show]}]
        out.append(_section("rank", "Compared with its category", "✅" if share <= 0.2 else "⚠️" if share > 0.5 else "",
                            [f"Rank {rk['rank']} of {rk['count']} in {rk['category']} (score {rk['score']:.0f}/100: SIP (systematic investment "
                             f"plan) return, steadiness, worst fall)."], table))
    good_plan = f.get("direct") and f.get("growth")
    out.append(_section("plan", "Plan type", "✅" if good_plan else "⚠️", [
        "Direct plan: lower yearly fee." if f.get("direct") else "Regular plan: the fee includes a distributor's commission; the Direct plan costs less.",
        "Growth option: gains stay invested." if f.get("growth") else "Payout option: payouts are taxed at your slab and are not extra returns."]))
    o = f.get("official_nav")
    out.append(_section("sources", "Sources", lines=[f"Official NAV from AMFI: ₹{o['nav']:.4f} on {o['date']}; history from mfapi.in." if o
                                                     else "NAVs from AMFI via mfapi.in."]))
    return out


def listed_fund_sections(card: dict) -> list[dict]:
    """An ETF's, bond fund's or REIT/InvIT's report: the call, what it holds and its price against its value (or its payout),
    what happened before, price today, news and filings, sources."""
    v, out = card["verdict"], []
    out.append(_call_section(v, card.get("size")))
    if card["kind"] == "reit":
        m = card.get("metrics") or {}
        y, paid, debt = m.get("distribution_yield"), m.get("distribution_payout_of_ocf"), m.get("net_debt_to_assets")
        if y is None:
            lines, mark = ["Its payouts could not be read, so its yield is not known."], ""
        else:
            lines = [f"Pays out {y:.1%} of its price a year.",
                     f"Payout is {paid:.0%} of the cash its properties bring in." if paid is not None else "",
                     f"Debt is {debt:.0%} of its assets (SEBI's limit is 49%)." if debt is not None else ""]
            bad = (paid is not None and paid > 1) or (debt is not None and debt > 0.49)
            mark = "❌" if bad else "⚠️" if v["call"] == "Wait" else "✅"
        if card.get("turnover") is not None and card["turnover"] < verdict.MIN_TURNOVER:
            lines.append(f"Thinly traded: about ₹{card['turnover'] / 1e7:.1f} crore a day.")
        out.append(_section("payout", "What it pays (REIT / InvIT: a property or infrastructure trust)", mark, lines))
    else:
        nav, turnover = card.get("etf") or {}, card.get("turnover")
        lines = [f"Holds: {nav['underlying']}." if nav.get("underlying") else ""]
        if nav.get("nav"):
            lines.append(f"Price ₹{nav['price']:,.2f} against NAV (net asset value) ₹{nav['nav']:,.2f}: "
                         f"{'premium' if nav['premium'] >= 0 else 'discount'} {abs(nav['premium']):.1%}.")
        else:
            lines.append("NAV (net asset value) from NSE: not available now.")
        if turnover is not None:
            lines.append(f"About ₹{turnover / 1e7:,.1f} crore trades a day.")
        bad = (nav.get("premium") or 0) > verdict.MAX_PREMIUM or (turnover is not None and turnover < verdict.MIN_TURNOVER)
        out.append(_section("tracking", "Price against its real value", "❌" if bad else "✅" if nav.get("nav") else "", lines))
    if card.get("range"):
        out.append(_section("range", "What happened before", tables=[{
            "title": "Past returns", "alt": "Past returns over each holding period: worst 1 in 10, middle, best 1 in 10",
            "rows": [{"Held for": r["horizon"], "Worst 1 in 10": _pct(r["worst_10"], True), "Middle": _pct(r["middle"], True),
                      "Best 1 in 10": _pct(r["best_10"], True), "Ended in a loss": _pct(r["loss_share"])} for r in card["range"]],
            "caption": "Every past stretch of its own history; not a forecast."}]))
    out += [_today(card, {}), _news(card), _sources(card)]
    return [s for s in out if s]


def bond_sections(r: dict, slab: float) -> list[dict]:
    """A bond's or NCD's report: the call, its terms, warning words in its documents, the documents read, sources."""
    from stock_research import bond_research
    out = [_call_section(r["verdict"], r.get("size"))]
    out.append(_section("terms", "The terms", lines=["YTM (yield to maturity) is what it pays a year if held to the end; G-Sec is the government bond."],
                        tables=[{"title": "The bond in short", "rows": bond_research.fact_rows(r, slab),
                                 "alt": "The bond's rating, what it pays before and after tax, until when, against the government bond, and selling early"}]))
    warns = (r.get("facts") or {}).get("warnings") or []
    if warns:
        out.append(_section("watch", "Watch", "⚠️", [f"'{w['word']}' in {w['source'].replace(' (rating agency)', '')}: \"{w['context'][:90]}\""
                                                     for w in warns[:2]]))
    docs = r.get("docs") or []
    if docs:
        out.append(_section("documents", "What was read", tables=[{
            "title": "Documents", "alt": "The documents read about this bond, official or not, with their source",
            "rows": [{"": "Official" if d["official"] else "Unofficial", "Title": (d.get("title") or d["url"])[:80],
                      "Source": d.get("source", ""), "Link": d["url"]} for d in docs]}]))
    n, official = len(docs), sum(bool(d.get("official")) for d in docs)
    line = (f"{n} document{'s' if n != 1 else ''} ({official} official)"
            + ("; fresh from the rating agencies' own sites." if r.get("new_docs") else
               "; nothing new could be fetched, so saved documents were used." if r.get("blocked") else "."))
    out.append(_section("sources", "Sources", lines=[line]))
    return out


def scheme_sections(s, v: dict, size: dict | None, result: dict | None, facts: list[str] | None = None) -> list[dict]:
    """A government scheme's report: the call, its terms, the calculator's result (once it has run), the scheme's facts.
    The calculator itself is drawn by the view between 'terms' and 'result'."""
    from stock_research import fixed_income
    mark = {"green": "✅", "orange": "⚠️", "red": "❌"}.get(v["colour"], "")       # the after-tax rule scheme_decide already applies
    out = [_call_section(v, size),
           _section("terms", "The terms", mark, [f"{s.rate}% a year for {s.years:g} years; "
                                                 + ("tax-free." if s.tax_free else "interest is taxed at your slab."),
                                                 f"Rates for {fixed_income.RATES_AS_OF}; the government resets them every quarter."])]
    if result:
        o = result
        rows = [{"What": "You put in", "Amount": _rs(o["invested"])},
                {"What": f"Paid to you every {o['every']}" if o["periodic"] else "Interest earned", "Amount": _rs(o["periodic"] or o["interest"])},
                {"What": "Tax on the interest", "Amount": _rs(o["tax"])},
                {"What": "Back to you at the end", "Amount": _rs(o["maturity"])}]
        out.append(_section("result", "What it would pay you", tables=[{"title": "Your amount", "rows": rows,
                                                                         "alt": "What you put in, what it pays, the tax and what comes back"}],
                            note=f"Total interest over {s.years:g} years: {_rs(o['interest'])} before tax, {_rs(o['after_tax_interest'])} after."))
    if facts:
        out.append(_section("facts", "Good to know", lines=[f for f in facts[:4]]))
    return out
