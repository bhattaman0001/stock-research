"""The share card: price, health, worth, the verdict box and its bars. Split out of app.py."""

import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
import pandas as pd
import streamlit as st
from stock_research import assistant, bond_research, config, fixed_income, llm, market_data, news, portfolio, products, research, storage

# ---------------------------------------------------------------- small building blocks

DECISION_NOTE = ("Figures come from free public sources (Yahoo Finance, Google News, AMFI, NSE) and can be wrong or late: check the date on each "
                 "before acting.")
SIGNAL = {   # level: (css code, word, badge colour, icon)
    2: ("p2", "Strong", "green", ":material/check_circle:"),
    1: ("p1", "Mild", "green", ":material/thumb_up:"),
    0: ("n0", "", "gray", ":material/info:"),
    -1: ("m1", "Mild", "orange", ":material/warning:"),
    -2: ("m2", "Strong", "red", ":material/report:"),
}


def _sig_box(level: int):
    """A container shaded for this level. Keys only need to be unique within one run."""
    n = st.session_state["_sig_n"] = st.session_state.get("_sig_n", 0) + 1
    return st.container(key=f"sig-{SIGNAL[level][0]}-{n}")



def _note_decision(kind: str, ident: str, name: str, price: float | None, app_call: str, app_hold: str = "", key: str = "") -> None:
    """One click to record what you decided, with today's price and the app's call, to see in 6 and 12 months how it turned out."""
    from stock_research import journal
    with st.popover("Note my decision", icon=":material/edit_note:"):
        with st.form(f"jn_{key}", border=False, clear_on_submit=True):
            action = st.radio("I", journal.ACTIONS, horizontal=True, key=f"jn_action_{key}")
            amount = st.number_input("Amount (₹, optional)", min_value=0.0, step=5_000.0, format="%.0f", key=f"jn_amount_{key}")
            reason = st.text_input("Why, in a few words", key=f"jn_reason_{key}", placeholder="e.g. strong business, fair price")
            if st.form_submit_button("Save", icon=":material/check:"):
                journal.note(kind, ident, name, action, price, amount or None, reason, app_call, app_hold)
                st.toast(f"Noted: {action} {name}. Checked again in 6 and 12 months.", icon=":material/edit_note:")
        st.caption(f"The app's call now: {app_call or '—'}" + (f", hold {app_hold}" if app_hold else "") +
                   ". Kept with your note, so you can compare later.")



def _simple_verdict(v: dict, size: dict | None) -> None:
    """A fund's or scheme's call in the same short form as a share's: the call, how long, how much, and the reasons."""
    with st.container(border=True):
        st.markdown(f"### :{v['colour']}[{v['call']}]")
        line = " · ".join(x for x in (f"Hold {v['hold']}" if v.get("hold") else "", (size or {}).get("line", "")) if x)
        if line:
            st.markdown(f"**{line}**", help=" ".join((size or {}).get("reasons", [])) or None)
        st.markdown("\n".join(f"- {r}" for r in v["reasons"]))





def dur(seconds: float) -> str:
    """How long a step took: '350 ms' under a second (so a quick step never shows as 0s), else '1.3s'."""
    return f"{max(1, round(seconds * 1000))} ms" if seconds < 1 else f"{seconds:.1f}s"


def _amt(v: float) -> str:
    """An amount of money invested, kept or lost, in whole rupees with Indian digit grouping: ₹50,000 · ₹15,91,766 · ₹1,20,00,000
    (unlike a share price, ₹12.99)."""
    return portfolio.indian(v)


def _money(v: float) -> str:
    return f"₹{v:,.2f}"


TONE_ICON = {"positive": ":green[▲]", "negative": ":red[▼]", "neutral": ":gray[●]"}


# ---------------------------------------------------------------- the stock card

@st.cache_data(ttl=60, show_spinner=False)
def _quote(symbol: str) -> dict | None:
    """Yahoo's latest 1-minute prices, at most a minute old in this app (cached 60 s so a busy page does not hammer Yahoo)."""
    try:
        return market_data.live_quote(symbol)
    except Exception:
        return None


def _price_head(price: float, prev: float | None, pct: float | None, badge: str, sub: str, tiles: list[tuple[str, str]], help_: str = "") -> None:
    """The price section's layout: the price; under it its change (rupees and percent), which price this is and the market's state;
    then the day's figures as small boxes (they stay side by side on a narrow screen)."""
    st.markdown(f"## {_money(price)}", help=help_ or None)
    change = ""
    if pct is not None:
        up = pct >= 0
        rupees = f"₹{abs(price - prev):,.2f} " if prev else ""
        change = f":{'green' if up else 'red'}[**{'▲' if up else '▼'} {rupees}({abs(pct):.2f}%)**] · "
    st.markdown(f"{change}{sub} {badge}")
    cols = st.columns(len(tiles), gap="small")
    for col, (label, value) in zip(cols, tiles):
        with col.container(border=True):
            st.markdown(f":gray[{label}]  \n**{value}**")


