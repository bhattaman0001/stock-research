"""The practice page: Plan a trade each day (3 intraday shares with every strategy's plan, and every RSI(2) pullback signal, locked), the app paper-trades
every plan by itself, then the Scoreboard and the Month review. Practice only; not your real holdings; never places orders."""

from datetime import datetime

import pandas as pd
import streamlit as st

from stock_research import intraday, practice, swing_jobs, swing_setups as ss

STATUS = {"waiting": "Waiting", "no_data": "Waiting for prices", "no_prices": "No prices that day", "open": "Bought, holding", "not_triggered": "Entry never came",
          "no_setup": "No setup today", "target": "Target hit", "stop": "Stopped out", "time": "Sold at 3:15",
          "gap_skip": "Skipped: opened past a level",
          "rule_exit": "Sold: closed above its 5-day average", "too_dear": "Too dear for 10% of the account"}


RSI2_RULE = "Bought at the close when above its 200-day average with 2-day RSI under 5; sold at the first close above its 5-day average"


def _now() -> datetime:
    return datetime.now()


def _plan_today(now: datetime) -> dict:
    return practice.plan_today(now, late_ok=True)


def _r(x, fmt="{:,.2f}") -> str:
    return "–" if x is None else fmt.format(x)


def _rows(ps: list[dict]) -> pd.DataFrame:
    out = []
    for p in ps:
        pl, res = p["plan"], p["result"] or {}
        intra = p["kind"] in ("intraday", "experiment")
        base, _, f = p["strategy"].partition("+")
        rule = (intraday.RULES[base] + (f" With the {practice.EXP_LABEL[f]}." if f else "") if intra
                else RSI2_RULE if p["strategy"] == "rsi2" else f"Buy at the open; hold up to {pl.get('hold', 10)} trading days")
        out.append({"Share": p["symbol"],
                    "Strategy": practice.strategy_name(p["kind"], p["strategy"]),
                    "Entry rule": rule,
                    "Stop": res.get("stop") or pl.get("stop"), "Target": res.get("target") or pl.get("target"),
                    "Quantity": res.get("qty") or pl.get("qty") or pl.get("quantity"),
                    "Status": STATUS.get(p["status"], p["status"]),
                    "Exit": res.get("exit"),
                    "Entry": res.get("entry") or pl.get("level") or pl.get("entry_ref"),     # the planned buy price until bought
                    "Result ₹": res.get("pnl") if p["status"] in practice.CLOSED else None,
                    "R": res.get("r"),
                    "Latest": f"{res['last']:,.2f} at {res['last_time']}" if res.get("last") else "–"})
    df = pd.DataFrame(out)
    for col in ("Stop", "Target", "Entry", "Exit", "Result ₹", "R"):              # numbers: an empty cell shows blank, not "None"
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
    return df


def _table(ps: list[dict], key: str) -> None:
    from stock_research.sidebar_tools import _copyable
    df = _rows(ps)
    money = st.column_config.NumberColumn(format="%.2f")
    _copyable(df, key, list(df["Share"]) if len(df) else [],
              column_config={"Stop": money, "Target": money, "Entry": money, "Exit": money,
                             "Result ₹": st.column_config.NumberColumn(format="₹%.0f"), "R": st.column_config.NumberColumn(format="%.2f")})


def _settle(now: datetime) -> dict:
    return practice.settle(now)


def _plans_tables(ps: list[dict], where: str) -> None:
    for kind, title in (("intraday", "Intraday: bought and sold the same day"),
                        ("swing", "Swing: RSI(2) pullback, held until it closes above its 5-day average")):
        st.markdown(f"#### {title}")
        rows = [p for p in ps if p["kind"] == kind]
        if kind == "swing" and not rows:
            st.caption("No RSI(2) signal on the last close, so no swing trade for this day.")
        else:
            _table(rows, f"practice_{where}_{kind}")
    exp = [p for p in ps if p["kind"] == "experiment"]
    if exp:
        with st.expander(f"Experiments ({len(exp)} paper plans, tested: still losing)"):
            st.caption("The course's ideas that lost money in their 60-day test, practised live to see how they behave: each buy "
                       "strategy with the volume filter, the trend filter or the skip under 1:1, and the six shorts on down-trend "
                       "days. Kept apart: they do not change the plans or the scores above.")
            _table(exp, f"practice_{where}_experiment")


