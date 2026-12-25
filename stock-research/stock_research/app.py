"""The Streamlit screen. Run: stock_research/run_dashboard.sh

Parts (each section below keeps its own notes):
  home: The one screen: live clock and market state (green while open), a model picker, and two sections.
"""

import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from stock_research import assistant, bond_research, config, fixed_income, llm, market_data, news, portfolio, products, research, storage


# ====================================================================================================
# home
# The one screen: live clock and market state (green while open), a model picker, and two sections.
#
#   Look up any investment : type any name (share, ETF, index, REIT, mutual fund, bond, FD, anything). The app searches the web for what it
#                            could be and lists every match with its category; you pick one and get the analysis for that kind:
#                              listed  -> prices, health bars, headlines, buyer's and seller's questions, holding history
#                              fund    -> NAV, returns over 1/3/5 years, worst fall, plan type
#                              bond    -> online context (government yield, company behind it, rating news) plus the terms you type
#                              fd      -> maturity, after tax, after inflation
#                              other   -> handed to the question section
#   Ask a question         : chat with the local model about anything in investing, or about a name looked up above
#
# The screen says plainly what the rules decide (buy, wait or avoid; how much; for how long). Run: stock_research/run_dashboard.sh
# ====================================================================================================

CATEGORY_ICON = {"scheme": ":material/account_balance:", "listed": ":material/show_chart:", "fund": ":material/pie_chart:", "bond": ":material/receipt_long:", "fd": ":material/savings:", "other": ":material/help:"}
DECISION_NOTE = ("Figures come from free public sources (Yahoo Finance, Google News, AMFI, NSE) and can be wrong or late: check the date on each "
                 "before acting.")
BUY_LABEL = {"pro": ("Looks good", "green"), "con": ("Be careful", "orange"), "neutral": ("Good to know", "gray")}
SELL_LABEL = {"pro": ("A reason to sell", "red"), "con": ("A reason to stay", "green"), "neutral": ("Good to know", "gray")}

USER_AVATAR, BOT_AVATAR = ":material/person:", ":material/insights:"

# One five-step signal scale for the whole screen: the stronger the evidence, the darker the shade; leaning evidence is pale; information
# is grey. Every shaded card also carries words ("Strong", "Mild"), so colour is never the only signal. Python decides the level.
SIGNAL = {   # level: (css code, word, badge colour, icon)
    2: ("p2", "Strong", "green", ":material/check_circle:"),
    1: ("p1", "Mild", "green", ":material/thumb_up:"),
    0: ("n0", "", "gray", ":material/info:"),
    -1: ("m1", "Mild", "orange", ":material/warning:"),
    -2: ("m2", "Strong", "red", ":material/report:"),
}
SIGNAL_CSS = """<style>
[class*="st-key-sig-p2-"] {background: rgba(4,120,87,.30); border-left: 7px solid #047857; border-radius: .75rem; padding: .7rem .9rem;}
[class*="st-key-sig-p1-"] {background: rgba(16,185,129,.10); border-left: 4px solid #6EE7B7; border-radius: .75rem; padding: .7rem .9rem;}
[class*="st-key-sig-n0-"] {border-left: 4px solid rgba(128,128,128,.35); border-radius: .75rem; padding: .7rem .9rem;}
[class*="st-key-sig-m1-"] {background: rgba(245,158,11,.11); border-left: 4px solid #FCD34D; border-radius: .75rem; padding: .7rem .9rem;}
[class*="st-key-sig-m2-"] {background: rgba(185,28,28,.24); border-left: 7px solid #B91C1C; border-radius: .75rem; padding: .7rem .9rem;}
</style>"""


# ---------------------------------------------------------------- clock, market state, theme

def _market_tint(state: str) -> str:
    colour = {"open": "46,160,67", "pre-open": "245,166,35"}.get(state)
    if not colour:
        return ""
    return (f"<style>.stApp{{background-image:linear-gradient(180deg,rgba({colour},.18) 0,rgba({colour},0) 420px);}}</style>")


@st.fragment(run_every=30)
def market_status() -> None:
    """One line: the time in India, whether the market is open, and the next trading holiday. The page takes a green tint while the
    market is open, amber in pre-open, plain when closed."""
    m = market_data.status()
    if tint := _market_tint(m["state"]):
        st.html(tint)
    word = {"open": ":green[Market open]", "pre-open": ":orange[Pre-open]"}.get(m["state"], ":blue[Market closed]")
    nxt = market_data.upcoming_holidays(m["now"].date(), limit=1)
    md = _mood(str(m["now"].date()))
    mood = (f" · mood :{MOOD_COLOUR[md['mood']]}[{md['mood']}]" if md else "")
    st.caption(f"**{m['now']:%H:%M} IST** · {word}{mood}" + (f" · next holiday {nxt[0][0][:10]} ({nxt[0][1]})" if nxt else ""),
               help=m["text"] + " Trading hours: 09:15 to 15:30, Monday to Friday."
                    + (f" Market mood: {md['mood']} ({md['points']} points: trend, {md['falls']} days of 1%+ falls in 25 sessions, "
                       f"India VIX {md['vix']:.1f}). It sets how fast a plan's equity part goes in." if md else ""))


MOOD_COLOUR = {"calm": "green", "nervous": "orange", "fearful": "red"}


@st.cache_data(ttl=3600, show_spinner=False)
def _mood(today: str) -> dict | None:
    """The market mood (market_mood.py), worked out at most once an hour."""
    from stock_research import market_mood
    try:
        return market_mood.mood()
    except Exception:
        return None


from stock_research.card_view import (  # noqa: F401  the share card lives in card_view.py
    CHECK_ABOUT, DECISION_NOTE, GROUP_WORD, HORIZON_PICK, NUMS, OFFICIAL_ICON, PLAIN_METRIC, PLAIN_REASON, RISK_HINT, RISK_LABEL, SIGNAL, TONE_ICON, VERDICT, _ago, _amt, _at_a_glance, _before_you_decide, _call_box, _card_bars, _checklist_block, _first_sentence, _giving_back, _health_block, _horizons, _invest_block, _live_prices, _money, _news_and_filings, _news_block, _news_mood, _note_decision, _official_block, _official_counts, _official_summary, _plain, _price_block, _price_head, _quote, _sig_box, _simple_verdict, _sizing_form, _value_block, _verdict_box, clean_headline, dur, next_step, plain_reasons, render_card)

# ---------------------------------------------------------------- the lookup conversation
# Every query is one "turn" kept in st.session_state["turns"], shown as a user bubble and an answer bubble, oldest first, so the
# page scrolls like a chat. Each turn keeps its own matches, pick and results, and every widget key carries the turn id, so
# the forms of earlier answers still work.

def _turns() -> list[dict]:
    return st.session_state.setdefault(st.session_state.get("_store", "turns"), [])


def _new_id() -> int:
    """Turn ids are unique across the current chat and every reopened history tab, so widget keys never clash."""
    return st.session_state.get("_id_base", 0) + len(_turns())


def _find_turn(tid: int) -> dict:
    for name in [k for k in st.session_state if k == "turns" or str(k).startswith("hist_turns_")]:
        for t in st.session_state[name]:
            if t["id"] == tid:
                return t
    raise KeyError(tid)


def _choose(tid: int, match: dict) -> None:
    t = _find_turn(tid)
    t["pending"], t["picked"] = match, match