def _price_block(card: dict) -> None:
    f = card["facts"]
    q = _quote(card["symbol"])
    if q:
        _live_prices(card["symbol"], q["session"] == "live")
    else:
        _price_head(f["close"], f.get("prev_close"), f.get("change_pct"), f":gray-badge[:material/schedule: Last stored close · {f['as_of']}]",
                    "the last daily close stored on this computer", [("Opened at", _money(f["open"])), ("Previous close", _money(f["prev_close"]))],
                    help_="Live prices could not be fetched, so this is the last stored daily close.")
    if f.get("low52") and f.get("high52"):
        where = ("near its cheapest in a year" if f["pos52"] < 0.25 else "near its dearest in a year" if f["pos52"] > 0.75 else
                 "in the middle of its 1-year range") if f.get("pos52") is not None else ""
        below = 1 - (q["price"] if q else f["close"]) / f["high52"]
        st.markdown(f"1-year low **{_money(f['low52'])}** · high **{_money(f['high52'])}**" + (f": {where}" if where else "")
                    + (f", {below:.0%} below its high." if below >= 0.05 else "."))


def _live_prices(symbol: str, live: bool) -> None:
    """While the market is open: the live price, refreshed every minute. When it is closed: the last session, with its date."""
    @st.fragment(run_every=60 if live else None)
    def _show() -> None:
        q = _quote(symbol)
        if not q:
            return
        tiles = [("Opened at", _money(q["open"])), ("Today's range" if q["session"] == "live" else "Day's range", f"{_money(q['low'])}–{q['high']:,.2f}")]
        if q["prev_close"]:
            tiles.append(("Previous close", _money(q["prev_close"])))
        if q["session"] == "live":
            _price_head(q["price"], q["prev_close"], q["change_pct"], f":green-badge[:material/radio_button_checked: Live · {q['time']} IST]",
                        "price now, updates every minute", tiles,
                        help_="Yahoo's latest 1-minute price for NSE; it can be up to about a minute behind the exchange.")
        else:
            _price_head(q["price"], q["prev_close"], q["change_pct"], f":gray-badge[:material/schedule: Market closed · last session {q['date']:%a %d %b}]",
                        "closing price", tiles)
    _show()


PLAIN_METRIC = {   # one everyday sentence per measure; {v} is the value as shown
    "roe": "It earns {v} a year on the owners' money (15% or more is good)",
    "roce": "It earns {v} a year on all the money in the business (15% or more is good)",
    "roa": "It earns {v} a year on everything it owns",
    "operating_margin": "It keeps {v} of its sales as profit",
    "operating_margin_change_2y": "It keeps {v} more (or less) of its sales than 2 years ago",
    "debt_equity": "It borrows {v} for every ₹1 of its own money (under 0.5 is safe)",
    "interest_coverage": "Its profit covers its loan interest {v} over (3x or more is safe)",
    "net_debt_to_ebitda": "It would need {v} of earnings to repay its debt",
    "sales_cagr_3y": "Its sales grew about {v} a year over 3 years", "sales_cagr_5y": "Its sales grew about {v} a year over 5 years",
    "profit_cagr_3y": "Its profit grew about {v} a year over 3 years", "profit_cagr_5y": "Its profit grew about {v} a year over 5 years",
    "free_cash_flow": "Cash left after its costs and new equipment: {v}",
    "operating_cash_flow": "Cash made by the business itself: {v}",
    "fcf_conversion": "Each ₹1 of its profit turned into {v} of real cash (1x is ideal)",
    "pe": "You pay {v} times its yearly profit",
    "pb": "You pay {v} times what the company owns",
    "ev_ebitda": "The whole business costs {v} times its yearly earnings",
    "promoter_holding": "Founders and insiders own {v} of it",
    "institutional_holding": "Big funds own {v} of it",
    "promoter_pledge": "Founders have pledged {v} of their shares for loans",
}
GROUP_WORD = {"Is the price fair?": ("See the number", "gray"), "Who owns it?": ("Good to know", "gray")}


def _plain(g: dict) -> str:
    return PLAIN_METRIC.get(g.get("metric", ""), g["label"] + ": {v}").replace("{v}", f"**{g['value_text']}**")


