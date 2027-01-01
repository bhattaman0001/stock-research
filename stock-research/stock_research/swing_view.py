"""The Swing page, three tabs: Setups (Nifty 500 leaders with a famous swing setup today, the full trade plan and each strategy's
tested record), Paper trades (every pick saved and settled after each close; not your real holdings) and How did the app do.
Research only; never places orders."""

import threading
from datetime import datetime

import pandas as pd
import streamlit as st

from stock_research import paper, swing, swing_jobs, swing_setups as ss


def _now() -> datetime:
    return datetime.now()


def _pct(x) -> str:
    return "–" if x is None else f"{x:+.2%}"


def _records() -> dict:
    return {r["key"]: r["stats"] for r in swing_jobs.stats_rows() if r["key"].startswith("setup:")}


def _update_open() -> None:
    """Fetch the latest prices of shares with waiting or open paper trades, so settling uses today's close."""
    from stock_research import market_data
    for sym in {t["symbol"] for t in paper.trades() if t["status"] in ("pending", "open")}:
        try:
            market_data.update_prices(sym)
        except Exception:
            pass


_settle_lock = threading.Lock()
_settle_state: dict = {"running": False, "done": None, "at": None}


def _settle_job(now: datetime) -> None:
    """Fresh prices for the waiting and open paper trades, then settle them (about half a minute for 60 trades)."""
    try:
        _update_open()
        _settle_state["done"] = paper.settle(now=now)
        _settle_state["at"] = now.strftime("%H:%M")
    finally:
        _settle_state["running"] = False


def _start_settle(now: datetime) -> None:
    with _settle_lock:
        if _settle_state["running"]:
            return
        _settle_state["running"] = True
    threading.Thread(target=_settle_job, args=(now,), name="paper-settle", daemon=True).start()


def _settle_daily() -> None:
    """Once a day after the close, settle the paper trades still open in the background, so the page opens at once. New picks
    are no longer saved as paper trades: the old six lost money in the 10-year test (31 Dec 2026)."""
    now = _now()
    if (now.time() >= paper.CLOSE or now.weekday() >= 5) and st.session_state.get("paper_settled") != now.date().isoformat():
        _start_settle(now)
        st.session_state["paper_settled"] = now.date().isoformat()


def _build_line() -> None:
    job = swing_jobs.status()
    c = st.columns([4, 1], vertical_alignment="center")
    with c[1]:
        if st.button("Find today's setups", icon=":material/refresh:", key="swing_backtest", width="stretch",
                     help="Reads every Nifty 500 share, finds today's setups and re-tests each strategy on 10 years: about 3 minutes, "
                          "in the background. Run it after the close."):
            st.session_state["reopen_swing"] = True
            if not swing_jobs.setups_backtest_start():
                st.warning("A swing job is already running.", icon=":material/hourglass_top:")

    @st.fragment(run_every=3 if job["running"] else None)
    def _line() -> None:
        j = swing_jobs.status()
        if j["running"]:
            st.progress(j["done"] / j["total"] if j["total"] else 0.0, text=f"Reading shares: {j['done']} of {j['total'] or '…'} ({j['current']})")
        elif j.get("error"):
            st.error(j["error"])
    with c[0]:
        _line()


