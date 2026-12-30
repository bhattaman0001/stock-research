"""The sidebar tools: My holdings, Find investments (every investment type), IPOs, My money, My journal and the track record. Split out of app.py."""

from datetime import date, datetime, timedelta
import pandas as pd
import streamlit as st
from stock_research import market_data, portfolio, products
from stock_research.card_view import _amt


TAX_SLABS = {0: "0% · income up to ₹12 lakh (no tax after the rebate)", 5: "5% · ₹4-8 lakh part of income", 10: "10% · ₹8-12 lakh",
             15: "15% · ₹12-16 lakh", 20: "20% · ₹16-20 lakh (old regime: ₹5-10 lakh)", 25: "25% · ₹20-24 lakh", 30: "30% · above ₹24 lakh (old regime: above ₹10 lakh)"}


def _slab(col, help_: str, key: str, disabled: bool = False, value: float | None = None) -> float:
    """Income-tax slab as a fixed list: the slabs are set by law, so there is nothing to type."""
    keys = list(TAX_SLABS)
    return float(col.selectbox("Your income-tax slab", keys, index=keys.index(int(value)) if value is not None and int(value) in keys else len(keys) - 1, format_func=TAX_SLABS.get, disabled=disabled, key=key,
                               help=help_ + " Pick the highest slab your income reaches: extra interest is taxed at that rate. A 4% cess is added on top."))


def _my_journal() -> None:
    """Your decisions and how they turned out, against the app's call on the same entries."""
    from stock_research import journal
    try:
        journal.check_due()
    except Exception:
        pass
    card, rows = journal.scorecard(), journal.entries()
    label = f"My journal · {card['you']['right']}/{card['you']['of']} right" if card["you"]["of"] else f"My journal · {len(rows)} noted"
    with st.popover(label, icon=":material/menu_book:", width="stretch"):
        if not rows:
            st.caption("Nothing noted yet. Use **Note my decision** on any result: what you did, and why.")
            return
        if card["you"]["of"]:
            avg = lambda x: f" (average {x:+.1%})" if x is not None else ""
            st.markdown(f"**You:** right {card['you']['right']} of {card['you']['of']}{avg(card['you']['avg'])} · **the app's call:** right "
                        f"{card['app']['right']} of {card['app']['of']}{avg(card['app']['avg'])}")
        st.caption(f"{card['waiting']} waiting for their 6- or 12-month check" + (f" · {card['unscored']} bonds or schemes noted, not scored "
                   "(their return is fixed)" if card["unscored"] else ""))
        st.markdown("\n".join(f"- {e['made']} · **{e['action']}** {e['name']}" + (f" · {portfolio.indian(e['amount'])}" if e["amount"] else "")
                               + (f" · app: {e['app_call']}" if e["app_call"] else "") + (f" · :gray[{e['reason']}]" if e["reason"] else "")
                               for e in rows[:8]))


def health_text(score) -> str:
    """A health score with a colour that reads as good or bad: green 70+, amber 40-69, red under 40."""
    return "—" if score is None else f"{'🟢' if score >= 70 else '🟡' if score >= 40 else '🔴'} {score:.0f}"


@st.cache_data(ttl=3600, show_spinner=False)
def _check_ledger(today: str) -> int:
    """Check the decisions that fell due (at most once an hour): their outcome is what the track record counts."""
    from stock_research import ledger
    try:
        return ledger.check_due()
    except Exception:
        return 0


def _track_record() -> None:
    """How often the app's own calls turned out right, from the ledger: a popover at the top of the sidebar."""
    from stock_research import ledger
    _check_ledger(str(market_data.status()["now"].date()))
    card = ledger.scorecard()
    scored = sum(s["calls"] for s in card["shares"].values())
    right = sum(s["right"] for s in card["shares"].values())
    label = f"Track record · {right}/{scored} right" if scored else f"Track record · {card['open']} waiting"
    with st.popover(label, icon=":material/fact_check:", width="stretch"):
        st.caption(f"{card['total']} calls written down, {card['open']} not due yet. A buy call is right if the price was higher by "
                   "then, an avoid call if it was not; 'wait' is not scored.")
        if card["shares"]:
            st.dataframe(pd.DataFrame([{"Time frame": horizon_label(h), "Calls checked": s["calls"], "Right": s["right_share"],
                                        "Average return after": s["avg_ret"]} for h, s in card["shares"].items()]),
                         hide_index=True, width="stretch",
                         column_config={"Right": st.column_config.NumberColumn(format="percent"),
                                        "Average return after": st.column_config.NumberColumn(format="percent")})
        if card["recent"]:
            st.caption("Latest checked: " + " · ".join(f"{r['subject']} {r['decision'].lower()} → {r['ret']:+.1%} ({r['verdict']})"
                                                        for r in card["recent"][:3]))
        elif not scored:
            first = ledger.next_due()
            st.caption(f"First results on **{pd.Timestamp(first):%d %b %Y}**." if first else "Nothing to check yet.")


SLABS = [0, 5, 10, 15, 20, 25, 30]