def _lookup(text: str, found: dict | None = None, question: str = "", only: tuple[str, ...] | None = None) -> dict:
    """An investment turn. `found` comes from the router's investment agent; `question` is set when the message also asked something
    about this investment, which is then answered as soon as its analysis is ready."""
    t = {"id": _new_id(), "kind": "investment", "text": question or text, "name": text, "question": question,
         "notice": "", "errors": [], "choices": [], "picked": None, "pending": None, "view": None}
    _turns().append(t)
    if found is None:
        try:
            found = products.find(text)
        except ValueError as exc:
            found = {"matches": [], "errors": [], "notice": str(exc)}
    t["notice"], t["errors"], matches = found.get("notice", ""), found["errors"], found["matches"]
    if only:                                                  # the type picked in the dropdown: only that kind of match
        matches = [m for m in matches if m["category"] in only]
        if not matches and not t["notice"]:
            hint, digits = "", " Yahoo Finance cannot look up BSE scrip codes, so type the name instead." if text.strip().isdigit() else ""
            if "listed" in only:
                try:
                    close = market_data.suggest(text)
                except Exception:
                    close = []
                hint = f" Did you mean {' or '.join(close)}? Type it again." if close else ""
            what = {"listed": "listed on NSE or BSE", "fund": "among mutual funds", "scheme": "among government schemes"}.get(only[0], "")
            t["notice"] = f"Nothing {what} matched “{text}”.{hint}{digits} Check the spelling, or pick another type above."
    online = [m for m in matches if m["category"] in ("scheme", "listed", "fund")]
    t["choices"] = matches
    _log("lookup", text, "\n".join(f"{m['label']} · {m['detail']}" for m in matches), notice=t["notice"], errors=t["errors"], matches=len(matches))
    if online and online[0]["category"] == "listed" and online[0]["payload"]["symbol"].upper() == text.strip().upper():
        _choose(t["id"], online[0])                                         # an exact ticker needs no question
    elif online and question:
        _choose(t["id"], online[0])                                         # a question about a name: take the closest match and say so
        t["auto_picked"] = True
    elif not online and matches:
        digits = " Yahoo Finance cannot look up BSE scrip codes, so type the name instead." if text.strip().isdigit() else ""
        try:
            close = market_data.suggest(text)
        except Exception:
            close = []
        hint = f" Did you mean {' or '.join(close)}? Type it again." if close else ""
        t["notice"] = f"Nothing listed on NSE or BSE and no mutual fund matched “{text}”.{hint}{digits} If it is a bond, an FD or something else, pick that below."
    return t


def _open(t: dict, match: dict) -> None:
    """Run the analysis that fits the category the person picked, and store it on the turn."""
    cat, p = match["category"], match["payload"]
    if cat == "listed":
        if card := _run(p, t):
            t.update(view="listed", symbol=card["symbol"])
            _log("analysis", t["text"], "\n".join(research.card_lines(card)), picked=match["label"], category=cat, symbol=card["symbol"])
    elif cat == "fund":
        with st.spinner(f"Loading the NAV history of {p['name']}..."):
            try:
                st.session_state.setdefault("funds", {})[p["code"]] = products.analyse_fund(p["code"])
            except Exception as exc:
                t["error"] = f"Could not load this fund: {type(exc).__name__}: {str(exc)[:100]}"
                return
        t.update(view="fund", fund=p["code"])
        _log("analysis", t["text"], "\n".join(st.session_state["funds"][p["code"]]["notes"]), picked=p["name"], category=cat, code=p["code"])
        st.session_state["current"] = None
    elif cat == "scheme":
        t.update(view="scheme", scheme=p["key"])
    else:
        t.update(view=cat, typed=p["text"])


def _run(cand: dict, t: dict) -> dict | None:
    with st.status(f"Analysing {cand['name']}...", expanded=True) as status:
        try:
            card = research.analyse_listed(cand["symbol"], cand["name"], cand["kind"],
                                    progress=lambda r: st.write(f"{':green[✓]' if r['ok'] else ':red[✗]'} **{r['step'].capitalize()}**: {r['detail']} ({dur(r['seconds'])})"))
        except Exception as exc:
            status.update(label="Could not analyse this", state="error")
            t["error"] = f"Could not analyse this: {type(exc).__name__}: {exc}"         # kept on the turn, so it survives the redraw
            return None
        st.write(":green[✓] **Working out the numbers**: health, price facts, both paths, holding history")
        status.update(label=f"Done: {cand['name']}", state="complete", expanded=False)
    st.session_state.setdefault("cards", {})[card["symbol"]] = card
    st.session_state["current"] = card["symbol"]
    return card


def _listed_view(t: dict) -> None:
    if card := st.session_state.get("cards", {}).get(t.get("symbol")):
        render_card(card, t["id"])


# The new tax regime (the default from FY 2025-26). Old-regime slabs (0, 5, 20, 30%) are all in this list too.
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


def _fund_view(t: dict) -> None:
    f = st.session_state.get("funds", {}).get(t.get("fund"))
    if not f:
        return
    from stock_research import allocation, verdict
    example = config.MODEL_CAPITAL
    st.subheader(f["name"])
    v = verdict.fund_decide(f)
    size = allocation.size_fund(f["code"], (f.get("rank") or {}).get("category", ""), v["call"], allocation.profile())
    _simple_verdict(v, size)
    _note_decision("fund", str(f["code"]), f["name"], f.get("nav"), v["call"], v["hold"], key=f"f{t['id']}")
    if not any(n.startswith("Verdict (Python rules)") for n in f["notes"]):     # the written answer says the same
        f["notes"] = [f"Verdict (Python rules): {v['call']}" + (f", hold {v['hold']}" if v["hold"] else "") + ".",
                      f"How much (Python rules): {size['line']}."] + [f"Verdict reason: {r}" for r in v["reasons"]] + f["notes"]
    st.caption(f"{f['house']} · {f['category']} · NAV history since {f['since']}")
    rets = {k: v for k, v in f["returns"].items() if v is not None}
    longest = list(rets)[-1] if rets else None
    with st.container(horizontal=True):
        st.metric("Latest NAV", _money(f["nav"]), f"on {f['as_of']}", delta_color="off", border=True,
                  help="The price of one unit. A fund's NAV is set once a day by AMFI.")
        st.metric(f"Yearly return, last {longest}" if longest else "Yearly return", f"{rets[longest]:.1%}" if longest else "too new",
                  "after fees, not a promise", delta_color="off", border=True)
        st.metric("Worst fall so far", f"{f['worst_fall']:.0%}", "from a high, in its history", delta_color="off", border=True)
        st.metric("Plan type", ("Direct" if f["direct"] else "Regular") + " · " + ("Growth" if f["growth"] else "Payout"),
                  "lower fee" if f["direct"] else "higher fee", delta_color="off" if f["direct"] else "inverse", border=True)
        if (rk := f.get("rank")) and rk.get("rank"):
            st.metric(f"Rank in {rk['category']}", f"#{rk['rank']} of {rk['count']}", f"score {rk['score']:.0f}/100", delta_color="off", border=True,
                      help="Among Direct-Growth funds with 3+ years of history in its AMFI category. Score: 3-year SIP return 35%, Sortino "
                           "(return per unit of downside swing) 25%, worst fall in 5 years 20%, how often it beat the category's middle fund 20%.")
    if (rk := f.get("rank")) and rk.get("best"):
        _rank_block(rk, f["code"], t["id"])

    best = f"{rets[longest]:.1%} a year over {longest}" if longest else "too new to say"
    with st.expander(f"① How it has done · {best}", icon=":material/trending_up:", key=f"fund_bar1_{t['id']}"):
        st.caption(f"Yearly growth of the price per unit, after the fund's own fees, and what {_amt(example)} put in back then would be worth today.")
        with st.container(horizontal=True):
            for period, r in f["returns"].items():
                years = int(period.split()[0])
                st.metric(f"Last {period}", "too new" if r is None else f"{r:.1%} a year",
                          None if r is None else f"{_amt(example)} → {_amt(example * (1 + r) ** years)}", delta_color="off", border=True,
                          help="Average yearly growth over that time. Past returns do not promise future ones.")
    fall = "hardly any fall so far" if f["worst_fall"] > -0.005 else f"fell {-f['worst_fall']:.0%} at its worst"
    with st.expander(f"② The rough patches · {fall}", icon=":material/trending_down:", key=f"fund_bar2_{t['id']}"):
        st.caption("How far it has fallen before. A fall like this can happen again.")
        st.progress(min(1.0, -f["worst_fall"]), text=f"At its worst it fell {-f['worst_fall']:.0%} from a high: {_money(example)} would have dropped to about "
                                                        f"{_amt(example * (1 + f['worst_fall']))} for a while.")
    flags = sum([not f["direct"], not f["growth"]])
    with st.expander("③ Good to know · " + ("all good" if not flags else f"{flags} thing{'s' if flags > 1 else ''} to be careful about"),
                     icon=":material/checklist:", key=f"fund_bar3_{t['id']}"):
        st.markdown((":green-badge[Good] Direct plan: lower yearly fee" if f["direct"] else
                     ":orange-badge[Be careful] Regular plan: the fee includes a distributor commission. The Direct plan of the same fund costs less each year"))
        st.markdown((":green-badge[Good] Growth option: gains stay invested" if f["growth"] else
                     ":orange-badge[Be careful] Payout (IDCW) option: payouts are taxed at your slab and are not extra returns"))
    if o := f.get("official_nav"):
        st.caption(f":material/verified: Official NAV from AMFI: **₹{o['nav']:.4f}** on {o['date']}. History from mfapi.in, which republishes AMFI's data. " + DECISION_NOTE)
    else:
        st.caption("NAVs from AMFI via mfapi.in. " + DECISION_NOTE)