def _health_block(card: dict, key: int | str = 0) -> None:
    """A short report card: one row per question (does it make money, is it safe...), each with a one-word answer and one plain
    sentence about the number that decided it. Every number can be shown in a plain table on request."""
    q = card["quality"].get("score")
    if not card["gauges"]:
        return
    if q is not None:
        word = "strong" if q >= 65 else "average" if q >= 45 else "weak"
        st.progress(q / 100, text=f"Health score **{q:.0f} out of 100**: a {word} business")
    groups: dict[str, list[dict]] = {}
    shown_elsewhere = {"Who owns it?", "Is the price fair?"} if card.get("verdict") else set()    # owners line, and bar ④
    for g in card["gauges"]:
        if g["group"] not in shown_elsewhere:
            groups.setdefault(g["group"], []).append(g)
    for name, items in groups.items():
        strong, weak = sum(g["word"] == "Strong" for g in items), sum(g["word"] == "Weak" for g in items)
        answer, colour = GROUP_WORD.get(name) or (("Yes", "green") if strong > weak else ("Weak", "red") if weak > strong
                                                  else ("Mixed", "orange") if strong else ("See the number", "gray"))
        lead = max(items, key=lambda g: (g["word"] in ("Strong", "Weak"), g["word"] == ("Weak" if weak > strong else "Strong")))
        st.markdown(f":{colour}-badge[{answer}] **{name}** {_plain(lead)}.", help=lead["help"] or None)
    if st.toggle("Show all the numbers", key=f"allnums_{key}"):
        st.dataframe(pd.DataFrame([{"Question": g["group"], "What it means": _plain(g).replace("**", ""), "Rating": g["word"] or "—",
                                    "As of": g["period"]} for g in card["gauges"]]),
                     placeholder="", hide_index=True, width="stretch", alt="Every business number with a plain sentence, its rating and its date")


def clean_headline(text: str, n: int = 140) -> str:
    """Headlines can hold brackets, hashtags, links and line breaks that break a markdown link: one short plain line instead."""
    clean = " ".join(re.sub(r"[\[\]()#*_`]|https?://\S+", " ", text or "").split())
    return clean if len(clean) <= n else clean[:n].rsplit(" ", 1)[0] + "…"


def _news_block(card: dict) -> None:
    """A count of good, bad and neutral headlines, the five newest, and the rest folded away."""
    heads = card["headlines"]
    if not heads:
        st.caption("No recent headlines were found.")
        return
    n = {t: sum(h["tone"] == t for h in heads) for t in ("positive", "negative", "neutral")}
    st.markdown(f":green-badge[▲ {n['positive']} sound good] :red-badge[▼ {n['negative']} sound bad] :gray-badge[● {n['neutral']} neutral]",
                help="A guess from the words in each headline, not a reading of the article.")

    def _line(h: dict) -> None:
        clean = clean_headline(h["title"])
        title = f"[{clean}](<{h['url']}>)" if h.get("url") else clean
        age = _ago(h.get("published"))
        fresh = "green" if age in ("today", "yesterday") or (age.endswith("days ago") and int(age.split()[0]) <= 7) else "gray"
        st.markdown(f"{TONE_ICON[h['tone']]} {title}  \n:{fresh}-badge[{age}] :gray[{h['source']}]")
    for h in heads:
        _line(h)


def _first_sentence(text: str, n: int = 160) -> str:
    one = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
    return one if len(one) <= n else one[:n].rsplit(" ", 1)[0] + "…"


RISK_LABEL = {"conservative": "Low", "moderate": "Medium", "aggressive": "High"}
RISK_HINT = {"conservative": "if it falls to the sell price, you lose at most 5% of this money (fewer shares, safest)",
             "moderate": "if it falls to the sell price, you lose at most 10% of this money (balanced)",
             "aggressive": "if it falls to the sell price, you lose up to 20% of this money (more shares, bigger swings)"}


def _sizing_form(card: dict, key: str, label: str, with_held: bool) -> dict:
    """The inputs of one tab, in shares. Pressing Analyse recomputes that tab's plan only."""
    setup = card["setup"]
    price = setup["price"]
    with st.form(f"decide_{key}", border=True):
        c = st.columns([1.2, 1.5, 1] if with_held else [1, 1], vertical_alignment="bottom")
        money = c[0].number_input(label, min_value=1000.0, step=5000.0, format="%.0f", key=f"budget_{key}", value=float(max(1000, round(setup["capital"]))),
                                  help="The money you can put into this, in rupees. The app works out how many shares that means for you.")
        risk = c[1].segmented_control("Risk level", list(portfolio.TOLERANCE), default=setup["tolerance"], format_func=RISK_LABEL.get, key=f"risk_{key}",
                                      help="How much you are ready to lose. " + " ".join(f"{RISK_LABEL[k]}: {RISK_HINT[k]}." for k in RISK_LABEL))
        held = c[2].number_input("Shares you already hold", min_value=0, step=1, value=int(setup["held"]), key=f"held_{key}") if with_held else 0
        st.caption(f"**{RISK_LABEL.get(risk or setup['tolerance'])} risk:** {RISK_HINT[risk or setup['tolerance']]}.")
        st.caption(f"{_amt(money)} buys up to {int(money // price):,} at {_money(price)}. The risk level decides how many of them, so that if "
                   "it falls to the sell price you lose only the part of this money you chose.")
        go_ = st.form_submit_button("Analyse", icon=":material/analytics:", type="primary")
    if go_:
        return portfolio.share_setup(card, money, risk or setup["tolerance"], int(held), quote=_quote(card["symbol"]))
    return {}