@st.dialog("My holdings", width="large")
def _holdings_dialog() -> None:
    """What you own: value, exact tax if sold today, when waiting saves tax, tax-free gain booking, and warning signs per holding."""
    from datetime import date
    from stock_research import holdings
    with st.expander("Add a purchase", icon=":material/add_circle:", expanded=not holdings.lots()):
        kind = st.segmented_control("What", ["Share", "Mutual fund", "Bond / NCD"], default="Share", key="h_kind")
        if kind == "Bond / NCD":
            from stock_research import bond_research
            bond_name = st.text_input("Bond or borrower", key="h_bond_name", placeholder="e.g. Navi Finserv NCD May 2028")
            bond_rating = st.selectbox("Its credit rating", ["Sovereign"] + bond_research.SCALE, index=5, key="h_bond_rating",
                                       help="From the bond's page in your broker app. Bond limits use it: AAA up to 20%, AA 10%, A range 2.5% each and 5% together.")
        elif kind == "Mutual fund":
            q = st.text_input("Fund name", key="h_fund_q", placeholder="e.g. Parag Parikh Flexi Cap")
            found = products.search_funds(q) if len(q.strip()) >= 3 else []
            pick = st.selectbox("Which one", found, format_func=lambda f: f["name"], key="h_fund_pick") if found else None
        else:
            sym = st.text_input("NSE symbol", key="h_sym", placeholder="e.g. ITC").strip().upper()
        with st.form("h_add", border=False):
            c = st.columns(3)
            qty = c[0].number_input("Shares" if kind == "Share" else "Units", min_value=0.0, step=1.0, key="h_qty")
            price = c[1].number_input("Price paid per unit (₹)" if kind == "Bond / NCD" else "Buy price / NAV (₹)", min_value=0.0, step=1.0,
                                      format="%.2f", key="h_price")
            when = c[2].date_input("Bought on", value=date.today(), max_value=date.today(), key="h_date")
            if st.form_submit_button("Add", icon=":material/add:", type="primary"):
                try:
                    if kind == "Bond / NCD":
                        if not bond_name.strip():
                            raise ValueError("Type the bond or its borrower.")
                        holdings.add_bond(bond_name, bond_rating, qty, price, when)
                    elif kind == "Mutual fund":
                        if not pick:
                            raise ValueError("Search and pick the fund first.")
                        from stock_research import fund_rank
                        m = fund_rank.meta(pick["code"])
                        holdings.add("fund", str(pick["code"]), pick["name"], qty, price, when, m.get("category", ""))
                    else:
                        if not sym:
                            raise ValueError("Type the NSE symbol.")
                        market_data.update_prices(sym)
                        if market_data.load_prices(sym).empty:
                            raise ValueError(f"No prices found for {sym} on NSE.")
                        holdings.add("share", sym, sym, qty, price, when)
                    st.rerun(scope="fragment")
                except Exception as exc:
                    st.error(str(exc))
    if not holdings.lots():
        st.caption("Nothing added yet. Each purchase is one line (a 'lot'), because each has its own date and price for tax.")
        return
    c = st.columns(2)
    slab = c[0].selectbox("Your income-tax slab (%)", SLABS, index=SLABS.index(30), key="h_slab", help="For debt funds, taxed at your slab.")
    booked = c[1].number_input("Long-term gains already booked since 1 April (₹)", min_value=0.0, step=10000.0, key="h_booked",
                               help="Uses up part of the ₹1.25 lakh a year that is tax-free.")
    with st.spinner("Checking prices, tax and warning signs…"):
        rv = holdings.review(slab=slab, booked_long=booked)
    t = rv["total"]
    with st.container(horizontal=True):
        st.metric("Worth today", _amt(t["value"]), f"{_amt(t['gain'])} ({t['gain'] / t['cost']:+.1%})" if t["cost"] else None, border=True)
        st.metric("Tax if you sold everything today", _amt(max(t["tax_if_sold"], 0)), "after the yearly exemption", delta_color="off", border=True)
        st.metric("Tax-free gain left this year", _amt(rv["harvest"]["exempt_left"]), f"{rv['harvest']['days_left']} days to 31 March",
                  delta_color="off", border=True)
    rows = []
    for r in rv["rows"]:
        lot, tx = r["lot"], r["tax"]
        rows.append({"Holding": lot["name"] + (f" ({lot['category']}, at cost)" if lot["kind"] == "bond" else ""), "Qty": lot["qty"],
                     "Bought": lot["buy_date"], "Buy": lot["buy_price"], "Now": r["price"],
                     "Gain": tx["gain"] if tx else None, "Term": {"long": "Long", "short": "Short", "slab": "Slab"}.get(tx["term"]) if tx else "no price",
                     "Tax if sold now": tx["tax"] if tx else None,
                     "Long-term in": f"{tx['days_to_long']} days" if tx and tx.get("days_to_long") else "",
                     "Signs": len(r["signs"])})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Buy": st.column_config.NumberColumn(format="₹%.2f"), "Now": st.column_config.NumberColumn(format="₹%.2f"),
                                "Gain": st.column_config.NumberColumn(format="₹%.0f"), "Tax if sold now": st.column_config.NumberColumn(format="₹%.0f"),
                                "Signs": st.column_config.NumberColumn(help="Warning signs: see below")})
    if rv["waits"]:
        st.markdown("**:material/hourglass_top: Wait before selling these**")
        for r in rv["waits"]:
            tx = r["tax"]
            st.markdown(f"- **{r['lot']['name']}** ({r['lot']['qty']:g}, bought {r['lot']['buy_date']}): long-term from **{tx['long_from']}**, "
                        f"in {tx['days_to_long']} days. Waiting cuts the tax from 20% to 12.5% and saves about **{_amt(tx['saving_if_wait'])}**.")
    h = rv["harvest"]
    if h["picks"]:
        st.markdown(f"**:material/savings: Book tax-free gains before {h['deadline']}**")
        st.markdown("\n".join(f"- Sell and buy back **{p['units']:g}** of {p['lot']['name']}: books {_amt(p['gain'])} of gain tax-free" for p in h["picks"]))
        st.caption(f"That uses {_amt(h['booked_tax_free'])} of the yearly exemption and raises your buy price, so a later sale pays about "
                   f"{_amt(h['future_tax_saved'])} less tax. Buy back the same day; shares sold and bought back count as a new purchase date.")
    if h["losses"]:
        st.caption(":material/trending_down: In a loss now: " + ", ".join(f"{x['lot']['name']} ({_amt(x['loss'])}, {x['term']}-term)" for x in h["losses"])
                   + ". Booking a loss this year cuts this year's taxable gains (short-term losses count against both kinds).")
    signs = [(r["lot"], s) for r in rv["rows"] for s in r["signs"]]
    st.markdown(f"**:material/warning: Warning signs** · {len(signs) or 'none'}")
    for lot, s in signs:
        st.markdown(f"- :{s['level']}[**{lot['name']}: {s['sign']}**]  \n  {s['check']}")
    with st.expander("Remove a purchase", icon=":material/delete:"):
        for r in rv["rows"]:
            lot = r["lot"]
            if st.button(f"Remove {lot['qty']:g} of {lot['name']} ({lot['buy_date']})", key=f"h_del_{lot['id']}", type="tertiary"):
                holdings.remove(lot["id"])
                st.rerun(scope="fragment")


def _unread_reason(error: str) -> str:
    """Why a share in the index has no calls: too new to have the prices the checks need, or its data could not be read."""
    return "Too new: under 210 days of prices" if "210 days" in (error or "") else "Could not be read"