def _rank_block(rk: dict, code: int, key) -> None:
    """The top 5 of the fund's category, with this fund marked: the 'is there a better one?' answer."""
    from stock_research import fund_rank
    rows = fund_rank.rank_category(rk["category"])["rows"]
    best = rows[0]
    label = ("it is the best in its category" if best["code"] == code else f"best is {best['name']}")
    with st.expander(f"⓪ Compared with its category · {label}", icon=":material/leaderboard:", key=f"fund_rank_{key}"):
        show = rows[:5] + [r for r in rows[5:] if r["code"] == code]
        st.dataframe(pd.DataFrame([{"Rank": r["rank"], "Fund": ("▶ " if r["code"] == code else "") + r["name"], "Score": r["score"],
                                    "3-yr SIP return": r["sip_xirr"], "3-yr return": r["cagr3"], "Worst fall (5 yrs)": r["max_drawdown"],
                                    "Beat the median": r["consistency"]} for r in show]),
                     hide_index=True, width="stretch",
                     column_config={"Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
                                    **{c: st.column_config.NumberColumn(format="percent") for c in
                                       ("3-yr SIP return", "3-yr return", "Worst fall (5 yrs)", "Beat the median")}})
        st.caption(f"{rk['count']} Direct-Growth funds with 3+ years of NAVs in {rk['category']}, from AMFI's list; NAVs refreshed weekly.")


def _scheme_view(t: dict) -> None:
    from stock_research import allocation, verdict
    i, s = t["id"], fixed_income.SCHEMES[t["scheme"]]
    st.subheader(s.name)
    prof = allocation.profile()
    try:
        g = fixed_income.gsec_yield()
    except Exception:
        g = None
    v = verdict.scheme_decide(s, prof["slab"], g[0] if g else None)
    _simple_verdict(v, allocation.size_scheme(s, v["call"], prof))
    _note_decision("scheme", s.key, s.name, None, v["call"], v["hold"], key=f"s{i}")
    st.caption(f"{s.rate}% a year · {s.years:g} years · rates for {fixed_income.RATES_AS_OF}. The government resets them every quarter: check indiapost.gov.in.")
    with st.form(f"scheme_form_{i}", border=True):
        c = st.columns(2)
        amount = c[0].number_input(fixed_income.AMOUNT_LABEL[s.how], min_value=0.0, value=min(fixed_income.DEFAULT_AMOUNT[s.how], s.max_amount or 1e12), format="%.0f",
                                   step=1000.0, key=f"scheme_amount_{i}")
        tax = _slab(c[1], "Interest from this scheme is tax-free." if s.tax_free else "Interest is added to your income and taxed at your slab.",
                    key=f"scheme_tax_{i}", disabled=s.tax_free)
        if st.form_submit_button("Work it out", icon=":material/calculate:", type="primary"):
            try:
                t["scheme_result"] = fixed_income.analyse_scheme(s.key, amount, tax)
                _log("analysis", t["text"], "\n".join(t["scheme_result"]["notes"]), picked=s.name, category="scheme", inputs={"amount": amount, "slab": tax})
            except ValueError as exc:
                st.error(str(exc))
    o = t.get("scheme_result")
    if o:
        cols = st.columns(4)
        cols[0].metric("You put in", _amt(o["invested"]), border=True)
        if o["periodic"]:
            cols[1].metric(f"Paid to you every {o['every']}", _amt(o["periodic"]), border=True, help="Before tax. The deposit itself comes back at the end.")
        else:
            cols[1].metric("Interest earned", _amt(o["interest"]), border=True, help="Added to the account and paid at the end.")
        cols[2].metric("Tax on the interest", _amt(o["tax"]), border=True)
        cols[3].metric("Back to you at the end", _amt(o["maturity"]), border=True,
                       help="Only the deposit: the interest was already paid out along the way." if o["periodic"] else "Deposit plus interest, before tax.")
        st.caption(f"Total interest over {s.years:g} years: {_amt(o['interest'])} before tax, {_amt(o['after_tax_interest'])} after.")
    for f in (o or fixed_income.analyse_scheme(s.key, max(s.min_amount, 1), 30))["facts"]:
        st.markdown(f"- {f}")
    st.caption(DECISION_NOTE)




def _ask_instead(text: str) -> None:
    st.session_state["pending_question"] = f"What is “{text}” as an investment? Explain how it works, its risks, costs and tax in India."


def _other_view(t: dict) -> None:
    st.info(f"“{t.get('typed', '')}” has no free price feed this app can read. The local model can explain what it is, its risks, costs and tax.", icon=":material/help:")
    st.button("Ask the model about it", icon=":material/forum:", on_click=_ask_instead, args=(t.get("typed", ""),), type="primary", key=f"ask_other_{t['id']}")


VIEWS = {"scheme": _scheme_view, "listed": _listed_view, "fund": _fund_view, "other": _other_view}


def _answer(t: dict, model: str) -> None:
    """Everything below one message. A question turn shows its answer; an investment turn shows the matches (until one is picked), that
    pick's analysis, and, if the message also asked a question, the answer about it once the analysis is ready."""
    if t["kind"] == "bond_research":
        _bond_research_view(t, model)
        return
    if t["notice"]:
        st.warning(t["notice"], icon=":material/search_off:")
    for err in t["errors"]:
        st.caption(f":red[✗] Could not search {err}")
    if t["choices"] and not t["picked"]:
        st.markdown("**What is it? Pick the one you mean**")
        for n, m in enumerate(t["choices"]):
            st.button(f"**{m['label']}** · {m['detail']}", key=f"choice_{t['id']}_{n}", on_click=_choose, args=(t["id"], m), icon=CATEGORY_ICON[m["category"]])
    elif t["picked"]:
        how = " · the closest match to what you typed; type the exact name if it is not the one" if t.get("auto_picked") else ""
        st.caption(f"{CATEGORY_ICON[t['picked']['category']]} {t['picked']['label']} · {t['picked']['detail']}{how}")
    if match := t.pop("pending", None):
        _open(t, match)
    if t.get("error"):
        st.error(t["error"])
    if t["view"]:
        VIEWS[t["view"]](t)
    if t.get("question"):
        subject = _subject_of(t)
        if subject:
            st.markdown(f"##### :material/forum: Your question: “{t['question']}”")
            _question_answer(t, model, subject)


def _subject_of(t: dict) -> dict | None:
    """The fact sheet subject for an investment turn, once its analysis exists."""
    if t.get("kind") == "bond_research" and t.get("result"):
        return bond_research.subject(t["result"], t["text"])
    if t.get("kind") != "investment":
        return None
    if t.get("view") == "listed" and (c := st.session_state.get("cards", {}).get(t.get("symbol"))):
        return {"symbol": c["symbol"], "name": c["name"], "sector": c["sector"], "kind": c["kind"], "notes": research.card_lines(c)}
    if t.get("view") == "fund" and (f := st.session_state.get("funds", {}).get(t.get("fund"))):
        return {"symbol": None, "name": f["name"], "sector": f"Mutual fund, {f['category']}", "kind": assistant.kind_of_fund(f["category"]), "notes": f["notes"]}
    if t.get("view") == "scheme":
        s = fixed_income.SCHEMES[t["scheme"]]
        sr = t.get("scheme_result") or fixed_income.analyse_scheme(s.key, min(fixed_income.DEFAULT_AMOUNT[s.how], s.max_amount or 1e12), 30.0)
        return {"symbol": None, "name": s.name, "sector": "Government small-savings scheme", "kind": "scheme", "amount": sr["amount"],
                "slab": sr.get("slab", 30.0), "notes": sr["notes"]}
    return None




def _history_for_model(before: int) -> list[dict]:
    out = []
    for t in [t for t in _turns() if t["id"] < before]:
        if t.get("answer"):
            out += [{"role": "user", "content": t.get("question") or t["text"]}, {"role": "assistant", "content": t["answer"]}]
    return out


def _cite(text: str) -> str:
    """[F3] and [F2, F5] become small grey footnote numbers (³, ²˒⁵), so the fact ids read as references, not clutter."""
    sup = str.maketrans("0123456789,", "⁰¹²³⁴⁵⁶⁷⁸⁹˒")
    return re.sub(r"\s*\[(F\d+(?:\s*,\s*F\d+)*)\]",
                  lambda m: " :gray[" + m.group(1).replace("F", "").replace(" ", "").translate(sup) + "]", text)