@st.fragment(run_every=10)
def _today() -> None:
    """The next session's plans (or the Plan a trade button for it), then the results of the last planned day before it."""
    now = _now()
    day = practice.next_session(now)
    ps = practice.plans(day)
    if ps:
        st.markdown(f"**Plans for {day:%a %d %b}** · checked every 10 seconds while the app is open in market hours; "
                    "if it was closed, the day's prices are replayed when you open it.")
        _plans_tables(ps, "next")
        st.caption("Entry is the planned buy price until the plan buys, then the real price paid. RSI(2) plans are bought at the "
                   "close the signal fired, with 10% of the account and no stop (R counts ₹1 per 1% of the account). Opening range, VWAP and gap-and-go get their numbers "
                   "from the day's own prices, after 9:30 or 10:00.")
    else:
        st.markdown(f"**Plan for {day:%a %d %b}.** One click records the last day's results in the scoreboard, then picks 3 "
                    "shares for intraday and every Nifty 200 share whose RSI(2) pullback fired (there may be none), and locks every plan. The app paper-trades them by itself.")
        if now.date() == day and now.time() >= practice.OPEN:
            st.warning("The market has opened: plans made now are marked late, and the morning's moves still count.")
        if st.button("Plan a trade", icon=":material/event_available:", key="plan_trade", type="primary"):
            with st.spinner("Recording the last day, updating Nifty 100 prices and picking the shares (about half a minute)..."):
                try:
                    _settle(now)
                    _plan_today(now)
                except ValueError as e:
                    st.warning(str(e))
            st.rerun(scope="fragment")                     # the whole app would close this window
    before = [d["day"] for d in practice.days() if d["day"] < day.isoformat()]
    if before:
        last = datetime.fromisoformat(before[-1]).date()
        st.divider()
        st.markdown(f"### Results for {last:%a %d %b}")
        _plans_tables(practice.plans(last), "last")


def _scoreboard() -> None:
    every, replay = practice.scoreboard(), practice.replay_record()
    board = [r for r in every if r["kind"] != "experiment"]
    st.dataframe(pd.DataFrame([{
        "Type": r["kind"].title(), "Strategy": practice.strategy_name(r["kind"], r["strategy"]),
        "R:R": f"{r.get('rr', 2.0):g}R", "Plans": r["plans"], "Entered": r["triggered"], "Closed trades": r["trades"], "Win %": r["win_pct"],
        "Average R": r["avg_r"], "Worst R": r["worst_r"], "Kept to plan %": r["kept_pct"], "Result ₹": r["pnl"],
        "60-day test (avg R)": (replay.get(r["strategy"]) or {}).get("avg_r")
        if r["kind"] == "intraday" and r.get("rr", intraday.RR) == intraday.RR else None,       # that test ran at 2R
        "Judge": r["judge"]} for r in board]), placeholder="", hide_index=True, width="stretch",
        column_config={"Win %": st.column_config.NumberColumn(format="percent"),
                       "Kept to plan %": st.column_config.NumberColumn(format="percent"),
                       "Average R": st.column_config.NumberColumn(format="%.2f"), "Worst R": st.column_config.NumberColumn(format="%.2f"),
                       "60-day test (avg R)": st.column_config.NumberColumn(format="%.2f"),
                       "Result ₹": st.column_config.NumberColumn(format="₹%.0f")})
    st.caption("R = the result divided by the money the plan risked: +2 R is a full target, about −1 R a stop. Average R after "
               f"charges is what matters. Under {practice.MIN_JUDGE} closed trades a strategy is too few trades to judge. "
               "2R and 3R results are kept apart: 3R targets began with Door 2.")
    exp = [r for r in every if r["kind"] == "experiment"]
    if exp:
        st.markdown("#### Experiments (tested: still losing)")
        st.dataframe(pd.DataFrame([{
            "Strategy": intraday.NAMES[r["strategy"].partition("+")[0]],
            "Filter": practice.EXP_LABEL.get(r["strategy"].partition("+")[2], "short, down-trend days only"),
            "Plans": r["plans"], "Closed trades": r["trades"], "Win %": r["win_pct"], "Average R": r["avg_r"],
            "Worst R": r["worst_r"], "Result ₹": r["pnl"]} for r in exp]), placeholder="", hide_index=True, width="stretch",
            column_config={"Win %": st.column_config.NumberColumn(format="percent"),
                           "Average R": st.column_config.NumberColumn(format="%.2f"),
                           "Worst R": st.column_config.NumberColumn(format="%.2f"),
                           "Result ₹": st.column_config.NumberColumn(format="₹%.0f")})
        st.caption("Kept apart from the strategies above: these lost money in their 60-day test and are watched live, on paper.")
    every = practice.plans()
    if every:
        kind = st.segmented_control("Show", ["Intraday", "Swing"], default="Intraday", key="practice_kind") or "Intraday"
        with st.expander(f"Every plan so far ({len(every)})"):
            df = _rows([p for p in every if p["kind"] == kind.lower()])
            df.insert(0, "Day", [p["day"] for p in every if p["kind"] == kind.lower()])
            st.dataframe(df, placeholder="", hide_index=True, width="stretch")
    _history_note()
    _picker()
    _search()
    _course()