def _shares_tab() -> None:
    """Shares in Find investments: every share in a Nifty index checked for a strong business, a fair price and a rising trend; open any of them as a full card.
    Picking an index shows its last saved scan at once; a new scan runs only on the button, in the background (scanner.start), so
    switching index or closing this window does not stop it, and a stopped scan carries on where it left off."""
    from stock_research import scanner
    from datetime import date
    key = st.segmented_control("Index", list(scanner.INDEXES), default="nifty100",
                               format_func=scanner.INDEXES.get, key="scan_idx") or "nifty100"
    res = scanner.latest(key)
    fresh = res is not None and res["as_of"] == date.today().isoformat()
    running = scanner.status(key)["running"]
    c = st.columns([3, 1], vertical_alignment="center")
    with c[0]:
        _scan_status(key, res, fresh, running)
    if c[1].button("Scan again" if fresh else "Scan now", icon=":material/refresh:", key=f"scan_go_{key}", disabled=running, width="stretch"):
        scanner.start(key, force=fresh)
        st.session_state["reopen_discover"] = True        # a full rerun closes the window; this opens it again, now following the scan
        st.rerun()
    if not res:
        return
    ok = [r for r in res["rows"] if not r["error"]]
    if st.segmented_control("View", ["All shares", "By industry"], default="All shares", key="scan_view", label_visibility="collapsed") == "By industry":
        _industry_view(scanner, ok, key)
        return
    passing_only = st.toggle("Only shares passing all tests", key="scan_passing_only")
    unread = [r for r in res["rows"] if r["error"]]
    rows = [r for r in ok if r["passed"] == r["out_of"]] if passing_only else ok + unread    # every member, unreadable ones last
    st.caption(f"{scanner.INDEXES[key]} · {len(ok)} checked on {res['as_of']}" + (f", {res['failed']} could not be read" if res["failed"] else "")
               + f" · **{sum(r['passed'] == r['out_of'] for r in ok)}** pass every test (strong business, fair price, rising)")
    with st.expander("How to read this", icon=":material/help:"):
        st.markdown("- **Action** combines the calls, the same as the share card: the long run (business health and price against worth) "
                    "decides whether; the 6 months (last 6 months better than 80% of Nifty 200 shares) decides how fast. "
                    "**3 months** follows the 6-month ranking, held half as long: a weaker edge. — means scan again to see it.\n"
                    "- **Strong business:** health 65/100+, at most one warning sign. **Fair price:** within 15% of its worth, or the price expects "
                    "little more growth than the business has shown (return on equity for banks and NBFCs). **Rising:** above its 50- and "
                    "200-day averages.\n- **Health:** 🟢 70+ · 🟡 40-69 · 🔴 under 40.")
    _copyable(pd.DataFrame([{"Share": r["symbol"], "Company": r["name"], "Action": _action_text(r),
                                "3 months": _call_cell(r.get("short_call")), "6 months": _call_cell(r.get("short_call")),
                                "Long run": _call_cell(r.get("long_call")), "Health": health_text(r["score"]),
                                "Industry": r["industry"], "Price": r["price"], "Worth": r["fair_value"], "1 year": r["return_1y"]}
                               if not r["error"] else
                               {"Share": r["symbol"], "Company": r.get("name", ""), "Action": _unread_reason(r["error"]),
                                "Industry": r.get("industry", "")} for r in rows]),
                 f"scan_table_{len(rows)}", [r["symbol"] for r in rows], height=380,
                 column_config={"Price": st.column_config.NumberColumn(format="₹%.2f"), "Worth": st.column_config.NumberColumn(format="₹%.0f"),
                                "1 year": st.column_config.NumberColumn(format="percent"),
                                "Health": st.column_config.TextColumn(help="Business health out of 100: 🟢 70+, 🟡 40-69, 🔴 under 40"),
                                "Action": st.column_config.TextColumn(help="What to do, from the calls: the long run decides whether, "
                                                                      "the 6 months how fast"),
                                "3 months": st.column_config.TextColumn(help="Follows the 6-month ranking, held 3 months: a weaker "
                                                                        "edge (about 1% over 3 months, ahead 61% of the time)")})


COLOUR_DOT = {"green": "🟢", "orange": "🟠", "gray": "⚪", "red": "🔴"}
CLICK_HINT = "Copy puts the NSE symbol, or the name, on this Mac's clipboard to paste where you like."


def copy_text(text: str, run=None) -> bool:
    """Put text on this Mac's clipboard (macOS pbcopy). The app runs on this Mac, so this works when you use it here; False when it
    cannot (another computer, no pbcopy), and the caller then shows the text to copy by hand."""
    import subprocess
    try:
        (run or subprocess.run)(["pbcopy"], input=text.encode(), check=True, timeout=5)
        return True
    except Exception:
        return False


def _on_copy(state_key: str, values: list[str]) -> None:
    click = st.session_state.get(state_key)
    if not click:
        return
    text = values[click["row"]]
    if copy_text(text):
        st.toast(f"Copied {text}", icon=":material/content_copy:")
    else:
        st.toast(f"Could not copy here: {text}", icon=":material/content_copy:")


def _copyable(df: pd.DataFrame, key: str, values: list[str], **kw) -> None:
    """A table whose first column copies: each button shows what it copies (an NSE symbol or a name) and puts it on the clipboard.
    When the first column already holds exactly those values it becomes the button; otherwise a Copy column is put in front."""
    df = df.copy()
    col = df.columns[0] if len(df.columns) and list(df.iloc[:, 0].astype(str)) == list(values) else "Copy"
    if col == "Copy":
        df.insert(0, "Copy", values)
    config = dict(kw.pop("column_config", None) or {})
    config[col] = st.column_config.ButtonColumn(col, help="Click to copy to this Mac's clipboard", type="tertiary", pinned=True,
                                                on_click=_on_copy, args=(f"{key}_copy", values), key=f"{key}_copy")
    st.dataframe(df, key=key, hide_index=True, width="stretch", column_config=config, **kw)


def _action_text(r: dict) -> str:
    """'🟢 Buy now · 5+ years' for a scanned share, from its two calls; — when the scan predates them."""
    from stock_research import verdict
    if not r.get("long_call") and not r.get("short_call"):
        return "—"
    a = verdict.action(r.get("short_call"), r.get("long_call"))
    hold = f" · {r['long_hold']}" if r.get("long_hold") and a["action"].startswith("Buy") else ""
    return f"{COLOUR_DOT[a['colour']]} {a['action']}{hold}"


def _call_cell(call: str | None) -> str:
    """One call as a short coloured word for a table cell."""
    return {"Invest": "🟢 invest", "Invest small": "🟢 invest small", "Wait": "⚪ wait", "Don't invest": "🔴 don't invest"}.get(call, "—")