def split_sections(answer: str) -> list[tuple[str, str]]:
    """The model's answer, cut at its bold section headings ('**In short:**'). Text before the first heading has the title ''."""
    parts = re.split(r"\*\*(Bottom line|In short|Key numbers|Watch out|Who it suits|Not covered(?: here)?):\*\*", answer, flags=re.I)   # only real headings
    out = [("", parts[0].strip())] if parts[0].strip() else []
    out += [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]
    return out


BUY_WORDS = re.compile(r"good time to buy|okay to buy|keep holding|keeps the most|good day to trade|okay day to trade", re.I)
AVOID_WORDS = re.compile(r"don't buy now|better not to buy|sell some|think about selling|poor day to trade|bad day to trade", re.I)


def render_answer(answer: str) -> None:
    """Short and clear: the bottom line in a highlighted box (green when the decision favours buying or holding, amber when it says avoid
    or sell, blue otherwise), then the key numbers and what to watch out for side by side, then one quiet line on what is not covered."""
    sections = split_sections(answer)
    if [t for t, _ in sections] == ["", "Who it suits"]:            # a plain general answer that ends with its "who it suits" line
        st.markdown(_cite(sections[0][1]))
        st.info(_cite(sections[1][1]), icon=":material/person_check:", title="Who it suits")
        return
    if not any(title for title, _ in sections):
        st.markdown(_cite(answer))
        return
    body = {title.lower(): text for title, text in sections}
    for title, text in sections:
        if not title:
            st.markdown(_cite(text))
    if bottom := body.get("bottom line") or body.get("in short"):
        box = st.warning if AVOID_WORDS.search(bottom) else st.success if BUY_WORDS.search(bottom) else st.info
        box(_cite(bottom), icon=":material/flag:", title="The answer")
    known = {"bottom line", "in short", "key numbers", "watch out", "not covered", "not covered here", "who it suits"}
    left, right = st.columns([3, 2])
    if key := body.get("key numbers"):
        with left.container(border=True, height="stretch"):
            st.markdown("**:material/query_stats: The numbers that matter**")
            st.markdown(_cite(key))
    if watch := body.get("watch out"):
        with right, _sig_box(-1):
            st.markdown("**:material/warning: Be careful about**")
            st.markdown(_cite(watch))
    for title, text in sections:                         # any other heading the model added still shows, in plain form
        if title and title.lower() not in known:
            st.markdown(f"**{title}:** {_cite(text)}")
    if suits := body.get("who it suits"):
        st.info(_cite(suits), icon=":material/person_check:", title="Who it suits")
    if missing := body.get("not covered") or body.get("not covered here"):
        st.caption(f":material/help: **Not covered here:** {_cite(missing)}")


def _show_steps(t: dict) -> None:
    """The agent's work, replayed as a collapsed step timeline: routing, tools, fact sheet, self-check."""
    steps = t.get("steps")
    if not steps:
        return
    with st.status(f"How this was worked out · {dur(t.get('seconds', 0))}", type="compact", state="complete"):
        for label, detail in steps:
            with st.status(label, type="step", state="complete"):
                st.markdown(detail)


def _answer_footer(t: dict, subject: dict | None) -> None:
    """One quiet line under an answer: what it was about, that it is done, and whether every number checked out; the steps fold away."""
    about = f"About {subject['name']}" if subject else ""
    if t.get("unsupported"):
        st.warning("These numbers in the answer are not in the facts Python worked out, so treat them with care: " + ", ".join(t["unsupported"][:8]),
                   icon=":material/fact_check:")
    check = ":orange[:material/build: rewritten once after a self-check]" if t.get("revised") else \
            ("" if t.get("unsupported") else ":green[:material/fact_check: every number checked]")
    done = f":gray[:material/history:] Saved answer from {t['reused']} (nothing new since)" if t.get("reused") else \
        f":green[:material/task_alt:] Done in {dur(t.get('seconds', 0))}"
    st.caption(" · ".join(x for x in [done, about, check,
                                       "small numbers point to the facts used" if t.get("answer") and "[F" in t["answer"] else ""] if x))
    _show_steps(t)


def _question_answer(t: dict, model: str, subject: dict | None = None) -> None:
    """Show the stored answer, or write it now the first time. The question agent: Python's fact sheet, the model writes it up, and the
    self-checking loop: Python checks the draft (numbers, sections, fact ids) and, if anything is wrong, sends the model
    its own draft plus the list of problems for one rewrite. The better of the two is kept."""
    subject = subject if subject is not None else t.get("subject")
    if t.get("answer") is not None:
        if t["answer"]:
            render_answer(t["answer"])
        else:
            st.error(f"The model could not answer: {t['error']}" if t.get("error") else "No answer")
        _answer_footer(t, subject)
        return
    if not model:
        st.info("Start the local model above to get a written answer. The numbers above do not need it.")
        return
    question = t.get("question") or t["text"]
    symbol = subject["symbol"] if subject else None
    if "job" not in t and (saved := st.session_state.get(f"saved_{st.session_state.get('_store')}")) and saved.get("fact_sheet") and not saved.get("used"):
        saved["used"] = True
        same_facts = assistant.build_context(question, symbol, subject) == saved["fact_sheet"]
        if same_facts and saved.get("version") == assistant.PROMPT_VERSION:
            t.update(answer=saved["answer"], checks=["", ""], unsupported=[], seconds=saved.get("seconds", 0), reused=saved["ts"],
                     steps=[("Checked for new data", f"nothing new since {saved['ts']}: showing the answer saved then")])
            st.rerun()
        why = (f"new data since {saved['ts']}" if not same_facts else "the app answers better than when this was first asked")
        t["steps_before"] = t.get("steps_before", []) + [("Checked for new data", f"{why}: the answer was written again")]
    if "job" not in t:
        job = t["job"] = {"text": "", "stage": "writing", "done": False, "t0": time.time()}
        args = (job, _history_for_model(t["id"]), question, symbol, model, subject, [] if subject is None else subject.get("required"))
        if config.BACKGROUND_ANSWERS:
            threading.Thread(target=_write_answer, args=args, daemon=True).start()
        else:
            _write_answer(*args)
    _await_answer(t, model, subject, question)


def _write_answer(job: dict, history: list, question: str, symbol, model: str, subject, required) -> None:
    """Runs in a background thread: no Streamlit calls here, only plain Python writing into `job`, which the screen polls."""
    try:
        for piece in assistant.reply(history, question, symbol, model, subject=subject):
            job["text"] += piece
        draft, context = job["text"], assistant.last_context
        problem = assistant.check_answer(draft, context, required, assistant.max_words(question))
        answer, checks = draft, [problem, ""]
        if problem:
            job.update(stage=f"Self-check found “{problem}”, fixing it", text="")
            for piece in assistant.revise(history, question, draft, problem, symbol, model, subject=subject):
                job["text"] += piece
            revised = job["text"]
            checks[1] = assistant.check_answer(revised, context, required, assistant.max_words(question))
            if not checks[1] or len(assistant.unsupported_numbers(revised, context)) <= len(assistant.unsupported_numbers(draft, context)):
                answer = revised
            job["revised"] = True
        job.update(answer=answer, checks=checks, draft=draft, context=context)
    except Exception as exc:
        job["error"] = f"{type(exc).__name__}: {exc}"
    job["seconds"] = round(time.time() - job["t0"], 1)
    job["done"] = True


def _await_answer(t: dict, model: str, subject: dict | None, question: str) -> None:
    """Polls the background job twice a second inside a fragment, so the rest of the chat stays usable while the model writes."""
    @st.fragment(run_every=0.5)
    def _watch() -> None:
        job = t.get("job")
        if job and job["done"]:
            _finish_answer(t, model, subject, question)
            st.rerun(scope="app")
        if not job:
            return
        stage = "Writing the answer" if job["stage"] == "writing" else job["stage"]
        st.caption(f":material/hourglass_top: {stage}... {time.time() - job['t0']:.0f}s")
        if job["text"]:
            st.markdown(job["text"] + " :primary[▍]")
    _watch()