def _setups_tab(picks: list[dict], records: dict) -> None:
    from stock_research.sidebar_tools import _copyable
    if not picks:
        st.caption("No setups saved yet: press Find today's setups after the close.")
        return
    st.markdown(f"**{len(picks)} setup{'s' if len(picks) != 1 else ''} on {picks[0]['day']}** among Nifty 500 leaders (strong uptrend, "
                "top 30% by 12-month return), shown for comparison only.")
    rows = []
    for p in picks:
        rec = records.get(f"setup:{p['strategy']}|{p['hold']}", {})
        new = (rec.get("periods") or {}).get("2023–today", {})
        rows.append({"Share": p["symbol"], "Strategy": ss.NAMES[p["strategy"]], "Entry": p["entry_ref"], "Stop": p["stop"],
                     "Target": p["target"], "Reward:risk": p["rr"], "Time limit": f"{p['hold']} days", "Quantity": p["quantity"],
                     "₹ at risk": p["at_risk"], "Trades (2023–)": new.get("n"), "Won (2023–)": new.get("win"),
                     "Average (2023–)": new.get("mean"), "Nifty, same days": new.get("nifty_mean"),
                     "Edge": "Yes" if rec.get("edge") else "No"})
    money, pct = st.column_config.NumberColumn(format="₹%.2f"), st.column_config.NumberColumn(format="percent")
    learn = st.column_config.ButtonColumn("Strategy", help="Click to learn this strategy, with a chart example", type="tertiary",
                                          on_click=_on_learn, args=("swing_picks_learn", [p["strategy"] for p in picks]),
                                          key="swing_picks_learn")
    _copyable(pd.DataFrame(rows), "swing_picks", [p["symbol"] for p in picks],
              column_config={"Strategy": learn, "Entry": money, "Stop": money, "Target": money,
                             "₹ at risk": st.column_config.NumberColumn(format="₹%.0f"),
                             "Won (2023–)": pct, "Average (2023–)": pct, "Nifty, same days": pct})
    if key := st.session_state.get("swing_learn"):
        with st.container(border=True):
            _learn(key, records, picks)
            if st.button("Close", icon=":material/close:", key="swing_learn_close"):
                st.session_state.pop("swing_learn", None)
                st.rerun()
    st.caption("Entry is the last close: an order placed after the close fills at the next open. Quantity risks 1% of the paper "
               "account at the stop, with at most the whole account in one trade. The record is each strategy on 10 years of Nifty 500 leaders "
               "with the paper-trading rules and costs; Edge means its average trade since 2023 beat Nifty's over the same days.")
    st.caption("These six are signals from traders, our own exit rule, lost money in our 10-year test. Their picks are no longer "
               "saved as paper trades; the ones already open finish by their own rules. See Tested strategies for published rules.")
    st.caption("Limits: only today's Nifty 500 shares were tested (companies that left the index are missing); daily prices cannot "
               "show whether the stop or the target came first on a day that touched both (the stop is counted). Not advice.")


def _on_learn(state_key: str, keys: list[str]) -> None:
    click = st.session_state.get(state_key)
    if click:
        st.session_state["swing_learn"] = keys[click["row"]]


def _learn(key: str, records: dict, picks: list[dict], where: str = "setups") -> None:
    """One strategy explained: plain words, why, the exact rule, the trade plan, a real chart example, its record and its traps."""
    from stock_research import market_data, swing_learn
    e = swing_learn.EXPLAIN[key]
    st.markdown(f"#### Learn: {ss.NAMES[key]}")
    st.markdown(f"**What it is.** {e['what']}\n\n**Why traders use it.** {e['why']}\n\n**The exact rule here.** {ss.RULES[key]}")
    st.markdown(f"**The trade plan.** {swing_learn.TITLE_PLAN}")
    ex = swing_learn.examples().get(key)
    if ex:
        df = market_data.load_prices(ex["symbol"])
        if df is not None and len(df):
            outcome = {"target": "hit the target", "stop": "hit the stop", "time": "ran out of time and was sold at the close"}.get(ex["reason"], ex["reason"])
            st.markdown(f"**A real example: {ex['symbol']} on {ex['day']}.** Bought at ₹{ex['entry']:,.2f}, stop ₹{ex['stop']:,.2f}, "
                        f"target ₹{ex['target']:,.2f}. It {outcome} on {ex['exit_day']} at ₹{ex['exit']:,.2f}: {ex['ret']:+.1%} after costs.")
            st.echarts_chart(swing_learn.chart(df, ex), height=360, key=f"learn_chart_{where}_{key}",            # the same strategy can be open in two places
                             alt=f"{ex['symbol']} price around its {ss.NAMES[key]} setup on {ex['day']}, with entry, stop and target lines")
    today = [p["symbol"] for p in picks if p["strategy"] == key]
    if today:
        st.caption(f"Today's {ss.NAMES[key]} picks: {', '.join(today)}.")
    new = ((records.get(f"setup:{key}|{ss.HOLD}") or {}).get("periods") or {}).get("2023–today") or {}
    if new.get("n"):
        st.markdown(f"**Its record since 2023 (10 days):** {new['n']:,} trades, won {new['win']:.0%}, average {_pct(new.get('mean'))} a "
                    f"trade against Nifty's {_pct(new.get('nifty_mean'))} over the same days.")
    mine = [t for t in paper.trades() if t["strategy"] == key and t["status"] == "closed"]
    if mine:
        st.markdown(f"**Your paper trades:** {len(mine)} closed, ₹{sum(t['pnl'] for t in mine):+,.0f} in all.")
    st.markdown(f"**When it goes wrong.** {e['wrong']}")