RUN_NAMES = {"baseline": "Today's rules", "volume": "+ volume", "trend": "+ trend", "skip": "+ skip under 1:1",
             "shorts": "Shorts (down-trend days)", "long_all": "All three filters", "all": "All filters, longs and shorts"}
REMIND_DAYS = 30


def _history_note() -> None:
    """What the years of outside intraday history added (Plan 19): one line per source's latest import."""
    from stock_research import history
    latest = {}
    for r in history.runs():
        latest.setdefault(r["source"], r)
    if not latest:
        return
    st.markdown("#### Intraday history")
    names = {"nifty": "Nifty 50, 1-minute (technovusin)", "shares": "F&O shares, 1-minute (aeron7)"}
    for src, r in latest.items():
        left = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in r["left_out"].items()) or "none"
        per = f"{r['period'][0]} to {r['period'][1]}" if r.get("period") else "no days"
        st.caption(f"{names.get(src, src)}: {r['symbols']} symbols, {r['days_kept']:,} days kept ({per}); left out: {left}; "
                   f"{len(r['splits'])} stretch{'es' if len(r['splits']) != 1 else ''} put on our daily prices' basis (dividends "
                   "and splits: our daily prices are adjusted for both, so the bars must be too). "
                   f"Imported {r['at'][:10]}.")
    st.caption("History files come from public GitHub repos whose sources aren't named; each day is checked against our "
               "daily prices and left out if it disagrees. No share bars exist from Mar 2023 to Sep 2026. Personal research "
               "only, never shared. This is research, not advice: I am not a licensed advisor.")


def _days_used(rec: dict) -> None:
    if rec.get("periods"):
        st.caption("Days used: " + ", ".join(f"{a} to {b}" for a, b in rec["periods"]) + ". Missing stretches are not filled in.")


GROUP_NAMES = {"picker": "Picker", "random": "Random (median of 200)", "all": "All shares"}
RULE_NAMES = {"range": "1.5–4% daily range", "setup": "Setup forming first", "turnover": "Most rupees traded",
              "sector": "One per sector"}