def _industry_view(scanner, rows: list[dict], key: str) -> None:
    """Industries ranked for the long run, then each one's best safe shares: strong (health 65+, at most one warning) and low debt."""
    groups = scanner.by_industry(rows)
    st.caption("Industries ranked by how many of their companies are a **Long run: Invest**, then by their typical 1-year return. "
               "**Safe** = a strong, low-debt business: health 65+, at most one warning sign, debt below its own equity "
               "(banks and lenders skip the debt test). Industries with fewer than 3 shares come last: a rough guide."
               + (" Some shares have no debt figure yet: scan again to include them." if any("debt_equity" not in r for r in rows) else ""))
    cols = st.columns(2, gap="small")
    for n, g in enumerate(groups):
        with cols[n % 2], st.container(border=True):
            st.markdown(f"#### {g['industry']}" + (" :gray[· rough guide]" if g["thin"] else ""))
            st.caption(f"{g['long_invest']:.0%} long-run Invest · {g['safe']} of {g['shares']} safe · health {health_text(g['health'])}"
                       + (f" · 1 year {g['return_1y']:+.0%}" if g["return_1y"] is not None else ""))
            if not g["top"]:
                st.markdown(":gray[no safe shares]")
            with st.container(horizontal=True):
                for r in g["top"]:
                    label = f"{_action_text(r).split(' ')[0]} {r['symbol']}" + (f" {r['return_1y']:+.0%}" if r.get("return_1y") is not None else "")
                    if st.button(label, key=f"ind_{key}_{n}_{r['symbol']}", icon=":material/content_copy:",
                                 help=f"Copy {r['symbol']} ({r['name']}) to this Mac's clipboard"):
                        st.toast(f"Copied {r['symbol']}" if copy_text(r["symbol"]) else f"Could not copy here: {r['symbol']}",
                                 icon=":material/content_copy:")


@st.cache_data(ttl=600, show_spinner=False)
def _ipo_issues(stamp: str) -> list[dict]:
    from stock_research import ipo
    return ipo.issues()


@st.cache_data(ttl=600, show_spinner=False)
def _ipo_closed(stamp: str) -> list[dict]:
    from stock_research import ipo
    try:
        return ipo.closed()
    except Exception:
        return []


@st.cache_data(ttl=600, show_spinner=False)
def _ipo_detail(symbol: str, series: str, stamp: str) -> dict | None:
    from stock_research import ipo
    try:
        return ipo.detail(symbol, series)
    except Exception:
        return None


CALL_STYLE = {"Apply": ("success", ":material/check_circle:"), "Skip": ("error", ":material/block:"), "Too": ("info", ":material/schedule:"),
              "Optional": ("warning", ":material/help:"), "Wait": ("info", ":material/schedule:"), "Not": ("info", ":material/info:")}


@st.dialog("Swing setups and paper trading", width="large")
def _swing_dialog() -> None:
    """Swing setups with full trade plans, and paper trading (swing_view.py)."""
    from stock_research import swing_view
    swing_view.render_swing()


@st.dialog("IPOs: apply or skip?", width="large")
def _ipo_dialog() -> None:
    """Open, upcoming and recently listed IPOs; for the one picked, the call (apply or skip), the likely listing-day range, the hold plan
    and the dates to watch, all from the history of past mainboard IPOs (ipo.py)."""
    from stock_research import ipo
    hist = ipo.history_rows()
    job = ipo.status()
    if len(hist) < 100 or job.get("running"):
        _ipo_build_status(len(hist), job.get("running", False))
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")[:-1]          # refetch from NSE at most every 10 minutes
    rows = _ipo_issues(stamp)
    _ipo_reading_button()
    tab = st.segmented_control("Show", ["Open now", "Closed, listing soon", "Upcoming", "Recently listed"], default="Open now", key="ipo_tab") or "Open now"
    if tab == "Recently listed":
        _ipo_recent(hist)
        return
    if tab == "Closed, listing soon":
        pick_from = _ipo_closed(stamp)
    else:
        pick_from = [r for r in rows if r["status"] == ("Open" if tab == "Open now" else "Upcoming")]
    if not pick_from:
        st.info("None right now (from NSE's IPO pages).", icon=":material/event_busy:")
        return
    if tab == "Closed, listing soon":
        st.dataframe(pd.DataFrame([{"IPO": r["company"], "Symbol": r["symbol"], "Board": r["segment"], "Closed": r["end"], "Allotment": r["allotment"],
                                    "In your demat": r["credit"], "Listing": r["listing"],
                                    "Price band": f"₹{r['low']:,.0f}–₹{r['high']:,.0f}" if r["low"] else ""} for r in pick_from]),
                     hide_index=True, width="stretch")
        st.caption("Expected dates from SEBI's T+3 timetable (allotment the next working day, listing three working days after closing); the registrar "
                   "and NSE announce the actual ones.")
    else:
        st.dataframe(pd.DataFrame([{"IPO": r["company"], "Symbol": r["symbol"], "Board": r["segment"], "Opens": r["start"], "Closes": r["end"],
                                    "Price band": f"₹{r['low']:,.0f}–₹{r['high']:,.0f}" if r["low"] else "", "Subscribed": r["times"]} for r in pick_from]),
                     hide_index=True, width="stretch", column_config={"Subscribed": st.column_config.NumberColumn(format="%.2fx")})
    pick = st.selectbox("Check one", pick_from, format_func=lambda r: f"{r['company']} ({r['segment']})", key=f"ipo_pick_{tab}")
    d = _ipo_detail(pick["symbol"], pick["series"], stamp)
    if not d:
        st.error("NSE did not return this issue's details; try again in a minute.")
        return
    d["company"] = pick["company"]
    if d["sub"].get("total") is None and pick.get("times") is not None:      # SME issues show only the total in NSE's list
        d["sub"]["total"] = pick["times"]
    ev = ipo.evidence(hist)
    v = ipo.verdict(d, ev, sme=pick["segment"] == "SME")
    kind, icon = CALL_STYLE[v["call"].split()[0].rstrip(":")]
    getattr(st, kind)(v["why"], icon=icon, title=v["call"])
    with st.container(horizontal=True):
        st.metric("Price band", f"₹{d['low']:,.0f}–₹{d['high']:,.0f}" if d.get("low") else "n/a", border=True)
        if d.get("lot") and d.get("high"):
            st.metric("Smallest application", _amt(d["lot"] * d["high"]), f"{d['lot']:,.0f} shares", delta_color="off", border=True)
        s = d["sub"]
        x2 = lambda v: f"{v:.2f}x" if v < 10 else f"{v:.1f}x"          # 0.997x must not show as 1.0x next to 'under 1x'
        st.metric("Big institutions (QIB)", "n/a" if s["qib"] is None else x2(s["qib"]),
                  (f"total {x2(s['total'])}" + (" (approx.)" if d.get("sub_approx") else "")) if s.get("total") else None,
                  delta_color="off", border=True, help="How many times the shares kept for each kind of investor were bid for. Institutions research "
                                                       "an issue before bidding, so theirs is the most telling number.")
        if d.get("ofs_share") is not None:
            st.metric("Goes to the company", f"{1 - d['ofs_share']:.0%}", f"{d['ofs_share']:.0%} to owners selling", delta_color="off", border=True)
    lst = v["listing"]
    if lst.get("n", 0) >= ipo.MIN_SAMPLE:
        st.markdown(f"**:material/trending_up: Listing day, for {lst['n']} past IPOs with {v['who']} {v['tier']} subscribed:** typically "
                    f"**{lst['median']:+.0%}** from the issue price; 1 in 10 did worse than **{lst['p10']:+.0%}**, 1 in 10 better than **{lst['p90']:+.0%}**.")
    if pick.get("listing"):
        st.markdown(f"**:material/event_available: Key dates:** allotment **{pd.Timestamp(pick['allotment']):%a %d %b}** · shares in your demat "
                    f"**{pd.Timestamp(pick['credit']):%a %d %b}** · listing **{pd.Timestamp(pick['listing']):%a %d %b}** (expected). "
                    f"Check your allotment on the registrar's site: {d.get('registrar') or 'see the offer document'}.")
    if v.get("listing_plan"):
        st.markdown("**:material/flag: On listing day, if you were allotted shares**")
        st.markdown("\n".join(f"- {p}" for p in v["listing_plan"]))
    if v["plan"]:
        st.markdown("**:material/schedule: How long to hold**")
        st.markdown("\n".join(f"- {p}" for p in v["plan"]))
    if v["dates"]:
        st.markdown("**:material/event: Dates to watch after listing**")
        st.markdown("\n".join(f"- **{pd.Timestamp(x['date']):%d %b %Y}**: {x['what']}" for x in v["dates"]))
    for f in v["flags"]:
        st.caption(f":material/warning: {f}")
    if tab in ("Open now", "Upcoming"):
        _ipo_reading_view(pick["symbol"])
    if d.get("rhp"):
        st.caption(f"[Offer document (RHP) from NSE]({d['rhp']}) · lead managers: {d.get('managers') or 'n/a'} · registrar: {d.get('registrar') or 'n/a'}")
    rc = f"; institutional demand and listing gain move together (rank correlation {v['rank_corr']:.2f})" if v.get("rank_corr") else ""
    st.caption(f"From {v['evidence_n']} past mainboard IPOs on NSE since 2016{rc}. Figures from NSE, prices from Yahoo; the history is updated when you "
               "open this window after new listings.")