def _strategies_tab(records: dict, picks: list[dict]) -> None:
    name = st.pills("Strategy", [ss.NAMES[k] for k in ss.STRATEGIES], default=ss.NAMES["high52"], required=True, key="swing_learn_pick")
    _learn(next(k for k in ss.STRATEGIES if ss.NAMES[k] == name), records, picks, where="tab")


def _paper_tab() -> None:
    st.markdown(":orange-badge[:material/science: PAPER] Practice money: **not your real holdings**, and no orders are ever placed.")

    @st.fragment(run_every=3 if _settle_state["running"] else None)
    def _settle_line() -> None:
        if _settle_state["running"]:
            st.caption(":material/progress_activity: Updating prices and settling paper trades in the background (about half a "
                       "minute); reopen to see the results.")
        elif _settle_state["done"]:
            d = _settle_state["done"]
            st.caption(f"Settled at {_settle_state['at']}: {d['filled']} filled, {d['closed']} closed, {d['skipped']} skipped.")
    _settle_line()
    a = paper.account()
    c = st.columns(4)
    c[0].metric("Account value", f"₹{a['total']:,.0f}", f"{a['total'] / a['start'] - 1:+.2%}")
    c[1].metric("In open trades", f"₹{a['in_trades']:,.0f}", help="Each pick is its own trade sized for 1% risk, with no shared "
                "cash limit, so every pick is tested")
    c[2].metric("Open trades", a["open"])
    c[3].metric("Costs paid", f"₹{a['costs']:,.0f}")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        if st.button("Settle now", icon=":material/fact_check:", key="paper_settle",
                     help="Check waiting and open paper trades against real prices (today's only after 3:30 pm)."):
            done = paper.settle(now=_now())
            st.toast(f"Filled {done['filled']}, closed {done['closed']}, skipped {done['skipped']}.", icon=":material/fact_check:")
        if not paper.trades():                          # fixed once trades exist, so past results are never rewritten
            cash = st.number_input("Starting money (₹)", min_value=10_000, value=int(a["start"]), step=10_000, key="paper_start")
            if cash != int(a["start"]) and st.button("Set", key="paper_set_start"):
                paper.start(float(cash))
                st.rerun()
    ts = paper.trades()
    if not ts:
        st.caption("No paper trades yet.")
        return
    money = st.column_config.NumberColumn(format="₹%.2f")
    df = pd.DataFrame([{"Share": t["symbol"], "Strategy": ss.NAMES.get(t["strategy"], t["strategy"]), "Picked": t["day"],
                        "Status": t["status"], "Filled": t["fill_day"] or "", "Buy": t["fill_price"], "Stop": t["stop"],
                        "Target": t["target"], "Quantity": t["qty"], "Sold": t["exit_day"] or "", "Sell": t["exit_price"],
                        "Why": t["reason"] or "", "Costs": t["costs"], "Profit": t["pnl"]} for t in reversed(ts)])
    for col in ("Buy", "Sell", "Costs", "Profit"):          # numbers, so a blank is empty, not the word None
        df[col] = pd.to_numeric(df[col])
    st.dataframe(df,
                 placeholder="", hide_index=True, width="stretch",
                 column_config={"Buy": money, "Stop": money, "Target": money, "Sell": money, "Costs": money, "Profit": money})