def _picker() -> None:
    """Is the picker any good? A run button, a monthly reminder, the groups, its rank among random picks, one rule off."""
    from stock_research import picker_test
    st.markdown("#### Is the picker any good?")
    rec = picker_test.record()
    job = swing_jobs.status()
    if job["running"] and job["kind"] == "picker":
        st.info("Running the picker test on the saved 5-minute prices of the Nifty 100 (a few minutes). Reopen to see it.",
                icon=":material/hourglass_top:")
    else:
        if job.get("error") and job["kind"] == "picker":
            st.error(f"The picker test could not finish: {job['error']}. Try again later.", icon=":material/error:")
        if rec and (_now() - datetime.fromisoformat(rec["at"])).days > REMIND_DAYS:
            st.info(f"The picker was last tested on {rec['at'][:10]}, over 30 days ago: enough new days for a fresh check.",
                    icon=":material/event_repeat:")
        if st.button("Test the picker" if not rec else "Run it again", icon=":material/science:", key="picker_run"):
            swing_jobs.picker_start()
            st.rerun()
    if not rec:
        st.caption("Compares the 3 shares picked each morning with 200 random draws of 3 Nifty 100 shares, with all shares, and "
                   "with each of the picker's rules switched off, using the same intraday rules.")
        return
    num = st.column_config.NumberColumn(format="%.2f")
    pct = st.column_config.NumberColumn(format="percent")
    g = rec["groups"]
    st.dataframe(pd.DataFrame([{"Group": GROUP_NAMES[k], "Avg R": g[k]["avg_r"], "Trades": g[k]["trades"],
                                "Win rate": g[k]["win_rate"]} for k in GROUP_NAMES]),
                 hide_index=True, width="stretch", placeholder="", column_config={"Avg R": num, "Win rate": pct})
    verdict = rec["verdict"]
    if verdict == "not enough days yet":
        st.markdown(f"**Verdict: not enough days yet ({rec['days']} days; needs 40 days and 100 picker trades).**")
    else:
        st.markdown(f"**Verdict: {verdict}.** The picker did better than {rec['beats']:.0%} of random picks.")
    st.dataframe(pd.DataFrame([{"Rule switched off": RULE_NAMES[r], "Avg R": g[f"off_{r}"]["avg_r"],
                                "Trades": g[f"off_{r}"]["trades"], "Note": "this rule hurts" if r in rec["hurts"] else ""}
                               for r in RULE_NAMES]),
                 hide_index=True, width="stretch", placeholder="", column_config={"Avg R": num})
    st.caption(f"Tested {rec['at'][:10]} on {rec['days']} days of saved 5-minute prices, split in two halves at "
               f"{rec['split_day']}, with the 6 live long rules, charges and slippage. Passed: 40+ days and 100+ trades, above "
               "the median random pick in both halves and better than 80% of random picks. 'This rule hurts': switching it off "
               "raised the average by more than 0.02 R. Limits: a few months is a short sample; today's Nifty 100 on the app's own days, "
               "the F&O shares that traded then on history days; all groups share the same market days. The live picker does not change from this test. This is "
               "research, not advice: I am not a licensed advisor.")
    _days_used(rec)


CHANGE_NAMES = {"rr3": "Target 3R instead of 2R", "morning": "No new entries after 11:00", "orb30": "30-minute opening range",
                "breakeven": "Stop to entry at +1R", "nifty_dir": "Only with the Nifty's direction",
                "vix_skip": "Skip quiet days (VIX below its average)", "best_only": "Only rules that earn before charges"}
NEW_NAMES = {"boll": "Bollinger Band reversal", "rsi": "RSI reversal", "candle": "Hammer / shooting star",
             "pairs": "Pair trades (6 same-sector pairs)"}