def _ipo_reading_button() -> None:
    """Read IPO documents: the offer document and news of every open and upcoming IPO, read in the background, one at a time;
    a line shows progress while it runs."""
    from stock_research import ipo_reading, reading
    if st.button("Read IPO documents", icon=":material/menu_book:", key="ipo_read",
                 help="Reads each open and upcoming IPO's offer document (risk headlines, what the money is for, finances, business, "
                      "litigation) and recent news with the local model, about 5 minutes each. Keep the laptop on; you can close this window."):
        if not ipo_reading.start():
            st.warning("Already reading (shares or IPOs); start again when it finishes.", icon=":material/hourglass_top:")

    @st.fragment(run_every=5 if reading.status()["running"] else None)
    def _line() -> None:
        job = reading.status()
        if job["running"] and job["current"].startswith("IPO:"):
            st.caption(f":material/menu_book: Reading {job['current'][4:]} ({job['done'] + 1} of {job['total']}): {job.get('step') or 'starting'}")
    _line()


def _ipo_reading_view(symbol: str) -> None:
    """What the offer document and news say about this IPO, if it has been read. Shown only; not used in the call."""
    from stock_research import reading, report, report_view, rhp
    key = rhp.key(symbol)
    card = {"reading": reading.latest(key), "reading_running": reading.status().get("current") == key}
    report_view._draw(report.reading_section(card, heading="What the offer document and news say",
                                             empty="Not read yet: use Read IPO documents.", source="the offer document and headlines",
                                             what="offer document", source_none="headlines only; the offer document could not be read"))
    st.caption("Shown only; not used in the apply/skip call. RHP page numbers are the printed ones.")


def _ipo_build_status(have: int, running: bool) -> None:
    """The one-time build of the IPO history: a button, then its progress, checked every 2 seconds."""
    from stock_research import ipo

    @st.fragment(run_every=2 if running else None)
    def _line() -> None:
        job = ipo.status()
        if running and not job.get("running"):
            st.session_state["reopen_ipos"] = True
            st.rerun()
        if job.get("running"):
            frac = job["done"] / job["total"] if job.get("total") else 0.0
            st.progress(frac, text=f"Building the IPO history in the background: {job['done']} of {job['total'] or '…'} past IPOs "
                                   f"({job.get('current', '')}). NSE answers each in about 5 seconds; you can close this window.")
        else:
            st.info(f"The calls come from the history of past mainboard IPOs ({have} saved so far). Build it once (about 15-20 minutes in the "
                    "background); after that only new listings are added.", icon=":material/history:")
            if st.button("Build the IPO history", icon=":material/download:", key="ipo_build"):
                ipo.start_build()
                st.session_state["reopen_ipos"] = True
                st.rerun()
    _line()


def _ipo_recent(hist: list[dict]) -> None:
    """IPOs listed in the last 4 months: where they are now against the issue price, and the next lock-in date to watch."""
    from stock_research import ipo
    today = date.today()
    recent = sorted((r for r in hist if r.get("listing_date") and r["listing_date"] >= (today - timedelta(days=120)).isoformat()),
                    key=lambda r: r["listing_date"], reverse=True)
    if not recent:
        st.info("No mainboard IPO listed in the last 4 months is in the history yet.", icon=":material/event_busy:")
        return
    out = []
    for r in recent:
        px = market_data.load_prices(r["symbol"])
        now = float(px["close"].iloc[-1]) if len(px) else None
        listed = date.fromisoformat(r["listing_date"])
        allotted = date.fromisoformat(ipo.allotment_date({"listing_date": r["listing_date"]}))       # lock-ins run from allotment
        nxt = next((allotted + timedelta(days=n) for n in ipo.ANCHOR_DAYS if allotted + timedelta(days=n) >= today), None)
        out.append({"IPO": r["company"], "Listed": r["listing_date"], "Issue price": r.get("issue_price"), "Institutions": r.get("qib"),
                    "Listing day": r.get("list_close"), "Now vs issue": (now / r["issue_price"] - 1) if now and r.get("issue_price") else None,
                    "Next lock-in end": nxt.isoformat() if nxt else "passed"})
    st.dataframe(pd.DataFrame(out), hide_index=True, width="stretch",
                 column_config={"Issue price": st.column_config.NumberColumn(format="₹%.0f"), "Institutions": st.column_config.NumberColumn(format="%.1fx"),
                                **{k: st.column_config.NumberColumn(format="percent") for k in ("Listing day", "Now vs issue")}})
    st.caption("Holding one of these? Add it in My holdings with the issue price: it then warns you before each lock-in date and if it falls "
               "10% below the issue price. Type its symbol in the chat for the full share card.")