def _nifty_since(day: str | None) -> float | None:
    from stock_research import market_data
    if not day:
        return None
    n = market_data.load_prices("^NSEI")
    if n is None or n.empty:
        return None
    n.index = pd.to_datetime(n.index)
    start = n[n.index >= pd.Timestamp(day)]
    return float(n["close"].iloc[-1] / start["open"].iloc[0] - 1) if len(start) else None   # from the first fill day's open, like the trades


def _report_tab() -> None:
    a = paper.account()
    closed = [t for t in paper.trades() if t["status"] == "closed"]
    first = min((t["fill_day"] for t in paper.trades() if t["fill_day"]), default=None)
    st.markdown(f"**Paper account {a['total'] / a['start'] - 1:+.2%}** since {first or 'the first trade'}; Nifty 50 over the same days "
                f"{_pct(_nifty_since(first))} (price only, without dividends).")
    if not closed:
        st.caption("No closed paper trades yet: they settle after each close.")
        return
    last = max(t["exit_day"] for t in closed)
    today = [t for t in closed if t["exit_day"] == last]
    st.markdown(f"**Closed on {last}:** {len(today)} trade{'s' if len(today) != 1 else ''}, ₹{sum(t['pnl'] for t in today):+,.0f}.")
    rows = []
    for key in ss.STRATEGIES:
        ts = [t for t in closed if t["strategy"] == key]
        if ts:
            rows.append({"Strategy": ss.NAMES[key], "Closed": len(ts), "Won": sum(t["pnl"] > 0 for t in ts) / len(ts),
                         "Average profit": sum(t["pnl"] for t in ts) / len(ts), "Total profit": sum(t["pnl"] for t in ts),
                         "Judge": "too few trades to judge" if len(ts) < swing.MIN_TRADES else "enough to judge"})
    st.dataframe(pd.DataFrame(rows), placeholder="", hide_index=True, width="stretch",
                 column_config={"Won": st.column_config.NumberColumn(format="percent"),
                                "Average profit": st.column_config.NumberColumn(format="₹%.0f"),
                                "Total profit": st.column_config.NumberColumn(format="₹%.0f")})
    st.caption(f"A strategy needs about {swing.MIN_TRADES} closed paper trades (too few trades to judge before that), usually 1 to 3 months.")


# ---------------------------------------------------------------- Tested strategies

SOURCES = {"rsi2": "Larry Connors & Cesar Alvarez, Short Term Trading Strategies That Work (2008). The effect behind it, sharp "
                   "short falls bouncing back, is replicated (Jegadeesh 1990, Lehmann 1990); the exact rules come from a course seller.",
           "momentum": "NSE's Nifty200 Momentum 30 index method, followed by real ETFs since 2020; momentum itself is the best-replicated "
                       "effect in markets (Jegadeesh & Titman 1993)."}
TESTED_NAMES = {"rsi2": "RSI(2) pullback", "momentum_pit": "Momentum (Nifty200 Momentum 30 rules, members of each date)",
                "momentum": "Momentum (Nifty200 Momentum 30 rules, today's members (biased))"}
UNRELIABLE = " (unreliable: prices missing for some members)"


@st.cache_data(ttl=600, show_spinner=False)
def _tested_frames() -> tuple[dict, pd.Series]:
    """Saved daily prices of the Nifty 200 and the Nifty 50 (no download)."""
    from stock_research import market_data, scanner
    every = market_data.load_prices_many([m["symbol"] for m in scanner.members("nifty200")])     # one read, not 200
    frames = {s: df.set_axis(pd.to_datetime(df.index)) for s, df in every.items() if df is not None and not df.empty}
    n = market_data.load_prices("^NSEI")
    return frames, (n.set_axis(pd.to_datetime(n.index))["close"] if n is not None and not n.empty else pd.Series(dtype=float))