def _finish_answer(t: dict, model: str, subject: dict | None, question: str) -> None:
    job = t.pop("job")
    about = subject["name"] if subject else "nothing in particular"
    if job.get("error"):
        t.update(answer="", error=job["error"], seconds=job["seconds"])
        _log("ask", question, "", model=model, about=about, error=job["error"], seconds=job["seconds"])
        return
    answer, checks, context = job["answer"], job["checks"], job["context"]
    t.update(answer=answer, checks=checks, unsupported=assistant.unsupported_numbers(answer, context), seconds=job["seconds"], revised=job.get("revised", False),
             context=context)
    steps = [("Type", t["route"].replace(":material/category: ", ""))] if t.get("route") else []
    steps.append(("Prepared the fact sheet", f"{len(re.findall(r'^\[F\d+\]', context, re.M))} numbered facts worked out by Python"
                  + (f" about **{subject['name']}**" if subject else " (the comparison map of investment types)")))
    steps.append(("Wrote the answer", f"{model}, no hidden reasoning, temperature 0.1"))
    steps.append(("Checked it with Python", "passed" if not checks[0] else f"found: {checks[0]}"))
    if t.get("revised"):
        steps.append(("Rewrote it once", "passed" if not checks[1] else f"still: {checks[1]}"))
    t["steps"] = t.get("steps_before", []) + steps
    _log("ask", question, answer, model=model, about=about, intent=t.get("intent", ""), seconds=job["seconds"],
         unsupported_numbers=t["unsupported"], self_check=checks, first_draft=job["draft"] if t.get("revised") else "", fact_sheet=context,
         prompt_version=assistant.PROMPT_VERSION)


def _clear_turns(store: str = "turns") -> None:
    st.session_state[store] = []


# What the dropdown offers: label, an example for the box, and the categories a typed name is looked up in.
INVEST_TYPES = {"share": ("Share, ETF or REIT", "ITC, Nifty BeES, Embassy Office Parks REIT"),
                "fund": ("Mutual fund", "Parag Parikh Flexi Cap"),
                "bond": ("Bond, NCD or G-Sec", "Navi Finserv NCD May 2028"),
                "scheme": ("Government scheme (PPF, NSC, MIS, SCSS…)", "Post Office Monthly Income Scheme")}
TYPE_CATEGORY = {"share": ("listed",), "fund": ("fund",), "scheme": ("scheme",)}


def _queue_prompt() -> None:
    st.session_state["pending_question"] = st.session_state.get("chat_input")
    if st.session_state.get("open_history"):                    # a typed message goes to the current chat: show that tab
        st.session_state["tab_focus"] = CURRENT_TAB
        st.session_state["tab_nonce"] = st.session_state.get("tab_nonce", 0) + 1


def _prompt() -> str | None:
    """The chat box, placed at the top of the page (not pinned to the bottom), so the page never scrolls by itself: Streamlit only
    sticks the view to the end when the chat box is pinned there. Newest answers appear right under it. While a message is being
    worked on, the box is replaced by a note."""
    prompt = st.session_state.pop("pending_question", None)
    with st.container(key="ask-bar"):
        if not prompt and not any("job" in t for t in _turns()):
            c = st.columns([1, 3], vertical_alignment="bottom")
            kind = c[0].selectbox("What is it?", list(INVEST_TYPES), format_func=lambda k: INVEST_TYPES[k][0], key="inv_type",
                                  help="Pick the type first: the app then runs that type's own analysis on what you type.")
            with c[1]:
                st.chat_input(f"e.g. {INVEST_TYPES[kind][1]}", key="chat_input", on_submit=_queue_prompt)
        else:
            st.caption(":material/hourglass_top: Working on your message… the box comes back when it is done.")
    return prompt


def _conversation(model: str, prompt: str | None) -> None:
    """One chat for everything: the router decides, per message, whether the investment agent or the question agent handles it.
    Everything is drawn inside one replaceable slot, so a new message instantly clears what was there (e.g. the welcome cards)
    instead of leaving it greyed out but still clickable while the message is worked on."""
    with st.empty().container():
        _conversation_body(model, prompt)


def _conversation_body(model: str, prompt: str | None) -> None:
    turns = _turns()
    earlier = list(turns)                                     # shown newest first, under the message being worked on now
    if not turns and not prompt and st.session_state.get("open_history") and st.session_state.get("_store", "turns") == "turns":
        st.caption(":material/chat: A new chat: type in the box above. Reopened history is in the tabs above.")
    elif turns:
        st.button("Clear the conversation", icon=":material/delete:", on_click=_clear_turns, args=(st.session_state.get("_store", "turns"),),
                  key=f"clear_{st.session_state.get('_store', 'turns')}")
    if prompt:
        _new_message(prompt, model, turns)
    for t in reversed(earlier):
        with st.chat_message("user", avatar=USER_AVATAR):
            st.markdown(t["text"])
        with st.chat_message("assistant", avatar=BOT_AVATAR):
            _answer(t, model)
    if prompt and not any("job" in t for t in _turns()):
        st.rerun()                                            # done: redraw with the chat box back


def _new_message(prompt: str, model: str, turns: list[dict]) -> None:
    """The type picked in the dropdown decides which pipeline runs; nothing is guessed from the words."""
    kind = st.session_state.pop("type_override", None) or st.session_state.get("inv_type") or "share"
    kind = kind if kind in INVEST_TYPES else "share"          # an old history entry of a removed type opens as a share lookup
    st.session_state["_turn_type"] = kind                    # saved with the history entry, so reopening it runs the same type
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(prompt)
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        _warm_now(model)                                      # load the answer model while the data is fetched
        if kind == "bond":
            t = {"id": _new_id(), "kind": "bond_research", "text": prompt}
            turns.append(t)
        else:
            t = _lookup(prompt, only=TYPE_CATEGORY[kind])
        t["route"] = f":material/category: {INVEST_TYPES[kind][0]} · picked by you"
        _answer(t, model)


# ---------------------------------------------------------------- bonds
# A bond is researched online: its rating rationales, offer documents and terms are found by web search, read into the research store
# (RAG), and a fixed-rule call (bond_research.verdict) is written up by the local model from those facts and passages.

def _bond_research_view(t: dict, model: str) -> None:
    if "result" not in t:
        with st.status(f"Researching “{t['text']}” online…", expanded=False) as status:
            icon = {"search": ":material/search:", "found": ":material/list:", "read": ":material/description:", "index": ":material/database:",
                    "retrieve": ":material/manage_search:", "decide": ":material/gavel:"}
            try:
                def show(step, detail=""):
                    st.write(f"{icon.get(step, '')} {detail}")
                    status.update(label=f"Researching “{t['text']}”: {detail[:70]}")
                t["result"] = bond_research.research(t["text"], progress=show)
            except ValueError as exc:
                status.update(label=str(exc), state="error")
                t["result"] = None
                return
            status.update(label=f"Read {len(t['result']['docs'])} documents about {t['result']['issuer']}", state="complete", expanded=False)
        r = t["result"]
        _log("analysis", t["text"], "\n".join(bond_research.subject(r, t["text"])["notes"]), category="bond", call=r["verdict"]["call"],
             documents=[d["url"] for d in r["docs"]])
    r = t.get("result")
    if not r:
        return
    v, f, tm, w = r["verdict"], r["facts"], r["picked"], r["facts"]["worst"]
    watch = (f"{f['warnings'][0]['word'].capitalize()} in {f['warnings'][0]['source']}" if f["warnings"] else v["reasons"][-1])
    with st.container(border=True):
        st.markdown(f"### :{v['colour']}[{v['call']}]")
        from stock_research import allocation
        st.dataframe(pd.DataFrame(bond_research.fact_rows(r, allocation.profile()["slab"])), hide_index=True, width="stretch",
                     alt="The bond's rating, what it pays before and after tax, until when, against the government bond, and selling early")
        st.markdown(f":orange[:material/warning:] {watch}")
        if r.get("size"):
            st.markdown(f"**:material/payments: {r['size']['line']}**", help=" ".join(r["size"]["reasons"]))
        st.caption(f"From {len(r['docs'])} document{'' if len(r['docs']) == 1 else 's'} ({sum(d['official'] for d in r['docs'])} official)"
                   + (" · fresh from the rating agencies' own sites" if r.get("new_docs") else
                      " · nothing new could be fetched, so saved documents were used" if r.get("blocked") else "")
                   + (f" · :orange[{tm['check']}]" if tm and tm.get("check") else ""))
    _note_decision("bond", r["issuer"].lower(), t["text"], (tm or {}).get("price"), v["call"], "", key=f"b{t['id']}")
    with st.expander("More: the documents and a written explanation", icon=":material/expand_more:"):
        for d in r["docs"]:
            st.markdown(f"{':green-badge[Official]' if d['official'] else ':gray-badge[Unofficial]'} [{d['title'][:90] or d['url']}]({d['url']}) · {d['source']}")
        _question_answer(t, model, bond_research.subject(r, t["text"]))