def _invest_block(card: dict, key: int | str) -> None:
    """Buy-and-hold tab: a few days to 1 month, about 3 months and 1 year or more. A fragment, so Analyse redraws only this panel."""
    if not card.get("setup"):
        return

    if young := card["setup"].get("young"):
        st.info(young, icon=":material/new_releases:", title="Too new for a buy-and-hold reading")
        _before_you_decide(card, card["setup"])
        return

    @st.fragment
    def _panel() -> None:
        setup = card["setup"]
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.caption(f"Planned for **{_amt(setup['capital'])}** at **{RISK_LABEL.get(setup['tolerance'], setup['tolerance'])}** risk"
                       + (f" · you hold {setup['held']}" if setup["held"] else ""), width="content")
            with st.popover("Change", icon=":material/tune:", type="tertiary"):
                if new := _sizing_form(card, f"inv_{key}", "Money you can invest (₹)", with_held=True):
                    card["setup"] = new
                    st.rerun(scope="fragment")
        _horizons(card, card["setup"], key)
    _panel()


PLAIN_REASON, plain_reasons = portfolio.PLAIN_REASON, portfolio.plain_reasons


HORIZON_PICK = {"short": "1 month", "medium": "3 months", "long": "1 year+"}


def next_step(h: dict, setup: dict) -> tuple[str, str, str]:
    """(what to do now, the price that would change it, colour) for one time frame, in plain words."""
    z, s1, r1 = setup.get("zones") or {}, setup.get("support"), setup.get("resistance")
    up = f"Buy if it closes above {_money(r1['level'])}, a price it turned down from before" if r1 else ""
    dip = f"or if it dips to about {_money(z['buy_high'])}, near a price it bounced up from" if z.get("buy_high") else ""
    if h["level"] >= 1 and h["qty"]:
        best = f"At about {_money(h['entry'])} a share"
        if z.get("buy_high") and h["entry"] > z["buy_high"]:      # a cheaper price it bounced up from before: say what it is and how far
            best += (f" now; a cheaper entry would be {_money(z['buy_high'])} or less ({1 - z['buy_high'] / h['entry']:.0%} lower), "
                     "where it bounced up before")
        return f"Buy {h['qty']} share{'s' if h['qty'] > 1 else ''} now", best, "green"
    if h["level"] >= 1:
        why0 = next((w for w in h.get("warnings", []) if w.startswith(("1 share costs", "If the price falls", "With "))), "")
        return "Good time, but 0 shares at this risk", why0 or "Your money is too small for even 1 share.", "green"
    if h["level"] == 0:
        return "Wait", " ".join(x for x in (up, dip) if x) or "Look again in a few days.", "gray"
    return "Don't buy now", (up.replace("Buy if", "Look again if") if up else "Look again when the price stops falling."), "red" if h["level"] <= -2 else "orange"