@st.cache_data(max_entries=4, show_spinner=False)
def _fired(stamp: tuple) -> list[str]:
    """Shares whose RSI(2) pullback fired on the last close, worked out once per set of prices (`stamp`), not on every click."""
    from stock_research import tested
    frames, _ = _tested_frames()
    return sorted(s for s, df in frames.items() if len(df) >= tested.RSI2_MIN_DAYS and bool(tested.rsi2_signals(df).iat[-1]))


def _fired_now() -> list[str]:
    """_fired for exactly the prices the page shows now: new prices give a new stamp, so the list is never older than them."""
    frames, _ = _tested_frames()
    stamp = (len(frames), max((df.index[-1] for df in frames.values() if len(df)), default=None),
             sum(len(df) for df in frames.values()))
    return _fired(stamp)


def _tested_rows(rec: dict) -> list[dict]:
    rows = []
    for period in ("2016–2022", "2023–today"):
        r = (rec.get("rsi2") or {}).get("periods", {}).get(period) or {}
        rows.append({"Strategy": TESTED_NAMES["rsi2"], "Period": period, "Trades": r.get("n"), "Won": r.get("win"),
                     "Result": r.get("mean"), "Nifty, same days": r.get("nifty_mean"), "Worst fall": (rec.get("rsi2") or {}).get("worst"),
                     "Measured as": "average trade after charges"})
    for key in ("momentum_pit", "momentum"):
        for period in ("2016–2022", "2023–today"):
            m = (rec.get(key) or {}).get("periods", {}).get(period)
            if m is None:
                continue
            rows.append({"Strategy": TESTED_NAMES[key], "Period": period + (UNRELIABLE if m.get("unreliable") else ""),
                         "Trades": None, "Won": None, "Result": m.get("cagr"), "Nifty, same days": m.get("nifty_cagr"),
                         "Worst fall": m.get("worst"), "Measured as": "yearly return after charges"})
    return rows


def _official_table(rec: dict) -> None:
    years = (rec.get("momentum_official") or {}).get("years") or []
    if not years:
        return
    st.markdown("**Momentum, year by year, against the official Nifty200 Momentum 30 index** (total return, no charges, free-float "
                "weights; ours has charges and equal weights, so some gap is expected)")
    pct = st.column_config.NumberColumn(format="percent")
    st.dataframe(pd.DataFrame([{"Year": y["year"], "Ours": y["ours"], "Official index": y["official"], "Gap": y["gap"],
                                "Check": "check the test" if y["flag"] else ""} for y in years]),
                 placeholder="", hide_index=True, width="stretch", column_config={"Ours": pct, "Official index": pct, "Gap": pct})