def _log(kind: str, query: str, response: str, **meta) -> None:
    """Save to the database and data/logs/queries.log straight away; logging must never break the screen."""
    try:
        meta.setdefault("type", st.session_state.get("_turn_type"))
        storage.record(kind, query, response, session=st.session_state.setdefault("sid", uuid.uuid4().hex[:8]), **meta)
    except Exception:
        pass


def _summary(text: str, n: int = 110) -> str:
    """One short line from a saved answer: markdown, fact ids and section headings removed."""
    t = re.sub(r"\[F\d+\]|\*\*[A-Za-z ]+:\*\*|[*#>`_]|:material/\w+:", "", text or "")
    t = re.sub(r"\s+([.,;:!?])", r"\1", " ".join(t.split()))          # no gap left where a fact id was removed
    return t[:n].rsplit(" ", 1)[0] + "…" if len(t) > n else t


CURRENT_TAB = ":material/chat: Current chat"
HISTORY_ICON = {"lookup": ":material/search:", "analysis": ":material/calculate:", "ask": ":material/forum:"}


HORIZON_SHORT = {"Intraday": "Intraday", "A few days to 1 month": "1 month", "About 3 months": "3 months", "1 year or more": "1 year+"}


def _when(ts: str) -> str:
    """'Today 16:40', 'Yesterday 09:12' or '21 Dec 14:05'."""
    t = pd.Timestamp(ts)
    days = (pd.Timestamp(market_data.status()["now"].date()) - t.normalize()).days
    return ("Today" if days == 0 else "Yesterday" if days == 1 else f"{t:%d %b}") + f" {t:%H:%M}"


def _tone(decision: str) -> str:
    low = decision.lower()
    if low.startswith(("don't invest", "do not buy")):
        return "red"
    if low.startswith(("invest", "buy")):
        return "green"
    return "red" if AVOID_WORDS.search(decision) or "not good" in decision.lower() or "poor" in decision.lower() else \
           "green" if BUY_WORDS.search(decision) or "good for" in decision.lower() or "strong buy" in decision.lower() else "gray"


def health_text(score) -> str:
    """A health score with a colour that reads as good or bad: green 70+, amber 40-69, red under 40."""
    return "—" if score is None else f"{'🟢' if score >= 70 else '🟡' if score >= 40 else '🔴'} {score:.0f}"


VERDICT_LINE = re.compile(r"^(6-month verdict|Verdict) \(Python rules\): ([^,;.]+)(?:, hold ([^;.]+))?")
BOND_LINE = re.compile(r"The call, decided by fixed Python rules: ([^.]+)\.")


def history_summary(r: dict, rows: list[dict]) -> tuple[str, str]:
    """(what it was, what came out) for one history entry, in plain words. A looked-up share shows its name and each time frame's
    decision, read from the analysis saved right after the lookup; a question shows the first sentence of its answer."""
    m = r["meta"]
    if r["kind"] == "ask":
        first = re.split(r"(?<=[.!?])\s", _summary(r["response"], 400), maxsplit=1)[0] if r["response"] else ""
        return ":material/forum: Question", (first[:130].rsplit(" ", 1)[0] + "…" if len(first) > 130 else first) or f":red[{m.get('error', 'no answer')}]"
    q = " ".join(r["query"].lower().split())
    after = [a for a in rows if a["kind"] == "analysis" and a["session"] == r["session"] and " ".join(a["query"].lower().split()) == q
             and a["ts"] >= r["ts"]]
    if after:
        a = min(after, key=lambda x: x["ts"])
        name = a["meta"].get("picked") or r["query"]
        calls = {}
        for line in a["response"].splitlines():
            if m_ := VERDICT_LINE.match(line):
                short = m_.group(1).startswith("6")              # a 6-month call always holds 6 months: no need to say it
                calls["6 months" if short else "Long run"] = m_.group(2).strip() + (f" · {m_.group(3).strip()}" if m_.group(3) and not short else "")
        if calls:
            return (f":material/show_chart: {name}", " · ".join(f"{k}: :{_tone(v.split(' · ')[0])}[{v}]" for k, v in
                                                               sorted(calls.items(), key=lambda kv: kv[0] != "6 months")))
        if b := BOND_LINE.search(a["response"]):
            return f":material/receipt_long: {name}", f":{_tone(b.group(1))}[{b.group(1)}]"
        found = []
        for line in a["response"].splitlines():
            hit = re.match(r"^(Intraday) \([^)]*\): ([^(;]+)|^(A few days to 1 month|About 3 months|1 year or more): ([^(;]+)", line)
            if hit:
                label, d = (hit.group(1), hit.group(2)) if hit.group(1) else (hit.group(3), hit.group(4))
                d = d.strip().rstrip(".")
                found.append(f"{HORIZON_SHORT[label]}: :{_tone(d)}[{d}]")
        if found:
            return f":material/show_chart: {name}", " · ".join(found[:4])
        return f":material/calculate: {name}", _summary(a["response"], 110)
    if m.get("notice"):
        return ":material/search_off: Nothing found", _summary(m["notice"], 110)
    first = (r["response"] or "").splitlines()[0] if r["response"] else ""
    n = m.get("matches", 0)
    return ":material/search: Looked up", f"{n} match{'es' if n != 1 else ''}" + (f", first: {first.split(' · ')[0]}" if first else "") + " (not opened)"


def _tab_label(r: dict) -> str:
    """A short, readable tab name: the kind's icon, the query in sentence case (cut at a word), and the time it was first asked."""
    q = " ".join(r["query"].split())
    q = q[:1].upper() + q[1:]
    if len(q) > 28:
        q = q[:28].rsplit(" ", 1)[0] + "…"
    return f"{HISTORY_ICON.get(r['kind'], ':material/history:')} {q} · {r['ts'][11:16]}"


def _open_history(r: dict) -> None:
    if any(t.get("text") == r["query"] or t.get("question") == r["query"] for t in st.session_state.get("turns", [])):
        st.session_state["tab_focus"] = CURRENT_TAB              # already answered in this chat: no second tab with the same thing
        st.session_state["tab_nonce"] = st.session_state.get("tab_nonce", 0) + 1
        st.toast("That query is already in the current chat", icon=":material/chat:")
        return
    opened = st.session_state.setdefault("open_history", [])
    if r["id"] not in opened:
        opened.append(r["id"])
    st.session_state["tab_focus"] = _tab_label(r)
    st.session_state["tab_nonce"] = st.session_state.get("tab_nonce", 0) + 1     # a new tabs key, so `default` takes effect


def _close_history(rid) -> None:
    st.session_state["open_history"] = [i for i in st.session_state.get("open_history", []) if i != rid]
    for k in (f"hist_turns_{rid}", f"saved_hist_turns_{rid}"):
        st.session_state.pop(k, None)
    st.session_state["tab_focus"] = CURRENT_TAB
    st.session_state["tab_nonce"] = st.session_state.get("tab_nonce", 0) + 1


def _history_rows() -> list[dict]:
    """Saved queries. A guest (signed in with the guest password) sees only what they asked in this visit, never the owner's history."""
    try:
        rows = storage.recent(200)
    except Exception:
        return []
    if st.session_state.get("role") == "guest":
        sid = st.session_state.setdefault("sid", uuid.uuid4().hex[:8])
        rows = [r for r in rows if r["session"] == sid]
    gone = {"plan", "compare", "question", "fd"}                # removed features: their entries stay saved but are not listed
    return [r for r in rows if r["meta"].get("type") not in gone and r["meta"].get("category") not in gone
            and not (r["kind"] == "ask" and not r["meta"].get("type"))]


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


