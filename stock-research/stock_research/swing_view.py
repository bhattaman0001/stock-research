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


def _record_section(rows: list[dict]) -> dict:
    table = []
    for r in rows:
        s, old, new = r["stats"], r["stats"]["periods"]["2016–2022"], r["stats"]["periods"]["2023–today"]
        table.append({"Setup": swing.NAMES.get(r["setup"], r["setup"]), "Trades 2016–22": old["n"], "Trades 2023–": new["n"],
                      "Won (2023–)": "–" if new["win"] is None else f"{new['win']:.0%}", "Typical (2023–)": _pct(new["median"]),
                      "Nifty, same days": _pct(new["nifty_median"]), "Worst 1 in 10": _pct(new["p10"]), "Best 1 in 10": _pct(new["p90"]),
                      "Verdict": _verdict(s)})
    edges = [swing.NAMES[r["setup"]] for r in rows if r["stats"]["edge"]]
    line = (f"With an edge after costs since 2023: **{', '.join(edges)}**." if edges else
            "**No setup beat Nifty after costs since 2023**, so no signals are shown.")
    return {"key": "record", "heading": "The setups and their record", "mark": "", "lines": [line], "tables": [
        {"title": "Tested on every saved share, 2016 to today", "rows": table, "alt": "Each setup's trades, win rate and typical return by period",
         "caption": "Enter at the next open; leave at +3 ATR, −2 ATR or the 10th day's close; 0.25% costs per trade. "
                    "Rules were fixed before 2023, so 2023 onward is the honest check."}], "note": ""}


def _today_section(sigs: list[dict]) -> dict:
    rows = [{"Share": s["symbol"], "Setup": swing.NAMES.get(s["setup"], s["setup"]), "Close": f"₹{s['close']:,.2f}",
             "Stop": f"₹{s['stop']:,.2f}", "Target": f"₹{s['target']:,.2f}", "Hold up to": f"{s['hold_days']} days",
             "Shares (1% risk)": "set your capital" if s["shares"] is None else f"{s['shares']:,}"} for s in sigs]
    day = sigs[0]["day"] if sigs else ""
    return {"key": "today", "heading": f"Signals on {day}" if day else "Signals today", "mark": "",
            "lines": [] if sigs else ["None today from the setups with an edge."],
            "tables": [{"title": "Showing a setup at the last close", "rows": rows, "alt": "Today's signals with stop, target and size"}],
            "note": "Shares risk 1% of the capital in your investor profile if the stop is hit. Check the share's report before acting."}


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
    rows = swing_jobs.stats_rows()
    _build_tools(bool(rows))
    if not rows:
        return
    report_view._draw(_record_section(rows))
    st.divider()
    sigs = swing_jobs.today_signals()
    report_view._draw(_today_section(sigs))
    if sigs and st.session_state.get("role") != "guest":
        with st.container(horizontal=True):
            for s in sigs:
                if st.button(f"Track {s['symbol']}", icon=":material/bookmark_add:", key=f"swing_track_{s['setup']}_{s['symbol']}",
                             help="Adds it to My journal as bought at today's close, so its live result can be compared with the test."):
                    from stock_research import journal
                    st.session_state["reopen_swing"] = True
                    journal.note("share", s["symbol"], s["symbol"], "Bought", s["close"],
                                 reason=f"Swing {swing.NAMES[s['setup']]}: stop ₹{s['stop']:,.2f}, target ₹{s['target']:,.2f}",
                                 app_call=f"Swing: {swing.NAMES[s['setup']]}", app_hold=f"{s['hold_days']} days")
                    st.toast(f"{s['symbol']} added to My journal.", icon=":material/bookmark_added:")
    tracked = _tracked()
    if tracked:
        st.divider()
        report_view._draw({"key": "tracked", "heading": "Signals you are tracking", "mark": "", "lines": [],
                           "tables": [{"title": "Live, against the test", "rows": tracked, "alt": "Tracked swing signals and their return so far"}],
                           "note": "If these do much worse than the tested record over 20 or more signals, the setup's edge may be gone."})
    st.divider()
    st.caption("Limits: only today's 942 shares were tested; companies that were delisted are missing, so the past looks a little "
               "better than it was. Delivery setups are tested only on the years of delivery data fetched. Daily prices cannot show "
               "whether the stop or the target came first on a day that touched both; the test counts the stop. Not advice.")