def _scan_status(key: str, res: dict | None, fresh: bool, running: bool) -> None:
    """One line about this index: the background scan's progress (checked every 2 seconds while it runs), or the date of the scan shown."""
    from stock_research import scanner

    @st.fragment(run_every=2 if running else None)
    def _line() -> None:
        job = scanner.status(key)
        if running and not job["running"]:                # it just finished: open the window again to show the new results
            st.session_state["reopen_discover"] = True
            st.rerun()
        if job["running"]:
            frac = job["done"] / job["total"] if job["total"] else 0.0
            st.progress(frac, text=f"Scanning {scanner.INDEXES[key]} in the background: {job['done']} of {job['total'] or '…'} checked"
                                   + (f" ({job['current']})" if job["current"] else "") + ". You can switch index or close this window.")
        elif job.get("error"):
            st.error(f"The last scan stopped: {job['error']}. Press the button to carry on where it left off.")
        elif res:
            st.caption(f":material/history: Showing the scan of **{pd.Timestamp(res['as_of']):%d %b %Y}**"
                       + (" (today)." if fresh else ". Prices and statements have moved since: scan again for today's view."))
        else:
            st.info(f"{scanner.INDEXES[key]} has not been scanned yet. The first scan downloads prices and statements for every member "
                    "(a few minutes for Nifty 100, longer for 500); it runs in the background.", icon=":material/info:")
    _line()


def horizon_label(h: str) -> str:
    """The track record's time frames: the share card's '6 months' and 'long run', and the funds' chart-engine time frames."""
    return {"3 months": "3 months", "6 months": "6 months", "long run": "Long run"}.get(h) or portfolio.HORIZONS.get(h, h)


def _my_money() -> None:
    """Your investable money and tax slab, set once: every verdict then says how much to put in."""
    from stock_research import allocation
    prof = allocation.profile()
    prof["split"] = prof.get("split") or dict(allocation.DEFAULT_SPLIT)
    label = f"My money · {portfolio.indian(prof['investable'])}" if prof["investable"] else "My money · not set"
    with st.expander(label, icon=":material/savings:"):
        with st.form("my_money", border=False):
            st.markdown("**Money for each type (₹)**")
            st.caption("What you can invest in each, after keeping about 6 months of expenses aside. Each type only ever uses its own "
                       "amount; the total is your investable money.")
            amounts, cols = {}, st.columns(2)
            for n, (t, name) in enumerate(allocation.TYPES.items()):
                amounts[t] = cols[n % 2].number_input(name[0].upper() + name[1:], min_value=0, step=1_000, key=f"money_{t}",
                                                      value=int(round((prof["investable"] or 0) * prof["split"].get(t, 0))))
            st.caption(f"Total {portfolio.indian(sum(amounts.values()))}")
            st.markdown("**Most in one share (% of your shares money)**")
            sp, limits, c3 = prof.get("share_pct") or allocation.SHARE_PCT, {}, st.columns(3)
            for col, (k, label, why) in zip(c3, (("both", "Strong case", "Invest on both the 6-month and long-run calls"),
                                                 ("one", "Medium case", "Invest on one of the two calls"),
                                                 ("small", "Weak case", "The long run says Invest small"))):
                limits[k] = col.number_input(label, min_value=1.0, max_value=100.0, step=0.5, format="%g", key=f"limit_{k}",
                                             value=float(sp[k] * 100), help=why)
            slab = _slab(st, "Interest from bonds and deposits is taxed at your slab.", key="my_slab", value=prof["slab"])
            if st.form_submit_button("Save", icon=":material/check:"):
                try:
                    allocation.save_share_limits(limits)
                    allocation.save_amounts(amounts, slab)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        sp = prof.get("share_pct") or allocation.SHARE_PCT
        st.caption(f"Each verdict then says how much to put in, from that type's own money: up to {sp['both'] * 100:g}% of it on a strong "
                   f"share, {sp['small'] * 100:g}% on a weak case, 2.5-20% on a bond by its rating, never more than 25% of the shares money "
                   "in one industry, counting what you already hold.")


@st.cache_data(ttl=900, show_spinner=False)
def _bond_list(slab: float, gsec: float | None) -> tuple[dict, str]:
    from stock_research import discover
    return discover.bonds(slab, gsec), datetime.now().strftime("%H:%M")


@st.cache_data(ttl=900, show_spinner=False)
def _etf_list() -> tuple[dict, str]:
    from stock_research import discover
    return discover.etfs(), datetime.now().strftime("%H:%M")


def _calls(df: pd.DataFrame, col: str = "Call") -> pd.DataFrame:
    """The call column coloured like the verdicts: green to buy, grey to wait, red not to."""
    tone = {"Invest": "🟢", "Buy": "🟢", "Invest small": "🟢", "Buy a small part": "🟢", "Wait": "⚪", "Not enough data": "⚪", "Don't invest": "🔴"}
    df[col] = [f"{tone.get(c, '⚪')} {c}" for c in df[col]]
    return df


def _scan_again(label: str, key: str) -> bool:
    return st.button(label, icon=":material/refresh:", key=key)


GROUP_NAME = {"broad": "Broad market", "sector": "Sector / theme", "international": "International", "gold": "Gold", "silver": "Silver",
              "debt": "Debt and liquid"}


@st.cache_data(ttl=3600, show_spinner=False)
def _sgb_list() -> dict:
    from stock_research import discover
    return discover.sgbs()


