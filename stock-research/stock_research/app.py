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


from stock_research.sidebar_tools import (  # noqa: F401
    _reading_tool,
    _discover_dialog, CALL_STYLE, COLOUR_DOT, SLABS, TAX_SLABS, _action_text, _check_ledger, _holdings_dialog, _industry_view, _ipo_build_status, _ipo_closed, _ipo_detail, _ipo_dialog, _ipo_issues, _ipo_recent, _my_journal, _my_money, _scan_status, _scanner_dialog, _slab, _track_record, health_text, horizon_label)
from stock_research.product_views import (  # noqa: F401
    _fund_view, _listed_view, _log, _rank_block, _scheme_view)
from stock_research.card_view import (  # noqa: F401  the share card lives in card_view.py
    CHECK_ABOUT, DECISION_NOTE, GROUP_WORD, HORIZON_PICK, NUMS, OFFICIAL_ICON, PLAIN_METRIC, PLAIN_REASON, RISK_HINT, RISK_LABEL, SIGNAL, TONE_ICON, VERDICT, _ago, _amt, _at_a_glance, _before_you_decide, _call_box, _card_bars, _checklist_block, _first_sentence, _giving_back, _health_block, _horizons, _invest_block, _live_prices, _money, _news_and_filings, _news_block, _news_mood, _note_decision, _official_block, _official_counts, _official_summary, _plain, _price_block, _price_head, _quote, _sig_box, _simple_verdict, _sizing_form, _verdict_box, clean_headline, dur, next_step, plain_reasons, render_card)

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
    exact = st.session_state.pop("open_exact", None)          # clicked in a list: that very fund or scheme, no question
    hit = next((m for m in online if exact and m["payload"].get(exact[0]) == exact[1]), None)
    if hit:
        _choose(t["id"], hit)
    elif online and online[0]["category"] == "listed" and online[0]["payload"]["symbol"].upper() == text.strip().upper():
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


# The new tax regime (the default from FY 2025-26). Old-regime slabs (0, 5, 20, 30%) are all in this list too.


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
            if st.button("Find investments", icon=":material/travel_explore:", key="open_discover", width="stretch",
                         help="The best names right now in mutual funds, ETFs, REITs and InvITs, bonds (A to AAA) and government schemes"):
                _discover_dialog()
            _reading_tool()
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
        from stock_research import sources
        st.caption("Data sources this session (as of the last result shown):")
        st.markdown("  \n".join(sources.lines()))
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