@st.dialog("Find shares", width="large")
def _scanner_dialog() -> None:
    """Every share in a Nifty index checked for a strong business, a fair price and a rising trend; open any of them as a full card.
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
        st.session_state["reopen_scanner"] = True         # a full rerun closes the window; this opens it again, now following the scan
        st.rerun()
    if not res:
        return
    ok = [r for r in res["rows"] if not r["error"]]
    if st.segmented_control("View", ["All shares", "By industry"], default="All shares", key="scan_view", label_visibility="collapsed") == "By industry":
        _industry_view(scanner, ok, key)
        return
    show_all = st.toggle("Show every share, not only those passing all tests", key="scan_all")
    rows = ok if show_all else [r for r in ok if r["passed"] == r["out_of"]]
    st.caption(f"{scanner.INDEXES[key]} · {len(ok)} checked on {res['as_of']}" + (f", {res['failed']} could not be read" if res["failed"] else "")
               + f" · **{sum(r['passed'] == r['out_of'] for r in ok)}** pass every test (strong business, fair price, rising)")
    with st.expander("How to read this", icon=":material/help:"):
        st.markdown("- **Action** combines the two calls, the same as the share card: the long run (business health and price against worth) "
                    "decides whether; the 6 months (last 6 months better than 80% of Nifty 200 shares) decides how fast. "
                    "— means scan again to see it.\n"
                    "- **Strong business:** health 65/100+, at most one warning sign. **Fair price:** within 15% of its worth, or the price expects "
                    "little more growth than the business has shown (return on equity for banks and NBFCs). **Rising:** above its 50- and "
                    "200-day averages.\n- **Health:** 🟢 70+ · 🟡 40-69 · 🔴 under 40.")
    st.dataframe(pd.DataFrame([{"Share": r["symbol"], "Company": r["name"], "Action": _action_text(r), "Health": health_text(r["score"]),
                                "Industry": r["industry"], "Price": r["price"], "Worth": r["fair_value"], "1 year": r["return_1y"]} for r in rows]),
                 hide_index=True, width="stretch", height=380,
                 column_config={"Price": st.column_config.NumberColumn(format="₹%.2f"), "Worth": st.column_config.NumberColumn(format="₹%.0f"),
                                "1 year": st.column_config.NumberColumn(format="percent"),
                                "Health": st.column_config.TextColumn(help="Business health out of 100: 🟢 70+, 🟡 40-69, 🔴 under 40")})
    if rows:
        c = st.columns([2, 1], vertical_alignment="bottom")
        pick = c[0].selectbox("Open one as a full card", [r["symbol"] for r in rows], key="scan_pick")
        if c[1].button("Open", icon=":material/open_in_new:", type="primary", key="scan_open"):
            st.session_state["pending_question"] = pick
            st.rerun()


COLOUR_DOT = {"green": "🟢", "orange": "🟠", "gray": "⚪", "red": "🔴"}


def _action_text(r: dict) -> str:
    """'🟢 Buy now · 5+ years' for a scanned share, from its two calls; — when the scan predates them."""
    from stock_research import verdict
    if not r.get("long_call") and not r.get("short_call"):
        return "—"
    a = verdict.action(r.get("short_call"), r.get("long_call"))
    hold = f" · {r['long_hold']}" if r.get("long_hold") and a["action"].startswith("Buy") else ""
    return f"{COLOUR_DOT[a['colour']]} {a['action']}{hold}"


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
            st.markdown(" · ".join(f"**{r['symbol']}** {r['return_1y']:+.0%} {_action_text(r).split(' ')[0]}" if r.get("return_1y") is not None
                                   else f"**{r['symbol']}**" for r in g["top"]) or ":gray[no safe shares]")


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
    if d.get("rhp"):
        st.caption(f"[Offer document (RHP) from NSE]({d['rhp']}) · lead managers: {d.get('managers') or 'n/a'} · registrar: {d.get('registrar') or 'n/a'}")
    rc = f"; institutional demand and listing gain move together (rank correlation {v['rank_corr']:.2f})" if v.get("rank_corr") else ""
    st.caption(f"From {v['evidence_n']} past mainboard IPOs on NSE since 2016{rc}. Figures from NSE, prices from Yahoo; the history is updated when you "
               "open this window after new listings.")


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
            st.session_state["reopen_scanner"] = True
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
    return {"6 months": "6 months", "long run": "Long run"}.get(h) or portfolio.HORIZONS.get(h, h)


def _my_money() -> None:
    """Your investable money and tax slab, set once: every verdict then says how much to put in."""
    from stock_research import allocation
    prof = allocation.profile()
    label = f"My money · {portfolio.indian(prof['investable'])}" if prof["investable"] else "My money · not set"
    with st.expander(label, icon=":material/savings:"):
        with st.form("my_money", border=False):
            money = st.number_input("Investable money (₹)", min_value=0.0, value=float(prof["investable"] or 0), step=50_000.0, format="%.0f",
                                    help="What you can invest, after keeping about 6 months of expenses aside as an emergency fund.")
            slab = _slab(st, "Interest from bonds and deposits is taxed at your slab.", key="my_slab", value=prof["slab"])
            if st.form_submit_button("Save", icon=":material/check:"):
                allocation.save_profile(money or None, slab)
                st.rerun()
        st.caption("Each verdict then says how much to put in: up to 8% on a strong share, 2.5-20% on a bond by its rating, "
                   "never more than 25% in one industry, counting what you already hold.")


def _history_sidebar(rows: list[dict]) -> None:
    """Saved queries as a short list in the sidebar; clicking one opens it in its own tab next to the current chat."""
    icon = {"lookup": ":material/search:", "analysis": ":material/calculate:", "ask": ":material/forum:"}
    with st.sidebar:
        head = st.columns([3, 2], vertical_alignment="center")
        head[0].subheader("History", icon=":material/history:")
        if rows and st.session_state.get("role") != "guest" and head[1].button("Clear", icon=":material/delete_sweep:", key="clear_history",
                                                                              help="Delete every saved query and answer"):
            _confirm_clear()
        if st.session_state.get("role") != "guest":          # your own money: not shown to a guest of the public copy
            c = st.columns(2)
            if c[0].button("My holdings", icon=":material/account_balance_wallet:", key="open_holdings", width="stretch"):
                _holdings_dialog()
            if c[1].button("Find shares", icon=":material/manage_search:", key="open_scanner", width="stretch") \
                    or st.session_state.pop("reopen_scanner", False):
                _scanner_dialog()
            _my_money()
        if st.button("IPOs: apply or skip?", icon=":material/rocket_launch:", key="open_ipos", width="stretch") \
                or st.session_state.pop("reopen_ipos", False):
            _ipo_dialog()
        _track_record()
        if st.session_state.get("role") != "guest":
            _my_journal()
        if not rows:
            st.caption("Nothing saved yet.")
        seen, shown = set(), []
        for r in rows:                                   # newest first: one entry per query (repeats and the analysis row are hidden)
            k = (r["kind"] == "ask", " ".join(r["query"].lower().split()))
            if r["kind"] != "analysis" and k not in seen:
                seen.add(k)
                shown.append(r)
        for r in shown[:40]:
            with st.container(border=True, gap="small", key=f"histitem_{r['id']}"):
                st.button(r["query"][:60], key=f"hist_{r['id']}", icon=icon.get(r["kind"], ":material/chat:"), type="tertiary",
                          on_click=_open_history, args=(r,), width="stretch")
                what, result = history_summary(r, rows)
                st.caption(f"{_when(r['ts'])} · {what}")
                with st.container(key=f"histres_{r['id']}"):          # the result line; hidden on phones to keep the list short
                    st.caption(result)


@st.dialog("Clear all history?")
def _confirm_clear() -> None:
    st.markdown("This deletes **every saved query and answer** from the database and the log file, and closes the history tabs. "
                "It cannot be undone. Your current chat stays on screen.")
    left, right = st.columns(2)
    if left.button("Cancel", width="stretch", key="clear_no"):
        st.rerun()
    if right.button("Delete all history", type="primary", icon=":material/delete_forever:", width="stretch", key="clear_yes"):
        storage.clear_history()
        for k in [k for k in st.session_state if str(k).startswith(("hist_turns_", "saved_hist_turns_"))]:
            del st.session_state[k]
        st.session_state["open_history"] = []
        st.session_state["tab_focus"] = CURRENT_TAB
        st.toast("History cleared", icon=":material/delete_sweep:")
        st.rerun()


def _history_view(r: dict, model: str) -> None:
    """A reopened query runs again with the latest data, in its own conversation (so the current chat is untouched).
    For a saved answer: if the fact sheet is unchanged, the old answer is shown; if anything new came in, it is written again."""
    store = f"hist_turns_{r['id']}"
    top = st.columns([5, 1], vertical_alignment="center")
    top[0].caption(f":material/history: First asked {r['ts'][:16].replace('T', ' ')} · run again with the latest data")
    top[1].button("Close tab", key=f"close_{r['id']}", icon=":material/close:", on_click=_close_history, args=(r["id"],), width="stretch")
    first = store not in st.session_state
    if first and r["kind"] == "ask":
        st.session_state[f"saved_{store}"] = {"fact_sheet": r["meta"].get("fact_sheet", ""), "answer": r["response"], "ts": r["ts"][:16].replace("T", " "),
                                              "version": r["meta"].get("prompt_version", 1), "seconds": r["meta"].get("seconds", 0)}
    ids = [k for k in st.session_state.get("open_history", [])]
    st.session_state["_store"], st.session_state["_id_base"] = store, 100000 * (ids.index(r["id"]) + 1 if r["id"] in ids else 99)
    if not first and not st.session_state.get(store):            # emptied (cleared or interrupted): offer to run it again, no welcome page
        if st.button("Run this query again", key=f"rerun_{r['id']}", icon=":material/replay:", type="primary"):
            st.session_state.pop(store, None)
            st.session_state.pop(f"saved_{store}", None)
            st.rerun()
        return
    try:
        st.session_state.setdefault(store, [])
        if first:                                             # run it as the type it was asked as (older entries: from what was saved)
            cat = {"listed": "share", "bond": "bond", "scheme": "scheme", "fund": "fund"}
            st.session_state["type_override"] = r["meta"].get("type") or cat.get(r["meta"].get("category"), "share")
        _conversation(model, r["query"] if first else None)
    finally:
        st.session_state["_store"], st.session_state["_id_base"] = "turns", 0


# ---------------------------------------------------------------- the page

@st.cache_data(ttl=300, show_spinner=False)
def _installed(model: str) -> bool:
    try:
        return model in assistant.chat_models()
    except Exception:
        return False


def _warm_now(model: str) -> None:
    """Start loading a model in the background (no waiting)."""
    threading.Thread(target=lambda: _quietly(llm.warm_up, model), daemon=True).start()


@st.cache_resource(show_spinner=False)
def _warm(model: str) -> bool:
    """Load the chosen model in the background once per model, so the first question does not wait ~10 s for it to load."""
    threading.Thread(target=lambda: _quietly(llm.warm_up, model), daemon=True).start()
    return True


def _quietly(fn, *a) -> None:
    try:
        fn(*a)
    except Exception:
        pass


def _models() -> list[str] | None:
    try:
        models = assistant.chat_models()
    except Exception:
        st.error("The local model is not running.")
        if st.button("Start the local model", icon=":material/play_arrow:"):
            with st.spinner("Starting Ollama..."):
                try:
                    llm.ensure_ollama()
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not start it: {exc}")
        return None
    return models or None


SIDEBAR_CSS = """<style>
/* Streamlit's "Press Enter to submit form" hint overlaps the number in narrow boxes; every form here has its own button */
[data-testid="InputInstructions"] { display: none; }
/* The time uses equal-width digits, so it does not shift as it changes */
.st-key-hdr-time [data-testid="stCaptionContainer"] { font-variant-numeric: tabular-nums; }
/* Result bars: a teal-tinted header you click, and a calmer panel inside once open, so the bar and its contents look different */
[class*="st-key-bar_"] details, [class*="st-key-fund_bar"] details {
  border: 1px solid rgba(15,118,110,.40) !important; border-left: 4px solid #0F766E !important; border-radius: .75rem; overflow: hidden; }
[class*="st-key-bar_"] summary, [class*="st-key-fund_bar"] summary {
  background: rgba(15,118,110,.16); font-weight: 600; }
[class*="st-key-bar_"] summary:hover, [class*="st-key-fund_bar"] summary:hover { background: rgba(15,118,110,.26); }
[class*="st-key-bar_"] details[open] > summary, [class*="st-key-fund_bar"] details[open] > summary {
  border-bottom: 1px solid rgba(15,118,110,.35); }
[class*="st-key-bar_"] [data-testid="stExpanderDetails"], [class*="st-key-fund_bar"] [data-testid="stExpanderDetails"] { background: rgba(128,128,128,.06); padding-top: .9rem; }
/* The chat box sits at the top and stays in view while you scroll the answers below it */
.st-key-ask-bar { position: sticky; top: 3.5rem; z-index: 50; background: var(--st-background-color, #0B0D12); padding: .35rem 0; }
/* Phones: the history list is one compact line pair per query (question, then when and what), no result line or footnote */
@media (max-width: 640px) {
  [class*="st-key-histres_"] { display: none; }
  [class*="st-key-histitem_"] { padding: .35rem .6rem !important; gap: .1rem !important; }
  [class*="st-key-histitem_"] button p { text-align: left; font-size: .9rem; }
}
/* History sidebar: one fixed width, so it opens the same size every time and cannot be dragged wider or narrower */
section[data-testid="stSidebar"][aria-expanded="true"] { width: 320px !important; min-width: 320px !important; max-width: 320px !important; }
section[data-testid="stSidebar"] [data-testid="stSidebarResizeHandle"], section[data-testid="stSidebar"] + div[style*="cursor"] { display: none; }
@media (max-width: 640px) {   /* after the fixed width above, so it wins on phones: the list takes most of the screen */
  section[data-testid="stSidebar"][aria-expanded="true"] { width: 86vw !important; min-width: 86vw !important; max-width: 86vw !important; }
}
</style>"""


def page_home() -> None:
    st.session_state["_sig_n"] = 0
    st.html(SIGNAL_CSS)
    st.html(SIDEBAR_CSS)
    head = st.columns([3, 3.2], vertical_alignment="top")
    with head[0]:
        st.title("Stock helper", icon=":material/candlestick_chart:")
        st.caption("Type a share, fund, bond or scheme: invest or not, for how long, and how much")
    model = ""
    with head[1], st.container(key="hdr-time"):
        market_status()
    with st.sidebar.expander("Settings", icon=":material/settings:"):
        models = _models()
        if models:
            model = st.selectbox("Local model", models, index=models.index(config.ASK_MODEL) if config.ASK_MODEL in models else 0, key="ask_model",
                                 help="Every model installed in Ollama is listed. gemma4 (the default) cites more facts and compares options more fully; qwen2.5 is about "
                                      "twice as fast. The model only writes up: all numbers are worked out by Python.")
            _warm(config.GENERAL_MODEL if _installed(config.GENERAL_MODEL) else model)    # the first thing any message uses
    rows = _history_rows()
    _history_sidebar(rows)
    prompt = _prompt()
    by_id = {r["id"]: r for r in rows}
    opened = [by_id[i] for i in dict.fromkeys(st.session_state.get("open_history", [])) if i in by_id]     # each saved query once
    if not opened:
        _conversation(model, prompt)
        return
    labels = [CURRENT_TAB] + [_tab_label(r) for r in opened]
    focus = st.session_state.get("tab_focus")
    tabs = st.tabs(labels, default=focus if focus in labels else None, key=f"view_tabs_{st.session_state.get('tab_nonce', 0)}")
    with tabs[0]:
        _conversation(model, prompt)
    for tab, r in zip(tabs[1:], opened):
        with tab:
            _history_view(r, model)


def _passwords() -> dict[str, str]:
    """{'owner': ..., 'guest': ...} from .streamlit/secrets.toml, or {} when none are set (then the app is open, as on your own laptop)."""
    try:
        return {k: str(v) for k, v in dict(st.secrets.get("passwords", {})).items() if v}
    except Exception:
        return {}


def gate() -> bool:
    """When passwords are set (for use over the internet), ask for one. The owner password sees everything; the guest password gets the
    full app but only its own history. Returns True when the page may be shown."""
    import hmac
    import os
    pw = _passwords() if os.environ.get("STOCK_HELPER_PUBLIC") else {}       # only the internet copy (run_public.sh) asks
    if not pw:
        st.session_state["role"] = "owner"
        return True
    if st.session_state.get("role"):
        return True
    st.title("Stock helper", icon=":material/candlestick_chart:")
    with st.form("sign_in", border=True, width=420):
        typed = st.text_input("Password", type="password", key="pw_typed")
        if st.form_submit_button("Open", icon=":material/lock_open:", type="primary"):
            role = next((r for r, v in pw.items() if hmac.compare_digest(typed.encode(), v.encode())), None)
            if role:
                st.session_state["role"] = role
                st.rerun()
            st.error("That password is not right.")
    return False


if __name__ == "__main__":      # Streamlit runs this file as __main__ (stock_research/run_dashboard.sh); importing it in tests does not start the app
    st.set_page_config(layout="wide", page_title="Stock helper", page_icon=":material/candlestick_chart:")
    if gate():
        page_home()