def _reits_tab(gsec: float | None) -> None:
    """REITs and InvITs in Find investments: every trust NSE lists, from the last saved scan."""
    from stock_research import discover
    st.caption("Every REIT and InvIT listed on NSE, judged on payout yield against the government bond, whether its cash covers the "
               "payout, and its debt. Reads each trust's figures, about a minute.")
    done = discover.latest_reits()                   # the last list worked out, kept in the database
    if st.button("Scan again" if done else "Work it out", key="disc_reits_go", icon=":material/refresh:" if done else ":material/calculate:"):
        bar = st.progress(0.0)
        rows = discover.reits(gsec, progress=lambda i, n, name: bar.progress(i / n, f"Reading {name}"))
        discover.save_reits(rows)
        done = discover.latest_reits()
        bar.empty()
    if done:
        stale = done["at"][:10] != date.today().isoformat()
        st.caption(f"Worked out {done['at']}" + (" · scan again for today's prices and payouts" if stale else ""))
        rows = done["rows"]
        reits = sum(r["kind"] == "REIT" for r in rows)
        st.caption(f"NSE lists {len(rows)} REITs and InvITs ({reits} REITs, {len(rows) - reits} InvITs): all {len(rows)} shown "
                   f"({sum(bool(r.get('thin')) for r in rows)} thinly traded).")
        _copyable(_calls(pd.DataFrame([{"Trust": r["name"], "Type": r["kind"],
                                         "Payout yield": f"{r['yield']:.1%}" if r["yield"] is not None else "—",
                                         "Payout of its cash": f"{r['payout_of_cash']:.0%}" if r["payout_of_cash"] is not None else "—",
                                         "Debt to assets": f"{r['debt_to_assets']:.0%}" if r["debt_to_assets"] is not None else "—",
                                         "Traded today": _amt(r["traded"]) if r.get("traded") else "—",
                                         "Call": r["call"]} for r in rows])),
                   "disc_reit", [r["symbol"] for r in rows])
        st.caption("Payout yield is the last 12 months' payouts over today's price. A trust trading under ₹1 crore a day is a Wait: you "
                   "may not get a fair price. Where Yahoo has no statements, the price and payouts come from NSE and cash cover and debt "
                   "show —: those trusts cannot get more than Invest small.")


def _schemes_tab(slab: float, gsec: float | None) -> None:
    """Government schemes in Find investments: every open savings scheme at this quarter's rates, then the Sovereign Gold Bonds
    traded on NSE (no new ones are being issued, so the exchange is the only way to buy them)."""
    from stock_research import discover
    st.caption("Government savings schemes at this quarter's rates, by what they pay after your tax. The government sets these rates "
               "each quarter, so there is nothing to scan again.")
    rows = discover.schemes(slab, gsec)
    _copyable(_calls(pd.DataFrame([{"Scheme": x["name"], "Rate": x["rate"], "After your tax": x["after_tax"],
                                     "Tax-free": "Yes" if x["tax_free"] else "", "Locked for": x["lock"], "Who can open it": x["who"],
                                     "Call": x["call"]} for x in rows])),
               "disc_scheme", [x["name"] for x in rows],
               column_config={"Rate": st.column_config.NumberColumn(format="%.2f%%"),
                              "After your tax": st.column_config.NumberColumn(format="%.2f%%")})
    st.markdown("**Sovereign Gold Bonds on NSE**")
    try:
        sg = _sgb_list()
    except Exception as exc:
        st.warning(f"The Sovereign Gold Bond list could not be read from NSE ({type(exc).__name__}). Try again in a few minutes.")
        return
    if not sg["rows"]:
        st.caption("No Sovereign Gold Bond traded on NSE in the last week.")
        return
    thin = sum(r["thin"] for r in sg["rows"])
    st.caption(f"{len(sg['rows'])} Sovereign Gold Bond{'s' if len(sg['rows']) != 1 else ''} traded on NSE on {sg['day']:%d %b %Y} "
               f"({thin} thinly traded, under ₹1 lakh: the price may be old). Each is worth 1 gram of gold at maturity and pays 2.5% a "
               "year on its issue price; tax-free if held to maturity.")
    st.dataframe(pd.DataFrame([{"Bond": r["symbol"], "Matures": r["matures"], "Price (1 gram)": r["price"],
                                "Traded (₹ lakh)": r["traded"] / 1e5, "Thin": "Yes" if r["thin"] else ""} for r in sg["rows"]]),
                 hide_index=True, width="stretch",
                 column_config={"Price (1 gram)": st.column_config.NumberColumn(format="₹%.2f"),
                                "Traded (₹ lakh)": st.column_config.NumberColumn(format="%.2f")})


def _bonds_tab(slab: float, gsec: float | None) -> None:
    """Bonds in Find investments: every A, AA and AAA bond traded on NSE today in one sortable list, with what was left out and why."""
    c = st.columns([4, 1], vertical_alignment="center")
    c[0].caption("Bonds traded on NSE today, rated A and above. Yield if held to maturity, worked out from today's price, coupon and "
                 "maturity; after your tax. Under ₹1 lakh traded today is thin (the price may be old), so it is a Wait. The full "
                 "analysis checks the rating with the agencies. Click a column to sort.")
    with c[1]:
        if _scan_again("Scan again", "disc_bonds_again"):
            _bond_list.clear()
    try:
        res, at = _bond_list(slab, gsec)
    except Exception as exc:
        st.warning(f"NSE's bond list could not be read: {type(exc).__name__}. Try again in a few minutes.")
        return
    rows, left = res["rows"], res["left_out"]
    none = sum(b.get("no_trade", False) for b in rows)
    thin = sum(b["thin"] for b in rows) - none
    why = [f"{left[k]} {t}" for k, t in (("below_a", "rated below A"), ("unrated", "unrated"), ("high_yield", "with a yield above 20%"),
                                          ("no_yield", "whose yield cannot be worked out"), ("maturing", "maturing within 3 months"),
                                          ("no_maturity", "with no maturity date"), ("no_coupon", "with no coupon")) if left.get(k)]
    st.caption(f"{len(rows)} rated A to AAA shown: {len(rows) - none - thin} traded well today, {thin} thinly, {none} not at all "
               f"(listed last, no price). Left out: {', '.join(why) or 'none'}. Read at {at}.")
    num = st.column_config.NumberColumn
    _copyable(_calls(pd.DataFrame([{"Borrower": b["name"], "Rating": b["rating"], "Matures": b["matures"],
                                     "Yield": None if b["ytm"] is None else 100 * b["ytm"],
                                     "After your tax": b["after_tax"],
                                     "Over govt bond (pts)": None if b["spread"] is None else 100 * b["spread"],
                                     "Minimum (1 bond)": b["minimum"], "Traded today (₹ lakh)": b["traded"] / 1e5, "Call": b["call"]}
                                    for b in rows])),
               "disc_bond_all", [b["symbol"] for b in rows],
               column_config={"Matures": st.column_config.DateColumn(format="MMM YYYY"), "Yield": num(format="%.2f%%"),
                              "After your tax": num(format="%.2f%%"), "Over govt bond (pts)": num(format="%+.2f"),
                              "Minimum (1 bond)": num(format="₹%.0f"), "Traded today (₹ lakh)": num(format="%.1f")})