def _horizons(card: dict, setup: dict, key: int | str) -> None:
    """The decision for the time frame you pick, kept to what the decision needs: the call and what would change it, how many to
    buy, the sell price and the target in rupees, the two strongest reasons. The rest (track record,
    usual holding time, the main concerns) sits in one short 'good to know' block underneath."""
    pick = st.segmented_control("How long would you hold?", list(HORIZON_PICK), default="medium", format_func=HORIZON_PICK.get,
                                key=f"hz_{key}", label_visibility="collapsed") or "medium"
    h = setup["horizons"][pick]
    unit = "share" if card.get("kind") in ("stock", "bank") else "unit"
    with _sig_box(h["level"]):
        what, trigger, colour = next_step(h, setup)
        buying = bool(h["qty"])
        st.markdown(f"### :{colour}[{'Buy now' if buying else what}]")
        if not buying:
            st.caption(trigger)                                   # what would turn it into a buy
        shares = h["qty"] or h["planned_qty"]
        if shares:
            gain = max(0.0, (h["target"] - h["entry"]) * shares)
            loss = h["worst_loss"] or 0.0
            ratio = f" · {gain / loss:.1f}× more to gain than to lose" if loss > 0 and gain > 0 else ""
            at = f" · {trigger.lower()}" if buying else " (if you buy)"
            st.markdown(f"**{shares} {unit}{'s' if shares > 1 else ''} · {_amt(shares * h['entry'])}**{at}  \n"
                        f":red[Sell at {_money(h['stop'])} (−{_amt(loss)})]  \n"
                        f":green[Aim for {_money(h['target'])} (+{_amt(gain)})]")
            full = int(setup["capital"] // h["entry"]) if h["entry"] else 0
            if full > shares:
                pct = portfolio.TOLERANCE[setup["tolerance"]]["risk_per_trade_pct"]
                st.caption(f"Your {_amt(setup['capital'])} buys {full}; {RISK_LABEL.get(setup['tolerance'])} risk keeps the possible loss under "
                           f"{_amt(setup['capital'] * pct / 100)}{ratio}.")
            elif ratio:
                st.caption(ratio.lstrip(" ·").capitalize() + ".")
        if setup["held"]:
            st.caption(f":material/account_balance_wallet: Your {setup['held']}: **{h['hold_decision']}**"
                       + (f", sell {h['sell_qty']}" if h["sell_qty"] else ""))
        good, bad = plain_reasons(h["why"])
        reasons = [f":green[▲] {g}" for g in good[:1]] + [f":red[▼] {b}" for b in bad[:1]]
        if reasons:
            st.markdown("  \n".join(reasons))
    _before_you_decide(card, setup, pick)


def _before_you_decide(card: dict, setup: dict, pick: str | None = None) -> None:
    """'Good to know', three short lines at most: how this rule did on this share before, how long holds usually took, and the one
    concern that matters most (or, if you own it, the strongest reason to sell)."""
    lines = []
    bt = ((card.get("backtest") or {}).get("horizons") or {}).get(pick) if pick else None
    if bt and bt["calls"]["buy"]["n"]:
        b, a = bt["calls"]["buy"], bt["all"]
        lines.append(f":material/fact_check: Past buy calls on this share were followed by a rise **{b['up_share']:.0%}** of the time "
                     f"(any day: {a['up_share']:.0%})")
    if (stats := card.get("stats")) and (holding := card.get("holding")):
        best = max(stats, key=lambda s_: s_["positive"])
        lines.append(f":material/hourglass_top: Holds of {best['horizon']} made money **{best['positive']:.0%}** of the time; plan for {holding['range']}")
    worry = next((q for q in card.get("sell") or [] if q["light"] == "pro"), None) if setup.get("held") else \
        next((q for q in card.get("buy") or [] if q["light"] == "con"), None)
    if worry:
        lines.append(f":orange[:material/warning:] {_first_sentence(worry['answer'])}")
    if lines:
        with st.container(border=True):
            st.markdown("**Good to know**  \n" + "  \n".join(lines))


OFFICIAL_ICON = {"results": ":material/receipt_long:", "presentation": ":material/slideshow:", "transcript": ":material/record_voice_over:",
                 "rating": ":material/star_half:", "announcement": ":material/campaign:", "annual_report": ":material/menu_book:",
                 "filing": ":material/description:", "regulator": ":material/gavel:"}


def _ago(date: str | None) -> str:
    if not date:
        return "undated"
    try:
        days = (pd.Timestamp(market_data.status()["now"].date()) - pd.Timestamp(date[:10])).days
    except ValueError:
        return date
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago" if days < 31 else f"{pd.Timestamp(date[:10]):%d %b %Y}"


def _official_counts(docs: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for d in docs:
        counts[d["kind"]] = counts.get(d["kind"], 0) + 1
    return counts


def _official_summary(docs: list[dict]) -> str:
    """'2 quarterly results · 1 annual report · 5 exchange filings'."""
    return " · ".join(f"{n} {assistant.OFFICIAL_SOURCE_NAMES.get(k, k)}{'s' if n > 1 and not k.endswith('s') else ''}"
                      for k, n in _official_counts(docs).items())


def _official_block(card: dict, key: int | str = 0) -> None:
    """The official documents read for this share, grouped by kind, each one line with its age and a link, plus ready-made questions
    that are answered from their text."""
    docs = card.get("official") or []
    if not docs:
        return
    counts = _official_counts(docs)
    label = _official_summary(docs)
    for d in docs[:12]:
        name = assistant.OFFICIAL_SOURCE_NAMES.get(d["kind"], d["kind"]).capitalize()
        title = clean_headline(d["title"], 100)
        link = f" · [open ↗](<{d['url']}>)" if str(d["url"]).startswith("http") else " · saved file"
        st.markdown(f"{OFFICIAL_ICON.get(d['kind'], ':material/description:')} **{name}** · {_ago(d['date'])}{link}  \n:gray[{title}]")




VERDICT = {   # the 3-month decision as one friendly sentence: (alert, icon, headline)
    "Good time to buy": ("success", ":material/sentiment_very_satisfied:", "Looks like a good time to buy"),
    "Okay to buy": ("success", ":material/sentiment_satisfied:", "Looks okay to buy"),
    "Wait and watch": ("info", ":material/sentiment_neutral:", "No clear sign either way: wait and watch"),
    "Better not to buy yet": ("warning", ":material/sentiment_dissatisfied:", "Better to wait for now"),
    "Don't buy now": ("error", ":material/sentiment_very_dissatisfied:", "Not a good time to buy"),
}


def _news_mood(card: dict) -> tuple[str, str]:
    tones = [h["tone"] for h in card.get("headlines", [])]
    if not tones:
        return "no recent news", "gray"
    up, down = tones.count("positive"), tones.count("negative")
    return ("mostly good news", "green") if up > down else ("mostly bad news", "red") if down > up else ("mixed news", "gray")


def _giving_back(card: dict) -> str:
    """Dividends paid in the last 365 days as a share of today's price."""
    from stock_research import fundamentals
    try:
        d = fundamentals.load_dividends(card["symbol"])
        paid = float(d[d.index >= pd.Timestamp.now() - pd.Timedelta(days=365)].sum()) if len(d) else 0.0
    except Exception:
        return "dividends could not be read"
    price = (card.get("facts") or {}).get("close")
    if not paid or not price:
        return "no dividend in the last year"
    return f"₹{paid:,.2f} a share in dividends over the last year ({paid / price:.1%} of the price)"


def _call_box(title: str, icon: str, v: dict, hold_label: str = "Hold") -> None:
    st.markdown(f"##### {icon} {title}: :{v['colour']}[{v['call']}]")
    if when := "  \n".join(x for x in (f"**{hold_label}:** {v['hold']}" if v.get("hold") else "", f"**When:** {v['timing']}" if v.get("timing") else "",
                                        f"**Exit:** {v['exit']}" if v.get("exit") else "") if x):
        st.markdown(when)
    st.markdown("\n".join(f"- {r}" for r in v["reasons"]))


def _verdict_box(card: dict) -> None:
    """The decision first, in one strip: what to do, how long, how much, and the two calls behind it. Then the reasons as a
    scorecard, where the price sits against its worth, and the full reasons folded away."""
    from stock_research import verdict
    v, m, s = card["verdict"], card.get("metrics") or {}, card.get("short")
    pct = lambda x: "not known" if x is None else f"{x:.0%}"
    act = verdict.action((s or {}).get("call"), v["call"])
    hold = v.get("hold") or ("6 months" if act["action"].startswith("Short-term") else "")
    if (card.get("size") or {}).get("shares") == 0:      # cannot afford one share: no 'Hold 3-5 years' next to 'put in nothing'
        hold = ""
    with st.container(border=True):
        st.markdown(f"### :{act['colour']}[{act['action']}]")
        st.markdown(act["says"])
        line = " · ".join(x for x in (f"Hold {hold}" if hold else "", (card.get("size") or {}).get("line", "")) if x)
        if line:
            st.markdown(f"**{line}**", help=" ".join((card.get("size") or {}).get("reasons", [])) or None)
        asof = (card.get("facts") or {}).get("as_of")
        t = card.get("three")
        st.caption(" · ".join(x for x in (f"3 months: :{t['colour']}[{t['call']}] (weaker, follows the 6-month ranking)" if t else "",
                                          f"6 months: :{s['colour']}[{s['call']}]" if s else "", f"Long run: :{v['colour']}[{v['call']}]")
                              if x) + " · long run is a rule of thumb, not tested on past data" + (f" · prices as of {asof}" if asof else ""))
    rows = verdict.scorecard(card)
    if rows:
        st.table(pd.DataFrame([{"": r["mark"], "Measure": r["label"], "Value": r["value"], "Good looks like": r["note"]} for r in rows]),
                 hide_index=True, width="stretch", border="horizontal",        # a static table: every word shown, long notes wrap
                 alt="Each measure behind the decision with its value, a mark and what good looks like")
    if ruler := verdict.ruler(card.get("value")):
        st.code(ruler, language=None, wrap_lines=True)          # the whole line, wrapped on narrow screens
    st.caption(" · ".join([card.get("sector") or "sector not known", f"giving back: {_giving_back(card)}",
                           f"owners: founders {pct(m.get('promoter_holding'))}, institutions {pct(m.get('institutional_holding'))}"]))
    with st.expander("Why: the three calls in full", icon=":material/help:"):
        if card.get("three"):
            _call_box("Up to 3 months (weaker)", ":material/hourglass_bottom:", card["three"])
        if s:
            _call_box("Up to 6 months", ":material/timer:", s)
        _call_box("Long run", ":material/forest:", v)


@st.cache_data(ttl=3600, show_spinner=False)
def _momentum_rank(symbol: str, as_of: str) -> dict | None:
    """Today's momentum rank, once per share per price day (Door 1); None when the prices can't be scored."""
    from stock_research import tested
    try:
        return tested.momentum_rank(symbol)
    except Exception:
        return None


def render_mentor_card(card: dict, key=0, on_explain=None) -> None:
    """Door 1: one calm card (verdict, amount, momentum, financials, technicals) with the mentor one click away and today's
    full card one switch away. Every number comes from the card; the mentor only explains them."""
    from stock_research import door_lookup
    m = door_lookup.mentor_card(card, _momentum_rank(card["symbol"], str((card.get("facts") or {}).get("as_of"))))
    h, v = m["headline"], m["verdict"]
    view = st.segmented_control("View", ["Summary", "Full report"], default="Summary", key=f"door1_view_{key}",
                                label_visibility="collapsed") or "Summary"
    if view == "Full report":
        render_card(card, key)
        return
    with st.container(border=True):
        price = f" · ₹{door_lookup._inr(h['price'])}" if h.get("price") else ""
        st.markdown(f"### {h['symbol']}{price}")
        st.caption(f"{h['name']}" + (f" · prices as of {h['as_of']}" if h.get("as_of") else ""))
        st.markdown(f"**:{v['colour']}[{v['call']}]**" + (f" · hold {v['hold']}" if v["hold"] else "")
                    + (f" · {v['amount_line']}" if v["amount_line"] else ""))
        st.markdown(m["momentum_line"])
        left, right = st.columns(2)
        for col, title, lines, icon in ((left, "Financials", m["financials"], ":material/account_balance:"),
                                        (right, "Technicals", m["technicals"], ":material/show_chart:")):
            with col, st.container(border=True, height="stretch"):
                st.markdown(f"**{title}**")
                st.markdown("\n".join(f"- {x}" for x in lines) if lines else "Not enough data yet.")
        if on_explain is not None:
            st.button("Explain this card", icon=":material/psychology:", key=f"door1_explain_{key}", on_click=on_explain)
    st.caption("Numbers are worked out by the app's rules; the mentor only explains them. This is research, not advice: "
               "I am not a licensed advisor.")


def _at_a_glance(card: dict) -> None:
    """One friendly sentence for the next few months, then three small tags: the company, the news, the last year."""
    f, setup = card.get("facts") or {}, card.get("setup") or {}
    q = (card.get("quality") or {}).get("score")
    mid = (setup.get("horizons") or {}).get("medium")
    if mid:
        kind, icon, head = VERDICT[mid["decision"]]
        getattr(st, kind)("For the next few months, by fixed rules. Details in ② below.", icon=icon, title=head)
    elif setup.get("young"):
        st.info("Listed too recently for a buy-and-hold reading: it needs at least a month of prices.", icon=":material/new_releases:", title="Too new to judge")
    tags = []
    if q is not None:
        tags.append(f":{'green' if q >= 65 else 'orange' if q >= 45 else 'red'}-badge[:material/domain: "
                    f"{'Strong' if q >= 65 else 'Average' if q >= 45 else 'Weak'} company · {q:.0f}/100]")
    mood, colour = _news_mood(card)
    tags.append(f":{colour}-badge[:material/newspaper: {mood.capitalize()}]")
    if f.get("return1y") is not None:
        tags.append(f":{'green' if f['return1y'] >= 0 else 'red'}-badge[:material/timeline: {f['return1y']:+.0%} in a year]")
    st.markdown(" ".join(tags))


CHECK_ABOUT = {"buffett": "Warren Buffett: a wonderful business (high returns, little debt, cash-rich) at a sensible price. Two rules are "
                          "deal-breakers; the rest earn points. Passes at 70/100.",
               "coffee_can": "Saurabh Mukherjea's Coffee Can, built on Indian companies: sales growth 10%+ and return on equity 11%+ in "
                             "every one of the last 10 years."}


def _colour(ok) -> str:
    return "green" if ok else "red" if ok is False else "gray"


def _checklist_block(card: dict) -> None:
    """Buffett's points and Coffee Can's years side by side; both move the long-run call one step when they agree."""
    import pandas as pd
    from stock_research import checklists, investor_backtest
    ck = card["checklists"]
    cols = st.columns(2, gap="small")
    if b := ck.get("buffett"):
        with cols[0], st.container(border=True):
            st.markdown(f"#### Buffett :{_colour(b['pass'])}[{checklists.summary('buffett', b).removeprefix('Buffett').lstrip(': ')}]")
            st.caption(CHECK_ABOUT["buffett"])
            st.markdown("  \n".join(f"{':green[✓]' if x['pass'] else ':red[✗]' if x['pass'] is False else ':gray[–]'} {x['rule']} "
                                     f":gray[({x['shown']}; {x['points']} points)]" for x in b["rules"]))
    if c := ck.get("coffee_can"):
        with cols[1], st.container(border=True):
            st.markdown(f"#### Coffee Can :{_colour(c['pass'])}[{checklists.summary('coffee_can', c).removeprefix('Coffee Can').lstrip(': ')}]")
            st.caption(CHECK_ABOUT["coffee_can"])
            if c["rows"]:
                st.dataframe(pd.DataFrame([{"Year": f"FY{r['year']}",
                                            "Sales growth": "not compared" if r["sales_growth_skipped"] else
                                            ("–" if r["sales_growth"] is None else f"{r['sales_growth']:+.0%}"),
                                            "Return on equity": "below zero" if r.get("negative_equity") else
                                            ("–" if r["roe"] is None else f"{r['roe']:.0%}"),
                                            "": "✓" if r["ok"] else "✗" if r["ok"] is False else "–"} for r in c["rows"]]),
                             placeholder="", hide_index=True, width="stretch")
            if c["pass"] is None and c.get("label") == "too new":
                st.caption("Under 5 years of yearly results: too new to judge consistency, so it does not move the call.")
            st.caption("Uses return on equity in place of return on capital (NSE's filings before 2018 give no borrowings): the original's 15% "
                       "before tax is about 11% after tax. Sales "
                       "growth is not compared for FY2017 and FY2018 (excise, then GST) or FY2021 (Covid).")
    st.caption("✓ passes · ✗ fails · – missing, or the rule does not fit banks and lenders. When both pass the long-run call goes "
               "up one step; when both fail it goes down one step; otherwise it is unchanged. " + investor_backtest.summary(investor_backtest.load()))


def _news_and_filings(card: dict, key: int | str) -> None:
    """Headlines and official filings side by side (one above the other on a phone)."""
    news_col, files_col = st.columns(2, gap="large") if card.get("official") else (st.container(), None)
    with news_col:
        st.markdown("**:material/newspaper: Headlines**")
        _news_block(card)
    if files_col is not None:
        with files_col:
            st.markdown("**:material/verified: Official filings**", help="Downloaded from the exchange (NSE) or dropped into data/filings, read and "
                        "stored on this computer. Ask about this share and the answer quotes the parts closest to your question.")
            _official_block(card, key)


def _card_bars(card: dict, key: int | str) -> list[tuple[str, str, object]]:
    """The share card as closed bars, each with its answer in the label so you can read the card without opening anything:
    (label, icon, what to draw inside)."""
    f, setup = card.get("facts") or {}, card.get("setup") or {}
    bars = []
    if f:
        q = _quote(card["symbol"])
        price, chg = (q["price"], q["change_pct"]) if q else (f["close"], f.get("change_pct"))
        bars.append((f"Price today · {_money(price)}" + (f" ({'up' if chg >= 0 else 'down'} {abs(chg):.2f}%)" if chg is not None else ""), ":material/payments:", lambda: _price_block(card)))
    if setup and not card.get("verdict"):                      # funds and trusts: no business verdict, so their own buy view stays
        mid = (setup.get("horizons") or {}).get("medium")
        verdict = VERDICT[mid["decision"]][2] if mid else "too new to judge"
        bars.append((f"Should you buy, and how many? · {verdict}", ":material/shopping_cart:", lambda: _invest_block(card, key)))
    elif card.get("buy") and card.get("kind") != "index" and not card.get("verdict"):       # no decision panel (too little price history): the checklist still helps
        bars.append(("Before you decide", ":material/checklist:", lambda: _before_you_decide(card, {})))
    if card["gauges"]:
        qs = (card.get("quality") or {}).get("score")
        bars.append(("Is it a good business?" + (f" · {'Strong' if qs >= 65 else 'Average' if qs >= 45 else 'Weak'}, {qs:.0f}/100" if qs is not None else ""),
                     ":material/domain:", lambda: _health_block(card, key)))
    if ck := card.get("checklists"):
        from stock_research import checklists
        summary = " · ".join(checklists.summary(k, r) for k, r in ck.items())
        bars.append((f"What would famous investors say? · {summary}", ":material/school:", lambda: _checklist_block(card)))
    docs = card.get("official") or []
    bars.append((f"News and filings · {_news_mood(card)[0]}" + (f" · {len(docs)} official filing{'s' if len(docs) != 1 else ''}" if docs else ""),
                 ":material/newspaper:", lambda: _news_and_filings(card, key)))
    return [(f"{NUMS[i]} {label}", icon, draw) for i, (label, icon, draw) in enumerate(bars)]


NUMS = "①②③④⑤⑥⑦⑧⑨"


def render_card(card: dict, key: int | str = 0) -> None:
    st.divider()
    head = st.columns([4, 1], vertical_alignment="center")
    head[0].subheader(f"{card['name']} · {card['symbol']}")
    head[1].badge({"stock": "Company", "bank": "Bank", "reit": "Property trust", "etf": "Fund", "bond_fund": "Bond fund", "index": "Index"}[card["kind"]], color="green")
    if card["sector"] and card["sector"] != "Unknown":
        st.caption(f"Sector: {card['sector']}")
    if card["note"]:
        st.info(card["note"], icon=":material/info:")
    failed = [s for s in card["steps"] if not s["ok"]]
    if failed:
        st.warning("Some data could not be fetched, so parts of this card may be missing or old: " + "; ".join(f"{s['step']} ({s['detail']})" for s in failed))
    if card.get("verdict") and card["kind"] in ("stock", "bank"):      # a company: the whole report on one page, no drop-downs
        from stock_research.report_view import render_report
        render_report(card, str(key))
        st.caption(DECISION_NOTE)
        return
    if card.get("verdict") and card["kind"] in ("etf", "bond_fund", "reit"):      # funds and trusts on the exchange: one report too
        from stock_research import report
        from stock_research.report_view import render_sections
        render_sections(report.listed_fund_sections(card), str(key))
        _note_decision(card["kind"], card["symbol"], card["name"], (card.get("facts") or {}).get("close"), card["verdict"]["call"],
                       card["verdict"].get("hold", ""), key=f"c{key}")
        st.caption(DECISION_NOTE)
        return
    if card.get("verdict"):
        _verdict_box(card)
        from stock_research import verdict as _v
        act = _v.action((card.get("short") or {}).get("call"), card["verdict"]["call"])["action"]
        _note_decision("share", card["symbol"], card["name"], (card.get("facts") or {}).get("close"), act, card["verdict"].get("hold", ""),
                       key=f"c{key}")
    else:
        _at_a_glance(card)
    for n, (label, icon, draw) in enumerate(_card_bars(card, key)):   # drawn at their own height (a fixed-height placeholder clipped them)
        with st.expander(label, icon=icon, key=f"bar_{key}_{n}"):
            draw()
    st.caption(DECISION_NOTE)