def _search() -> None:
    """Can the intraday rules be fixed? Where they lose, seven fixed changes and four new strategies, judged on unseen days."""
    from stock_research import rules_search
    st.markdown("#### Can the intraday rules be fixed?")
    rec = rules_search.record()
    job = swing_jobs.status()
    if job["running"] and job["kind"] == "search":
        st.info("Running the rules search on the saved 5-minute prices of the Nifty 100 (several minutes). Reopen to see it.",
                icon=":material/hourglass_top:")
    else:
        if job.get("error") and job["kind"] == "search":
            st.error(f"The rules search could not finish: {job['error']}. Try again later.", icon=":material/error:")
        if rec and (_now() - datetime.fromisoformat(rec["at"])).days > REMIND_DAYS:
            st.info(f"The rules search was last run on {rec['at'][:10]}, over 30 days ago: enough new days for a fresh check.",
                    icon=":material/event_repeat:")
        if st.button("Run the rules search" if not rec else "Run it again", icon=":material/science:", key="search_run"):
            swing_jobs.search_start()
            st.rerun()
    if not rec:
        st.caption("Finds where today's intraday rules lose money, then tests seven fixed changes and four new strategies "
                   "(Bollinger, RSI and candlestick reversals, and pair trades) on days they were never chosen on.")
        return
    num = st.column_config.NumberColumn(format="%.2f")
    pa = {k: v or ["—", "—"] for k, v in rec["parts"].items()}              # a part with no days (very few saved days)
    st.markdown(f"**Where the loss comes from** (choosing days, {pa['choose'][0]} to {pa['choose'][1]})")
    st.dataframe(pd.DataFrame([{"Rule": intraday.NAMES.get(k, k), "Trades": v["trades"], "Avg R": v["avg_r"],
                                "Avg R before charges": v["avg_r_gross"], "Targets": v["exits"]["target"],
                                "Stops": v["exits"]["stop"], "15:15 exits": v["exits"]["time"],
                                **{f"Avg R {w}": v["windows"][w] for w in v["windows"]}} for k, v in rec["breakdown"].items()]),
                 hide_index=True, width="stretch", placeholder="",
                 column_config={c: num for c in ["Avg R", "Avg R before charges"] + [f"Avg R {w}" for w, *_ in rules_search.WINDOWS]})
    base = rec["base"]["choose"]["avg_r"]
    st.markdown(f"**Seven changes, each alone** (today's rules on the choosing days: {base:.2f} R)" if base is not None
                else "**Seven changes, each alone**")
    st.dataframe(pd.DataFrame([{"Change": CHANGE_NAMES[c], "Avg R (first half)": v["avg_r"], "Trades": v["trades"],
                                "Helped": "yes" if v["helped"] else "no"} for c, v in rec["changes"].items()]),
                 hide_index=True, width="stretch", placeholder="", column_config={"Avg R (first half)": num})
    comb = rec["combined"]
    if comb:
        st.markdown(f"**Combined version** ({', '.join(CHANGE_NAMES[c] for c in comb['recipe'])}): check part "
                    f"{_r(comb['check']['avg_r'])}, final part {_r(comb['final']['avg_r'])} — **{comb['verdict']}**.")
    else:
        st.markdown("**Combined version:** no change helped on the choosing days, so there is nothing to combine.")
    st.markdown("**Four new strategies**")
    st.dataframe(pd.DataFrame([{"Strategy": NEW_NAMES[k], "Trades (first half)": v["choose"]["trades"],
                                "Avg R (first half)": v["choose"]["avg_r"], "Avg R (check)": v["check"]["avg_r"],
                                "Avg R (final)": v["final"]["avg_r"], "Verdict": v["verdict"]} for k, v in rec["new"].items()]),
                 hide_index=True, width="stretch", placeholder="",
                 column_config={c: num for c in ("Avg R (first half)", "Avg R (check)", "Avg R (final)")})
    if rec["verdict"] == "nothing passed":
        st.warning("No intraday change made money after charges. Intraday practice stays as a learning exercise.",
                   icon=":material/info:")
    elif rec["verdict"] == "not enough days yet":
        st.info(f"Not enough days yet ({rec['days']} days; needs {rules_search.MIN_DAYS}).", icon=":material/hourglass_empty:")
    else:
        st.success(f"{_verdict_text(rec['verdict'])}. It would start as a live paper experiment first; only 30 live trades can "
                   "confirm it.", icon=":material/check_circle:")
    st.caption(f"Run {rec['at'][:10]} on {rec['days']} days of saved 5-minute prices. Days split in order: choosing "
               f"{pa['choose'][0]}–{pa['choose'][1]}, check {pa['check'][0]}–{pa['check'][1]}, final {pa['final'][0]}–"
               f"{pa['final'][1]}. Changes and strategies were fixed before the first run. Passed: 100+ trades on the choosing "
               "days and money made after charges on both the check and final parts (the combined version must also beat "
               "today's rules on both). Limits: each check part is only a few weeks; pair trades and shorts assume the broker "
               "lets you short every share for the day, and a broker may not allow every share; inside one 5-minute bar the "
               "order of high and low is unknown, so the stop is counted first. This is research, not advice: I am not a "
               "licensed advisor.")
    _days_used(rec)


def _verdict_text(v: str) -> str:
    """'passed: boll, combined' in the page's own words."""
    names = NEW_NAMES | {"combined": "Combined version"}
    head, _, keys = v.partition(": ")
    return f"{head.capitalize()}: " + ", ".join(names.get(k, k) for k in keys.split(", ")) if keys else v.capitalize()


def _r(x):
    return "—" if x is None else f"{x:+.2f} R"