def _etfs_tab() -> None:
    """ETFs in Find investments: every ETF NSE lists in one sortable list; thin ones are marked by their call."""
    c = st.columns([4, 1], vertical_alignment="center")
    c[0].caption("Every ETF on NSE. Under ₹1 crore traded today is thinly traded: you may not get a fair price, so its call says "
                 "don't invest. Price above its real value (NAV) by more than 3% is a Wait. Click a column to sort.")
    with c[1]:
        if _scan_again("Scan again", "disc_etfs_again"):
            _etf_list.clear()
            market_data._etf_rows.clear()
    try:
        rows, at = _etf_list()
    except Exception as exc:
        st.warning(f"NSE's ETF list could not be read: {type(exc).__name__}.")
        return
    thin = sum(e["thin"] for e in rows)
    st.caption(f"NSE lists {len(rows)} ETFs: all {len(rows)} shown ({thin} thinly traded). Read at {at}.")
    num = st.column_config.NumberColumn
    _copyable(_calls(pd.DataFrame([{"ETF": e["symbol"], "Group": GROUP_NAME.get(e["group"], e["group"]), "Tracks": e["tracks"],
                                     "Price": e["price"], "vs real value": None if e["premium"] is None else 100 * e["premium"],
                                     "1-year return": None if e["return_1y"] is None else 100 * e["return_1y"],
                                     "Traded today (₹ cr)": e["traded"] / 1e7, "Call": e["call"]} for e in rows])),
               "disc_etf_all", [e["symbol"] for e in rows],
               column_config={"Price": num(format="₹%.2f"), "vs real value": num(format="%+.1f%%"), "1-year return": num(format="%+.1f%%"),
                              "Traded today (₹ cr)": num(format="%.2f")})


def _funds_tab() -> None:
    """Mutual funds in Find investments: every ranked fund of every category in one sortable list. Saved rankings show at once;
    Scan again re-ranks all categories (about a minute each)."""
    from stock_research import discover, fund_rank
    try:
        cats = fund_rank.categories()
    except Exception:                                   # AMFI unreachable: the categories ranked before
        cats = fund_rank.saved_categories()
    if st.button("Scan again", icon=":material/refresh:", key="disc_funds_again",
                 help=f"Download every fund's NAV again and re-rank all {len(cats)} categories in the background: about a minute "
                      "each. The list below keeps showing the saved rankings meanwhile."):
        if not fund_rank.rank_all_start(cats=cats):
            st.caption("A ranking is already running.")

    @st.fragment(run_every=5 if fund_rank.rank_all_status()["running"] else None)
    def _progress() -> None:
        j = fund_rank.rank_all_status()
        if j["running"]:
            st.progress(j["done"] / j["total"] if j["total"] else 0.0,
                        text=f"Ranking every category: {j['done']} of {j['total'] or '…'} ({j['current']}). Reopen to see new rankings.")
        elif j["failed"]:
            st.caption("Could not be ranked last time: " + ", ".join(f"{c} ({e})" for c, e in j["failed"].items()) + ".")
    _progress()
    rows, missing, oldest = [], [], None
    for cat in cats:
        r = fund_rank.cached(cat)
        if not r:
            missing.append(cat)
            continue
        oldest = min(oldest or r["computed_at"], r["computed_at"])
        rows += [f | {"category": cat} for f in discover.funds(cat, rank_fn=lambda _c, r=r: r, n=None)]
    st.caption("Every Direct-Growth fund in each category, ranked on the last 3 years of daily NAVs: SIP return, steadiness, worst "
               "fall. Click a column to sort." + (f" Oldest ranking {oldest[:10]}." if oldest else ""))
    if rows:
        num = st.column_config.NumberColumn
        _copyable(_calls(pd.DataFrame([{"Fund": f["name"], "Category": f["category"], "Rank": f["rank"], "Of": f["of"],
                                         "Score": f["score"], "3-year return": None if f["return_3y"] is None else 100 * f["return_3y"],
                                         "Worst fall": None if f["worst_fall"] is None else 100 * f["worst_fall"],
                                         "Call": f["call"]} for f in rows])),
                   "disc_fund_all", [f["name"] for f in rows],
                   column_config={"Rank": num(help="Rank within its category"), "Of": num(help="Funds ranked in its category"),
                                  "Score": num(format="%.0f", help="Out of 100"), "3-year return": num(format="%.1f%%", help="A year"),
                                  "Worst fall": num(format="%.1f%%")})
    if missing:
        st.caption(f"Not ranked yet: {', '.join(missing)}. Press Scan again to rank them.")


@st.dialog("Find investments", width="large")
def _discover_dialog() -> None:
    """The best names right now in funds, ETFs, REITs/InvITs, bonds (AAA, AA and A series) and government schemes, each with the call
    a single search would give. Click a name for its full analysis; each tab can be scanned again for the latest data."""
    from stock_research import allocation, fixed_income
    slab = allocation.profile()["slab"]
    g = fixed_income.gsec_yield()
    gsec = g[0] if g else None
    st.caption((f"Worked out from live data · your tax slab {slab:g}% · 10-year government bond {gsec:.2%}" if gsec else
                f"Worked out from live data · your tax slab {slab:g}% · government bond yield not available") + f" · {CLICK_HINT}")
    t_shares, t_bonds, t_funds, t_etfs, t_reits, t_schemes = st.tabs(["Shares", "Bonds", "Mutual funds", "ETFs", "REITs & InvITs",
                                                                      "Government schemes"])
    with t_shares:
        _shares_tab()
    with t_bonds:
        _bonds_tab(slab, gsec)
    with t_funds:
        _funds_tab()
    with t_etfs:
        _etfs_tab()
    with t_reits:
        _reits_tab(gsec)
    with t_schemes:
        _schemes_tab(slab, gsec)


def _reading_tool() -> None:
    """Read news and filings: the model reads the newest filings and headlines of every share you follow, one at a time, in the
    background. Leave the laptop on; closing the app stops it, and the next run carries on where it stopped."""
    from stock_research import reading

    @st.fragment(run_every=2 if reading.status()["running"] else None)
    def _line() -> None:
        job = reading.status()
        if job["running"]:
            frac = job["done"] / job["total"] if job["total"] else 0.0
            st.progress(frac, text=f"Reading {job['current']} ({job['done']} of {job['total']} done)" + (f": {job['step']}" if job["step"] else ""))
        elif job["errors"]:
            st.caption("Could not read: " + "; ".join(job["errors"][:3]))

    running = reading.status()["running"]
    if st.button("Read news and filings", icon=":material/menu_book:", key="read_followed", width="stretch", disabled=running,
                 help="The local model reads the newest filings and headlines of the shares in My holdings, My journal and your searches. "
                      "It takes a few minutes per share; leave it running."):
        shares = reading.followed()
        if shares and reading.start(shares):
            st.rerun()
        elif not shares:
            st.caption("No shares to read yet: look one up or add it to My holdings.")
    _line()
