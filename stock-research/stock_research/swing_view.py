"""The Swing page: each setup's tested record, today's signals with stop, target and size, the signals you track, and the
limits of the test. Drawn like the report (bold headings, short lines, tables). Research only; never places orders."""

from datetime import date

import streamlit as st

from stock_research import report_view, swing, swing_jobs


def _pct(x) -> str:
    return "–" if x is None else f"{x:+.1%}"


def _verdict(s: dict) -> str:
    if not s["shown"]:
        return "Too few trades"
    return "Edge" if s["edge"] else "No edge"


def _rec(label: str, version: str, s: dict) -> dict:
    old, new = s["periods"]["2016–2022"], s["periods"]["2023–today"]
    return {"Setup": label, "Version": version, "Trades 2016–22": old["n"], "Trades 2023–": new["n"],
            "Won (2023–)": "–" if new["win"] is None else f"{new['win']:.0%}", "Typical (2023–)": _pct(new["median"]),
            "Nifty, same days": _pct(new["nifty_median"]), "Worst 1 in 10": _pct(new["p10"]), "Best 1 in 10": _pct(new["p90"]),
            "Verdict": _verdict(s)}


def _record_section(stats: dict, plan: str, hold: int) -> dict:
    table, edges = [], []
    for setup in swing.SETUPS:
        for v, label in (("bare", "bare"), ("filtered", "with filters")):
            s = stats.get(f"{setup}|{v}|{plan}|{hold}")
            if s:
                table.append(_rec(swing.NAMES[setup], label, s))
                if s["edge"]:
                    edges.append(f"{swing.NAMES[setup]} ({label})")
    line = (f"With an edge after costs since 2023: **{', '.join(edges)}**." if edges else
            "**No version beat Nifty after costs since 2023** for this plan and time limit, so no signals are marked.")
    return {"key": "record", "heading": "The setups and their record", "mark": "", "lines": [line], "tables": [
        {"title": f"{swing.PLANS[plan]}, up to {hold} days, every saved share, 2016 to today", "rows": table,
         "alt": "Each setup bare and with filters: trades, win rate and typical return by period",
         "caption": "Enter at the next open; trades under 2:1 reward-to-risk, or whose open is already past the stop or target, are "
                    "skipped; 0.25% costs per trade. Rules were fixed before 2023, so 2023 onward is the honest check."}], "note": ""}


def _attribution_section(stats: dict, plan: str, hold: int) -> dict:
    rows = []
    for setup in swing.SETUPS:
        s = stats.get(f"{setup}|filtered|{plan}|{hold}")
        if s:
            rows.append(_rec(swing.NAMES[setup], "all filters", s))
        for x in swing.FILTERS:
            s = stats.get(f"{setup}|without_{x}|{plan}|{hold}")
            if s:
                rows.append(_rec(swing.NAMES[setup], f"without {swing.FILTER_NAMES[x]}", s))
    keep = ("Setup", "Version", "Trades 2023–", "Typical (2023–)", "Nifty, same days", "Verdict")
    return {"key": "attribution", "heading": "Which filter does the work", "mark": "",
            "lines": ["Each setup with all five tested filters, then with one left out at a time. A filter helps if leaving it out "
                      "makes the typical trade worse; it only cuts trades if the result barely changes."],
            "tables": [{"title": "2023 to today", "rows": [{k: r[k] for k in keep} for r in rows],
                        "alt": "Each setup's result with all filters and with each filter left out"}], "note": ""}


def _tracked() -> list[dict]:
    from stock_research import journal, market_data
    out = []
    for e in journal.entries():
        if not (e.get("app_call") or "").startswith("Swing"):
            continue
        last = market_data.load_prices(e["ident"])
        now = float(last["close"].iloc[-1]) if len(last) else None
        out.append({"Share": e["ident"], "Setup": e["app_call"].removeprefix("Swing: "), "From": e["made"][:10],
                    "At": f"₹{e['price']:,.2f}" if e.get("price") else "–",
                    "Now": _pct(now / e["price"] - 1) if now and e.get("price") else "–"})
    return out


TICK = {True: "✓", False: "✗", None: "?"}


def _checklist(rows: list[dict], only_all: bool):
    import pandas as pd
    out = []
    for r in rows:
        c = r["checks"]
        if only_all and not all(c.get(x) for x in (*swing.FILTERS, "results_ok")):
            continue
        out.append({"Share": r["symbol"], "Signal": "●" if r["signal"] else "", "Setup today": ", ".join(swing.NAMES[s] for s in r["setups"]),
                    "Passed": f"{r['passed']} of 6",
                    **{swing.FILTER_NAMES[x].split(" (")[0]: TICK[c.get(x)] for x in swing.FILTERS},
                    "No results due": TICK[c.get("results_ok")],
                    "Entry": r["entry"], "Stop": r["stop"], "Target": r["target"], "Reward:risk": r["rr"],
                    "Time limit": f"{r['hold_days']} days", "Shares (1% risk)": r["shares"], "PP": r["pp"], "R1": r["r1"], "R2": r.get("r2"), "S1": r["s1"]})
    return pd.DataFrame(out)


HOW_TO_READ = (
    "- **Entry** is the last close; an order placed after the close is an **after-market order (AMO)** and fills at the next "
    "day's 9:15 open, which may gap away from it.\n"
    "- **Stop** and **target** come from the chosen plan. **Reward:risk** = (target − entry) ÷ (entry − stop); under 2 is skipped.\n"
    "- **Pivot points**, from the last day's high, low and close: PP = (high + low + close) ÷ 3; R1 = 2 × PP − low; "
    "S1 = 2 × PP − high; R2 = PP + (high − low); S2 = PP − (high − low). The R1 plan rarely reaches 2:1 (R1 and S1 sit about as far "
    "from the close), so the R2 plan aims further.\n"
    "- **Shares (1% risk)** = 1% of your capital ÷ (entry − stop). A gap through the stop can lose more.\n"
    "- **Time limit:** sold at the close of the last day if neither level is hit. Selling the same day it fills is intraday "
    "(cheaper: STT 0.025% on the sale); selling the next day is BTST (STT 0.1% each way).")