def _course() -> None:
    """The course-ideas test: a run button, a monthly reminder, and the results of the seven runs."""
    from stock_research import swing_jobs
    st.markdown("#### Test of the course's ideas")
    rec = practice.course_record()
    job = swing_jobs.status()
    if job["running"] and job["kind"] == "course":
        st.info("Running the course-ideas test on the saved 5-minute prices of the Nifty 100, plus Yahoo's latest (a few minutes). "
                "Reopen to see it.", icon=":material/hourglass_top:")
    else:
        if job.get("error") and job["kind"] == "course":
            st.error(f"The course-ideas test could not finish: {job['error']}. Try again later.", icon=":material/error:")
        if rec:
            age = (_now() - datetime.fromisoformat(rec["at"])).days
            if age > REMIND_DAYS:
                st.info(f"Last tested on {rec['at'][:10]}, over 30 days ago: about 20 new trading days have arrived since, "
                        "enough for a fresh check.", icon=":material/event_repeat:")
        if st.button("Run the course-ideas test" if not rec else "Run it again", icon=":material/science:", key="course_run"):
            swing_jobs.course_start()
            st.rerun()
    if not rec:
        st.caption("Tests volume confirmation, a trend filter, skipping trades whose reward can't reach 1:1, and short selling, "
                   "each against today's rules.")
        return
    rows = []
    short_of = {v: s for s, v in practice._BASE.items()}
    for run in practice.RUNS:
        for k in intraday.STRATEGIES:
            r = rec["runs"][run][k]
            rows.append({"Run": RUN_NAMES[run], "Strategy": intraday.NAMES[short_of[k] if run == "shorts" else k],
                         "Trades": r["trades"], "Average R (first half)": r["first"]["avg_r"],
                         "Average R (second half)": r["second"]["avg_r"], "Average R": r["avg_r"], "Worst R": r["worst_r"],
                         "Verdict": "baseline" if run == "baseline" else rec["verdict"][run][k]})
    num = st.column_config.NumberColumn(format="%.2f")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", placeholder="",
                 column_config={c: num for c in ("Average R (first half)", "Average R (second half)", "Average R", "Worst R")})
    st.caption(f"Tested {rec['at'][:10]} on the saved 5-minute prices ({rec['days']} trading days, from Yahoo; the app saves every day "
               f"after the close so this grows past Yahoo's 60), split in two halves at "
               f"{rec['split_day']}). Passed: at least {practice.MIN_COURSE_TRADES} trades, an average R above today's rules in "
               "both halves (shorts: no baseline), and above zero in both halves, so it makes money after charges. 'Still "
               "losing': less bad than today's rules but still losing money. Rules were fixed before the test. Limits: a few months is a short "
               "sample; Yahoo's volume can be missing; the test assumes every short can be placed (brokers may not lend every "
               "share); today's Nifty 100 on the app's own days, and the F&O shares that traded then on history days. Practice plans do not change unless you choose. This is research, not "
               "advice: I am not a licensed advisor.")
    _days_used(rec)


def _swing_record(key: str) -> float | None:
    if key == "rsi2":                                     # its 10-year test on Nifty 200 shares
        from stock_research import tested
        return ((tested.record().get("rsi2") or {}).get("periods", {}).get("2023–today") or {}).get("mean")
    for r in swing_jobs.stats_rows():
        if r["key"] == f"setup:{key}|{ss.HOLD}":
            return ((r["stats"].get("periods") or {}).get("2023–today") or {}).get("mean")
    return None


def _review() -> None:
    m, replay = practice.month(), practice.replay_record()
    st.markdown(f"**Day {m['planned_days']} of {m['of']}.** The review is complete after {m['of']} planned days; until then the "
                "verdicts are early.")
    rows = []
    for r in [r for r in practice.scoreboard() if r["kind"] != "experiment"]:
        if r["kind"] == "intraday":                      # the 60-day test ran at 2R: a 3R row has no longer test yet
            ref = (replay.get(r["strategy"]) or {}).get("avg_r") if r.get("rr", intraday.RR) == intraday.RR else None
        else:
            ref = _swing_record(r["strategy"])
        rows.append({"Type": r["kind"].title(), "Strategy": practice.strategy_name(r["kind"], r["strategy"]),
                     "R:R": f"{r.get('rr', 2.0):g}R",
                     "Verdict": practice.verdict(r, ref), "Rests on": f"{r['trades']} trades", "Average R": r["avg_r"]})
    rows.sort(key=lambda x: -(x["Average R"] if x["Average R"] is not None else -9))
    st.dataframe(pd.DataFrame(rows), placeholder="", hide_index=True, width="stretch",
                 column_config={"Average R": st.column_config.NumberColumn(format="%.2f")})
    st.caption("Worked sensibly: positive average R over at least 15 trades, no loss beyond its plan, and its longer test agrees "
               "(60 days for intraday, 10 years for swing). Promising: positive but fewer trades, or the longer test disagrees. "
               "Did not work: average R at or below zero, or a loss beyond its plan.")
    st.info("Before real money: start with the one strategy that worked sensibly, risk no more per trade than in practice, and "
            "remember a month is a small sample and real fills can be worse. Yahoo's minute prices are a few minutes late; inside "
            "one bar the order of high and low is unknown, so the stop is counted first. SEBI found most retail intraday traders "
            "lose money (2023). This is practice, not advice: I am not a licensed advisor.")