def _tested_tab() -> None:
    from stock_research import tested
    st.markdown("Two **published** strategies, copied rule for rule with no tuning, and tested **once** on 10 years of Nifty 200 "
                "prices with Indian charges. Our test answers one question: do they survive Indian shares and costs?")
    for key, name in (("rsi2", TESTED_NAMES["rsi2"]), ("momentum", "Momentum (Nifty200 Momentum 30 rules)")):
        st.caption(f"**{name}** · {SOURCES[key]}")
    rec = tested.record()
    job = swing_jobs.status()
    if job["running"] and job["kind"] == "tested":
        st.info("Running the 10-year test: about a few minutes. Reopen the page to see it.", icon=":material/hourglass_top:")
    elif not rec:
        st.info("Not tested yet.", icon=":material/science:")
        if st.button("Run the 10-year test", icon=":material/play_arrow:", key="tested_run", type="primary"):
            swing_jobs.tested_start()
            st.rerun()
    if rec:
        pct = st.column_config.NumberColumn(format="percent")
        st.dataframe(pd.DataFrame(_tested_rows(rec)), placeholder="", hide_index=True, width="stretch",
                     column_config={"Won": pct, "Result": pct, "Nifty, same days": pct, "Worst fall": pct})
        for key in ("rsi2", "momentum_pit" if rec.get("momentum_pit") else "momentum"):
            ok = (rec.get(key) or {}).get("passed")
            (st.success if ok else st.warning)(f"{TESTED_NAMES[key]}: " + ("Passed: beat the Nifty after charges in both periods."
                                               if ok else "Did not survive Indian costs: it did not beat the Nifty in both periods."))
        st.caption(f"Tested {rec['rsi2']['at'][:10]}. RSI(2): pass needs a positive average trade that beats the Nifty over the same "
                   "days in both periods; its worst fall is the deepest drop of any trade while held. Momentum: pass needs a higher "
                   "return than the Nifty in both periods, judged on the members of each date; the biased row is shown only to see "
                   "how big the bias was.")
        pit = rec.get("momentum_pit") or {}
        if pit.get("missing") or any(p.get("unreliable") for p in (pit.get("periods") or {}).values()):
            st.caption(f"Momentum, members of each date: {len(pit.get('missing') or [])} past members have no prices on Yahoo; a period "
                       "where over 5% of a rebalance's members lack prices is marked unreliable: prices missing for some members.")
        _official_table(rec)
    frames, nifty = _tested_frames()
    st.markdown("#### RSI(2) pullback signals on the last close")
    fired = _fired_now()
    st.markdown(", ".join(fired) if fired else "None on the last close.")
    st.markdown("#### Momentum paper portfolio")
    _momentum(frames, nifty)
    st.caption("Limits: RSI(2) was tested on today's index members only (companies that left the index, often the losers, are missing), so "
               "it looks somewhat better than reality; momentum is tested on the members of each date. Momentum here uses equal weight, not NSE's free-float weights, and can "
               "crash when markets rebound sharply. RSI(2) has no stop, so a rare loss can be large. Results are before tax. This is "
               "research, not advice: I am not a licensed advisor.")


def _momentum(frames: dict, nifty: pd.Series) -> None:
    from stock_research import tested
    if frames:
        tested.momentum_check(frames, _now())
    status = tested.momentum_status(frames, nifty)
    if not status:
        st.caption("A paper portfolio of the 30 best-scored Nifty 200 shares (₹10 lakh of paper money, equal amounts), rebalanced on the last trading "
                   "day of June and December, as NSE does (scores from prices up to the end of May and November). Not your real holdings; no orders are placed.")
        if frames and st.button("Start the momentum portfolio", icon=":material/rocket_launch:", key="momentum_start"):
            tested.momentum_start(frames, _now())
            st.rerun()
        return
    with st.container(horizontal=True):
        st.metric("Value", f"₹{status['value']:,.0f}", f"{status['ret']:+.2%}")
        st.metric("Nifty since the start", _pct(status["nifty_ret"]))
        st.metric("Next rebalance", status["next_rebalance"])
    st.markdown(f"Started {status['started']}: {_pct(status['ret'])} against the Nifty's {_pct(status['nifty_ret'])}. "
                f"₹{status['cash']:,.0f} is cash (whole shares only).")
    st.dataframe(pd.DataFrame([{"Share": h["symbol"], "Quantity": h["qty"], "Bought at": h["price"], "Bought on": h["day"],
                                "Last close": h["last"], "Gain": h["gain"]} for h in status["holdings"]]),
                 placeholder="", hide_index=True, width="stretch",
                 column_config={"Bought at": st.column_config.NumberColumn(format="₹%.2f"),
                                "Last close": st.column_config.NumberColumn(format="₹%.2f"),
                                "Gain": st.column_config.NumberColumn(format="percent")})


def render_swing() -> None:
    """The whole page."""
    picks = swing_jobs.picks()
    _settle_daily()
    _build_line()
    records = _records()
    t_tested, t_setups, t_learn, t_paper, t_report = st.tabs(["Tested strategies", "Setups", "Strategies", "Paper trades",
                                                              "How did the app do"])
    with t_tested:
        _tested_tab()
    with t_setups:
        _setups_tab(picks, records)
    with t_learn:
        _strategies_tab(records, picks)
    with t_paper:
        _paper_tab()
    with t_report:
        _report_tab()