def _build_tools(have: bool) -> None:
    job = swing_jobs.status()
    with st.container(horizontal=True):
        if st.button("Fetch delivery history", icon=":material/download:", key="swing_backfill",
                     help="NSE's daily files for the last 5 years (delivery %), once; 1-2 hours in the background."):
            st.session_state["reopen_swing"] = True
            if not swing_jobs.backfill_start():
                st.warning("A swing job is already running.", icon=":material/hourglass_top:")
        if st.button("Run the backtest", icon=":material/science:", key="swing_backtest",
                     help="Tests every setup on every saved share and finds today's signals; under a minute."):
            st.session_state["reopen_swing"] = True
            if not swing_jobs.backtest_start():
                st.warning("A swing job is already running.", icon=":material/hourglass_top:")

    @st.fragment(run_every=3 if job["running"] else None)
    def _line() -> None:
        j = swing_jobs.status()
        if j["running"]:
            what = "Fetching delivery history" if j["kind"] == "backfill" else "Backtesting"
            st.progress(j["done"] / j["total"] if j["total"] else 0.0, text=f"{what}: {j['done']} of {j['total'] or '…'} ({j['current']})")
        elif j.get("error"):
            st.error(j["error"])
        elif not have:
            st.caption("Not tested yet: fetch the delivery history (optional, for the delivery setups), then run the backtest.")
    _line()


def render_swing() -> None:
    """The whole page, top to bottom."""
    import streamlit as st
    rows = swing_jobs.stats_rows()
    _build_tools(bool(rows))
    if not rows:
        return
    stats = {r["key"]: r["stats"] for r in rows}
    with st.container(horizontal=True):
        hold_label = st.segmented_control("Time limit", ["2 days", "10 days"], default="2 days", key="swing_hold") or "2 days"
        plan_label = st.segmented_control("Trade plan", list(swing.PLANS.values()), default=swing.PLANS["support"], key="swing_plan") \
            or swing.PLANS["support"]
    hold = int(hold_label.split()[0])
    plan = next(k for k, v in swing.PLANS.items() if v == plan_label)
    report_view._draw(_record_section(stats, plan, hold))
    st.divider()
    report_view._draw(_attribution_section(stats, plan, hold))
    st.divider()
    checklist = swing_jobs.checklist_rows(plan, hold)
    sigs = [r for r in checklist if r["signal"]]
    st.markdown(f"#### Nifty 500 checklist{f' on {checklist[0]["day"]}' if checklist else ''}")
    st.markdown(f"**{len(sigs)} signal{'s' if len(sigs) != 1 else ''}** ({', '.join(r['symbol'] for r in sigs) or 'none'}): a setup today, "
                "every tested filter passing, reward-to-risk 2 or more, and that setup's filtered version has an edge.")
    only_all = st.toggle("Only shares passing every filter", key="swing_only_all")
    money = st.column_config.NumberColumn(format="₹%.2f")
    st.dataframe(_checklist(checklist, only_all), hide_index=True, width="stretch",
                 column_config={"Entry": money, "Stop": money, "Target": money, "PP": money, "R1": money, "R2": money, "S1": money,
                                "Reward:risk": st.column_config.NumberColumn(format="%.2f"),
                                "Shares (1% risk)": st.column_config.NumberColumn(format="%d")})
    st.caption("Levels are for every share as if entered at the next open; ✓ passes, ✗ fails, ? unknown. \"No results due\" is "
               "from NSE's board-meeting calendar and is not part of the test.")
    if sigs and st.session_state.get("role") != "guest":
        with st.container(horizontal=True):
            for s in sigs:
                if st.button(f"Track {s['symbol']}", icon=":material/bookmark_add:", key=f"swing_track_{s['symbol']}",
                             help="Adds it to My journal as bought at the last close, to compare its live result with the test."):
                    from stock_research import journal
                    st.session_state["reopen_swing"] = True
                    name = ", ".join(swing.NAMES[x] for x in s["setups"])
                    journal.note("share", s["symbol"], s["symbol"], "Bought", s["entry"],
                                 reason=f"Swing {name} ({swing.PLANS[plan]}): stop ₹{s['stop']:,.2f}, target ₹{s['target']:,.2f}",
                                 app_call=f"Swing: {name}", app_hold=f"{hold} days")
                    st.toast(f"{s['symbol']} added to My journal.", icon=":material/bookmark_added:")
    tracked = _tracked()
    if tracked:
        st.divider()
        report_view._draw({"key": "tracked", "heading": "Signals you are tracking", "mark": "", "lines": [],
                           "tables": [{"title": "Live, against the test", "rows": tracked, "alt": "Tracked swing signals and their return so far"}],
                           "note": "If these do much worse than the tested record over 20 or more signals, the setup's edge may be gone."})
    st.divider()
    st.markdown("#### How to read these numbers")
    st.markdown(HOW_TO_READ)
    st.caption("Limits: only today's shares were tested; companies that were delisted are missing, so the past looks a little better "
               "than it was. Delivery data starts in 2022, so before then the volume filter checks volume alone; sector lines use today's Nifty 500 list. Daily prices cannot show whether the "
               "stop or the target came first on a day that touched both; the test counts the stop. Not advice.")