def _options_tab() -> None:
    """Nifty options, only buying: the estimated test, then (only if it passed) live paper trades at NSE's real prices."""
    from stock_research import options, swing_jobs
    S = options.SETTINGS
    st.markdown("**Nifty options, only buying.** Up signal: buy the at-the-money call. Down signal: buy the put. One lot "
                f"({S['LOT']} units), sold the same day by 3:15 pm, at most {S['MAX_TRADES']} trades a day and ₹{S['MAX_PREMIUM']:,.0f} "
                f"per trade, in a separate ₹{S['ACCOUNT']:,.0f} paper account. The most a trade can lose is the premium paid.")
    job = swing_jobs.status()
    if job["running"] and job["kind"] == "options":
        st.info("Running the estimated test on the saved Nifty prices (a minute or two). Reopen to see it.",
                icon=":material/hourglass_top:")
    elif job.get("error") and job["kind"] == "options":
        st.error(f"The estimated test could not finish: {job['error']}.", icon=":material/error:")
    est = options.estimated_record()
    if st.button("Run the estimated test" if not est else "Run it again", icon=":material/science:", key="options_test"):
        swing_jobs.options_start()
        st.rerun()
    if est:
        st.markdown(f"**Estimated test (estimated, not real option prices):** {est.get('trades', 0)} trades over {est.get('days')} "
                    f"days, average {(est.get('avg_r') or 0):+.2f} R (first half {((est.get('first') or {}).get('avg_r') or 0):+.2f}, "
                    f"second half {((est.get('second') or {}).get('avg_r') or 0):+.2f}); {est.get('skipped', 0)} skipped as too dear. "
                    f"Verdict: **{est.get('verdict')}**.")
        _days_used(est)
    if est.get("verdict") != "passed":
        st.caption("Live practice is off: it starts only when the estimated test passes (at least 30 trades, average R above zero "
                   "in both halves).")
    else:
        a = options.account()
        st.markdown(f"**Live paper account:** ₹{a['value']:,.0f} ({a['closed']} closed, {a['open']} open).")
        rows = [{"Day": t["day"], "Signal": t["strategy"], "Option": f"{t['strike']} {t['kind']}", "Expiry": t["expiry"],
                 "Bought": t["premium_in"], "Sold": t["premium_out"], "Result ₹": t["pnl"], "R": t["r"], "Status": t["status"]}
                for t in reversed(options.trades())]
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", placeholder="")
        sb = options.scoreboard()
        st.caption(f"Live verdict after {sb['trades']} closed trades: {sb['verdict']} (needs 30).")
    st.caption("Estimated prices use the standard Black–Scholes formula with India VIX; real premiums can differ, especially "
               "around news. Live prices come from NSE's public option chain and are saved as they are read; when NSE can't be "
               "read, a trade waits rather than use a made-up price. Only buying: options are never sold (written). Most option "
               "buyers lose, because an option loses value every day the market doesn't move enough; SEBI found about 9 in 10 "
               "individual F&O traders lost money. This is practice, not advice: I am not a licensed advisor.")


def render_practice() -> None:
    st.caption("PRACTICE ONLY: paper trades, not your real holdings. The app never places orders.")
    today, board, review, opts = st.tabs(["Today", "Scoreboard", "Month review", "Nifty options"])
    with today:
        _today()
    with board:
        _scoreboard()
    with review:
        _review()
    with opts:
        _options_tab()
