"""Door 2's page, "Find a trade": one intraday or swing share with its full 1:3 plan, the working-out, the style's test
verdict, anti-hindsight paper logging and the mentor (Plan 21). Paper only: the app never places orders."""

import streamlit as st

from stock_research import door_trade as dt, practice, swing_jobs


def _metrics(c: dict, style: str) -> None:
    from stock_research import intraday, technicals
    risk = abs(c["entry"] - c["stop"])
    cost = intraday.costs if style == "intraday" else technicals.charges_rupees
    max_loss = c["qty"] * risk + cost(c["qty"] * c["entry"], c["qty"] * c["stop"])
    with st.container(horizontal=True):
        for label, value in (("Entry", f"₹{c['entry']:,.2f}"), ("Stop", f"₹{c['stop']:,.2f}"),
                             (f"Target (1:{c['rr']:g})", f"₹{c['target']:,.2f}"), ("Qty", f"{c['qty']:,}"), ("Max loss", f"₹{max_loss:,.0f}")):
            st.metric(label, value, border=True)


def _log(style: str, c: dict, now) -> None:
    if c.get("logged"):
        when = f" at {c['logged'][11:16]}" if style == "intraday" else ""       # swing trades keep only the day
        st.success(f"Logged{when} — the app follows it on paper.", icon=":material/check_circle:")
        return
    ok, why = dt.can_log(style, c, now)
    if st.button("Log paper trade", icon=":material/add_task:", key=f"door2_log_{style}", disabled=not ok, type="primary"):
        try:
            practice.log_plan(c["plan_id"], dt._now()) if style == "intraday" else dt.log_swing(c, dt._now())
            st.rerun()
        except ValueError as e:
            st.warning(str(e))
    if not ok:
        st.caption(why)


def _mentor(style: str, c: dict, lines: list[str], banner: str) -> None:
    key = f"door2_turn_{style}"
    about = f"{c['day']}|{c['symbol']}|{c['strategy']}"    # an answer belongs to one card
    if (st.session_state.get(key) or {}).get("about", about) != about:
        del st.session_state[key]
    if st.button("Ask the mentor", icon=":material/psychology:", key=f"door2_ask_{style}"):
        st.session_state[key] = {"id": 0, "kind": "door2", "about": about, "question":
                                 f"Explain this {style} paper plan for {c['symbol']} in plain words: why these numbers, and what would cancel it."}
    if t := st.session_state.get(key):
        from stock_research import app
        subject = {"symbol": c["symbol"], "name": f"{c['symbol']} {style} plan", "sector": "", "kind": "stock",
                   "notes": lines + [banner, f"Strategy: {c['name']}"]}
        app._question_answer(t, st.session_state.get("ask_model", ""), subject)


def page_trade() -> None:
    from stock_research import swing_view
    swing_view._settle_daily()                           # swing trades logged here are filled and closed even if Swing never opens
    now = dt._now()
    st.title("Find a trade", icon=":material/swap_vert:")
    style = (st.segmented_control("Style", ["Intraday", "Swing"], default="Intraday", key="door2_style") or "Intraday").lower()
    c = dt.intraday_card(now) if style == "intraday" else dt.swing_card(now)
    if c is None:
        if style == "intraday":
            st.info("Today isn't planned yet. Planning picks 3 shares and locks every strategy's plan before the open.",
                    icon=":material/event_available:")
            if st.button("Plan today", icon=":material/event_available:", key="door2_plan_today"):
                try:
                    practice.plan_today(now, late_ok=True)
                    st.rerun()
                except ValueError as e:
                    st.warning(str(e))
        else:
            st.info("No swing setups saved yet.", icon=":material/search:")
            if st.button("Find today's setups (about 3 minutes)", icon=":material/search:", key="door2_find_setups"):
                swing_jobs.setups_backtest_start()
        return
    if c.get("entry") is None:
        st.info(c["why"], icon=":material/hourglass_empty:")
        return
    banner = dt.banner(style, c["strategy"])
    st.warning(banner, icon=":material/warning:")
    st.markdown(f"### {c['symbol']} · {c['name']}")
    if style == "swing" and c.get("stale"):
        st.caption(f"These setups are from {c['day']}. Find today's setups to refresh them.")
        if st.button("Find today's setups (about 3 minutes)", icon=":material/search:", key="door2_find_setups"):
            swing_jobs.setups_backtest_start()
    if style == "intraday" and c.get("waiting"):
        st.caption("Also planned, waiting for 09:30 / 10:00: " + ", ".join(c["waiting"]))
    _metrics(c, style)
    lines = dt.working(c, style)
    with st.expander("How these were worked out", icon=":material/calculate:"):
        st.markdown("\n".join(f"- {x}" for x in lines))
    st.caption("Results use the real fill price, which can differ slightly from the plan.")
    _log(style, c, now)
    if c.get("others"):
        with st.expander("Other candidates", icon=":material/list:"):
            st.markdown("\n".join(f"- {x}" for x in c["others"]))
    _mentor(style, c, lines, banner)
    st.caption("Numbers are worked out by the app's rules; the mentor only explains them. This is research, not advice: "
               "I am not a licensed advisor.")
