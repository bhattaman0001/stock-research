"""The result screens for a mutual fund, a government scheme and a listed share/ETF/REIT. Split out of app.py."""

import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
import pandas as pd
import streamlit as st
from stock_research import assistant, bond_research, config, fixed_income, llm, market_data, news, portfolio, products, research, storage
from stock_research.card_view import (CHECK_ABOUT, DECISION_NOTE, GROUP_WORD, HORIZON_PICK, NUMS, OFFICIAL_ICON, PLAIN_METRIC, RISK_HINT, RISK_LABEL, SIGNAL, TONE_ICON, VERDICT, _ago, _amt, _at_a_glance, _before_you_decide, _call_box, _card_bars, _checklist_block, _first_sentence, _giving_back, _health_block, _horizons, _invest_block, _live_prices, _money, _news_and_filings, _news_block, _news_mood, _note_decision, _official_block, _official_counts, _official_summary, _plain, _price_block, _price_head, _quote, _sig_box, _simple_verdict, _sizing_form, _value_block, _verdict_box, clean_headline, dur, next_step, render_card)  # noqa: F401
from stock_research.sidebar_tools import TAX_SLABS, _slab  # noqa: F401


def _listed_view(t: dict) -> None:
    if card := st.session_state.get("cards", {}).get(t.get("symbol")):
        render_card(card, t["id"])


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


def _log(kind: str, query: str, response: str, **meta) -> None:
    """Save to the database and data/logs/queries.log straight away; logging must never break the screen."""
    try:
        meta.setdefault("type", st.session_state.get("_turn_type"))
        storage.record(kind, query, response, session=st.session_state.setdefault("sid", uuid.uuid4().hex[:8]), **meta)
    except Exception:
        pass
