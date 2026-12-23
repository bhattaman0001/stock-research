"""The Streamlit screen and its charts. Run: stock_research/run_dashboard.sh

Parts (each section below keeps its own notes):
  charts: Candlestick chart with indicators (Plotly).
  home: The one screen: live clock and market state (green while open), a model picker, and two sections.
"""

import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from stock_research import advisor, assistant, config, fixed_income, llm, market_data, news, portfolio, products, research, storage


# ====================================================================================================
# charts
# Candlestick chart with indicators (Plotly).
# ====================================================================================================

# ---------------------------------------------------------------- candlestick chart

# Plain-language names and explanations. Plotly legends cannot show tooltips, so each line explains
# itself when you hover over it, and the dashboard lists the same text under the chart.
CHART_TERMS = {
    "candles": ("Price (daily candles)",
                "One candle = one trading day. Green: closed higher than it opened. Red: closed lower. "
                "The thin line shows the day's highest and lowest price."),
    "sma20": ("Average, last 20 days",
              "Average closing price over the last 20 trading days (about a month). Follows price closely; "
              "price above it means a short-term upswing."),
    "sma50": ("Average, last 50 days",
              "Average closing price over 50 trading days (about 2.5 months). The medium-term trend line."),
    "sma200": ("Average, last 200 days",
               "Average closing price over 200 trading days (about 10 months). The long-term trend line; "
               "price above it is usually called a healthy uptrend."),
    "bb_upper": ("Upper price band",
                 "Top of the usual range: the 20-day average plus 2 standard deviations. "
                 "Price touching it means it is stretched high compared with recent days."),
    "bb_lower": ("Lower price band",
                 "Bottom of the usual range: the 20-day average minus 2 standard deviations. "
                 "Price touching it means it is stretched low compared with recent days."),
    "volume": ("Shares traded",
               "How many shares changed hands that day. Big bars mean many people were trading; "
               "a price move on high volume is taken more seriously."),
    "rsi14": ("Momentum (RSI, 14 days)",
              "Speed of recent price moves on a 0 to 100 scale. Above 70 = hot (may cool off). "
              "Below 30 = cold (may bounce). Between = normal. Says nothing about the company's quality."),
}


def _wrap(text: str, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + len(word) + 1 > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line] if line else lines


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

ABOUT_APP = """- **Look up any investment:** shares, exchange-traded and mutual funds, property trusts, bonds, FDs and government schemes: buy, wait or avoid, how many, and whether the price is fair.
- **Plan a sum:** "10 lakh for 7 years": three plans (safe, balanced, growth) with the funds to use and a bad, typical and good case.
- **Compare options:** two or more side by side, after tax, to see which leaves you the most.
- **IPOs:** apply or skip, the likely listing-day move, how long to hold and when to get out (sidebar).
- **My holdings and Find shares:** the tax if you sold today and when to sell; good shares in a Nifty index (sidebar).

:gray[Python works out every number from free public data; the local AI only writes it up.]"""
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
def signal_level(light: str, strength: int = 1) -> int:
    """'pro'/'con'/'neutral' plus strength 1 or 2 -> -2..2."""
    return 0 if light == "neutral" else (1 if light == "pro" else -1) * max(1, min(2, strength or 1))


def _sig_box(level: int):
    """A container shaded for this level. Keys only need to be unique within one run."""
    n = st.session_state["_sig_n"] = st.session_state.get("_sig_n", 0) + 1
    return st.container(key=f"sig-{SIGNAL[level][0]}-{n}")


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


# ---------------------------------------------------------------- small building blocks

def _question(q: dict, labels: dict) -> None:
    """One question with a plain answer and a tag saying which way it points, shaded by how strongly the facts point (darker = stronger).
    The tag is a reading of the data."""
    text, colour = labels[q["light"]]
    level = signal_level(q["light"], q.get("strength", 1))
    code, word, _, icon = SIGNAL[level]
    with _sig_box(level):
        top = st.columns([4, 1.6], vertical_alignment="center")
        top[0].markdown(f"**{q['q']}**", help=q["help"] or None)
        top[1].badge(f"{word}: {text}" if word == "Strong" else text, color=colour, icon=icon)
        st.markdown(q["answer"])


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
    for g in card["gauges"]:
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
                     hide_index=True, width="stretch", alt="Every business number with a plain sentence, its rating and its date")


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
        best = f"Best below {_money(z['buy_high'])}" if z.get("buy_high") and h["entry"] > z["buy_high"] else f"At about {_money(h['entry'])} a share"
        return f"Buy {h['qty']} share{'s' if h['qty'] > 1 else ''} now", best, "green"
    if h["level"] >= 1:
        why0 = next((w for w in h.get("warnings", []) if w.startswith(("1 share costs", "If the price falls", "With "))), "")
        return "Good time, but 0 shares at this risk", why0 or "Your money is too small for even 1 share.", "green"
    if h["level"] == 0:
        return "Wait", " ".join(x for x in (up, dip) if x) or "Look again in a few days.", "gray"
    return "Don't buy now", (up.replace("Buy if", "Look again if") if up else "Look again when the price stops falling."), "red" if h["level"] <= -2 else "orange"


def _horizons(card: dict, setup: dict, key: int | str) -> None:
    """The decision for the time frame you pick, kept to what the decision needs: the call and what would change it, how many to
    buy, the sell price and the target in rupees, the two strongest reasons, and a compact chart beside it. The rest (track record,
    usual holding time, the main concerns) sits in one short 'good to know' block underneath."""
    pick = st.segmented_control("How long would you hold?", list(HORIZON_PICK), default="medium", format_func=HORIZON_PICK.get,
                                key=f"hz_{key}", label_visibility="collapsed") or "medium"
    h = setup["horizons"][pick]
    unit = "share" if card.get("kind") in ("stock", "bank") else "unit"
    left, right = st.columns([1.05, 1], gap="medium")
    with left, _sig_box(h["level"]):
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
    with right:
        st.plotly_chart(compact_chart(card["symbol"], setup, h), width="stretch", key=f"setup_chart_{key}", config={"displayModeBar": False},
                        alt=f"{card['name']}: the last 3 months, with the sell price, the target, and the prices it bounced from and turned down at")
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


def compact_chart(symbol: str, setup: dict, h: dict, bars: int = 60) -> go.Figure:
    """3 months of candles with only what the decision needs, labelled at the right edge: exit and target (dashed), the price it bounced
    up from (green band) and the price it turned down at (red band). Small enough to sit beside the card."""
    d = market_data.load_prices(symbol).tail(bars)
    z = setup.get("zones") or {}
    fig = go.Figure(go.Candlestick(x=d.index, open=d.open, high=d.high, low=d.low, close=d.close, increasing_line_color="#16A34A",
                                   decreasing_line_color="#DC2626", showlegend=False, hoverinfo="skip"))
    if z.get("buy_low"):
        fig.add_hrect(y0=z["buy_low"], y1=z["buy_high"], fillcolor="#16A34A", opacity=0.13, line_width=0)
    if z.get("sell_low"):
        fig.add_hrect(y0=z["sell_low"], y1=z["sell_high"], fillcolor="#DC2626", opacity=0.11, line_width=0)
    for y, colour, label in ((h["stop"], "#EF4444", "Exit"), (h["target"], "#22C55E", "Target")):
        fig.add_hline(y=y, line=dict(color=colour, dash="dash", width=1.3),
                      annotation=dict(text=f"{label} {y:,.2f}", font=dict(color=colour, size=11), xanchor="right", x=1, yanchor="bottom"))
    fig.update_layout(height=260, xaxis_rangeslider_visible=False, margin=dict(t=6, b=6, l=6, r=6), showlegend=False, dragmode=False,
                      yaxis=dict(side="right", tickfont=dict(size=10)), xaxis=dict(tickfont=dict(size=10)))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


OFFICIAL_ICON = {"results": ":material/receipt_long:", "presentation": ":material/slideshow:", "transcript": ":material/record_voice_over:",
                 "rating": ":material/star_half:", "announcement": ":material/campaign:", "annual_report": ":material/menu_book:",
                 "filing": ":material/description:", "regulator": ":material/gavel:"}
OFFICIAL_ASK = {"results": "What did the latest quarterly results say?", "annual_report": "What does the annual report say about risks?",
                "transcript": "What did management say on the latest earnings call?", "presentation": "What does the latest investor presentation say?",
                "rating": "What is the latest credit rating and why?", "announcement": "What has the company announced recently?"}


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
    asks = [OFFICIAL_ASK[k] for k in counts if k in OFFICIAL_ASK][:3]
    if asks:
        st.markdown("**Ask about them:**")
        with st.container(horizontal=True):
            for j, q in enumerate(asks):
                st.button(q, key=f"official_ask_{key}_{j}", icon=":material/arrow_outward:", type="tertiary",
                          on_click=_ask_instead_text, args=(f"{q} ({card['name']})",))


def _section(num: str, title: str, hint: str) -> None:
    """One clear step of the Invest tab: a numbered heading and one plain line on what the section answers."""
    st.space("small")
    st.markdown(f"#### {num} {title}".replace("####  ", "#### "))
    st.caption(hint)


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


CHECK_ABOUT = {"graham": "Benjamin Graham: buy cheap, safe businesses with a margin of safety. Strict: few large Indian shares pass all of it.",
               "lynch": "Peter Lynch: growth at a fair price, from companies not yet crowded by big investors.",
               "buffett": "Warren Buffett: a wonderful business (high returns, little debt, cash-rich) at a sensible price."}


def _checklist_block(card: dict) -> None:
    """Graham, Lynch and Buffett's rules, side by side: what passes, what fails, and the number behind each."""
    from stock_research import checklists
    cols = st.columns(3, gap="small")
    for col, (k, r) in zip(cols, card["checklists"].items()):
        with col, st.container(border=True):
            colour = "green" if r["out_of"] and r["passed"] / r["out_of"] >= 0.75 else "orange" if r["passed"] / max(r["out_of"], 1) >= 0.5 else "red"
            st.markdown(f"#### {checklists.NAMES[k]} :{colour}[{r['passed']}/{r['out_of']}]")
            st.caption(CHECK_ABOUT[k])
            st.markdown("  \n".join(f"{':green[✓]' if x['pass'] else ':red[✗]' if x['pass'] is False else ':gray[–]'} {x['rule']} "
                                    f":gray[({x['shown']})]" for x in r["rules"]))
    st.caption("Each rule is fixed Python on the stored numbers; – means the number is missing or does not apply (debt and margin "
               "rules for banks and lenders). A second opinion next to the health score, not a verdict.")


def _value_block(card: dict) -> None:
    """Fair value from the cash the business makes (valuation.py): the three cases against today's price, and what the price assumes."""
    val = card["value"]
    if not val.get("ok"):
        st.info(val.get("why", "Not worked out."), icon=":material/info:")
        return
    c, x, price = val["cases"], val["inputs"], val["price"]
    pb = val.get("method") == "pb"
    with st.container(horizontal=True):
        st.metric("Fair value (base case)", _money(c["base"]), f"{val['margin']:+.0%} from the price", delta_color="normal", border=True,
                  help=("A lender is worth more than its book value only if its return on equity beats the 13% a year an investor wants: "
                        "fair price to book = (ROE - growth) / (13% - growth)." if pb else
                        "What the cash it makes is worth per share today, at a 12% yearly return for you."))
        st.metric("Range", f"{_money(c['bear'])} – {_money(c['bull'])}", "bear to bull case", delta_color="off", border=True)
        if pb:
            st.metric("Return on equity the price assumes", f"{val['implied_roe']:.1%}", f"it earns {x['roe']:.1%}", delta_color="off", border=True,
                      help=f"Today's price is {x['pb']:.2f} times book value; that is fair only if it keeps earning this much on its equity for years.")
        elif val["implied_growth"] is not None:
            seen = f"has shown {x['growth_seen']:.1%}" if x["growth_seen"] is not None else "no clear history"
            st.metric("Growth the price assumes", f"{val['implied_growth']:.1%} a year", seen, delta_color="off", border=True,
                      help="Reverse DCF: the steady yearly growth for 10 years (then 5%) that makes today's price fair.")
    fig = go.Figure()
    top = max(c["bull"], price) * 1.1
    fig.add_shape(type="rect", x0=c["bear"], x1=c["bull"], y0=0.3, y1=0.7, fillcolor="#0F766E", opacity=0.18, line_width=0)
    for name, v_, col in (("Bear", c["bear"], "#DC2626"), ("Base", c["base"], "#0F766E"), ("Bull", c["bull"], "#16A34A")):
        fig.add_trace(go.Scatter(x=[v_], y=[0.5], mode="markers+text", marker=dict(size=14, color=col), text=[f"{name} ₹{v_:,.0f}"],
                                 textposition="top center", hoverinfo="skip", showlegend=False))
    fig.add_vline(x=price, line=dict(color="#7C3AED", width=2.5), annotation_text=f"Price ₹{price:,.0f}", annotation_position="bottom")
    fig.update_layout(height=150, margin=dict(t=30, b=30, l=10, r=10), dragmode=False, xaxis=dict(range=[0, top], tickprefix="₹"),
                      yaxis=dict(visible=False, range=[0, 1]))
    st.plotly_chart(fig, width="stretch", key=f"value_{card['symbol']}", config={"displayModeBar": False},
                    alt=f"Fair value range ₹{c['bear']:,.0f} to ₹{c['bull']:,.0f} against the price ₹{price:,.0f}")
    if pb:
        st.caption(f"A bank, NBFC or other lender: valued on book value (₹{x['book']:,.0f} a share) and return on equity ({x['roe']:.1%}), long-run "
                   f"growth {x['growth']:.1%} a year, 13% cost of equity. A cash-flow value would mislead: its borrowing is its business. "
                   "Read it as 'what return on equity must it keep earning for this price to make sense'.")
    else:
        st.caption(f"Starts from {x['basis']} averaged over 3 years, growth {x['growth']:.1%} a year fading to 5%, 12% discount rate, "
                   f"cash minus debt added. Only {x['years_of_data']} years of statements: a rough guide, best read as 'what must go right "
                   "for this price to make sense'.")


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
    if setup:
        mid = (setup.get("horizons") or {}).get("medium")
        verdict = VERDICT[mid["decision"]][2] if mid else "too new to judge"
        bars.append((f"Should you buy, and how many? · {verdict}", ":material/shopping_cart:", lambda: _invest_block(card, key)))
    elif card.get("buy") and card.get("kind") != "index":       # no decision panel (too little price history): the checklist still helps
        bars.append(("Before you decide", ":material/checklist:", lambda: _before_you_decide(card, {})))
    if card["gauges"]:
        qs = (card.get("quality") or {}).get("score")
        bars.append(("Is it a good business?" + (f" · {'Strong' if qs >= 65 else 'Average' if qs >= 45 else 'Weak'}, {qs:.0f}/100" if qs is not None else ""),
                     ":material/domain:", lambda: _health_block(card, key)))
    if (ck := card.get("checklists")) and sum(r["out_of"] for r in ck.values()) >= 6:      # too few numbers (a new listing): leave it out
        from stock_research import checklists
        summary = " · ".join(f"{checklists.NAMES[k]} {r['passed']}/{r['out_of']}" for k, r in ck.items())
        bars.append((f"What would famous investors say? · {summary}", ":material/school:", lambda: _checklist_block(card)))
    if (val := card.get("value")) is not None and (val.get("ok") or card.get("kind") != "reit"):   # trusts are judged on payouts, not this
        from stock_research import valuation
        pb = val.get("method") == "pb"
        word = ("not worked out" if not val.get("ok") else
                "price looks low against " + ("its return on equity" if pb else "its cash flows") if val["margin"] >= 0.20 else
                "around fair value" if val["margin"] > -0.15 else
                (f"price assumes {val['implied_roe']:.0%} return on equity, close to the {val['inputs']['roe']:.0%} it earns" if pb else
                 f"price assumes {val['implied_growth']:.0%} growth, close to the {val['inputs']['growth_seen']:.0%} it has shown")
                if valuation.is_fair(val) else
                ("price asks for more return on equity than it earns" if pb else "price is above its cash-flow value"))
        bars.append((f"Is the price fair? · {word}" + (f" (base ₹{val['cases']['base']:,.0f})" if val.get("ok") else ""), ":material/balance:",
                     lambda: _value_block(card)))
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
    _at_a_glance(card)
    for n, (label, icon, draw) in enumerate(_card_bars(card, key)):   # drawn at their own height (a fixed-height placeholder clipped them)
        with st.expander(label, icon=icon, key=f"bar_{key}_{n}"):
            draw()
    st.caption(DECISION_NOTE)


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


def _lookup(text: str, found: dict | None = None, question: str = "") -> dict:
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
    online = [m for m in matches if m["category"] in ("scheme", "listed", "fund")]
    t["choices"] = matches
    _log("lookup", text, "\n".join(f"{m['label']} · {m['detail']}" for m in matches), notice=t["notice"], errors=t["errors"], matches=len(matches))
    if online and online[0]["category"] == "listed" and online[0]["payload"]["symbol"].upper() == text.strip().upper():
        _choose(t["id"], online[0])                                         # an exact ticker needs no question
    elif online and question:
        _choose(t["id"], online[0])                                         # a question about a name: take the closest match and say so
        t["auto_picked"] = True
    elif (assistant.BOND_WORDS_RE.search(text) and not re.search(r"\b(funds?|etfs?|bees)\b", text, re.I)
          and not (online and online[0]["category"] == "scheme") and (bond := next((m for m in matches if m["category"] == "bond"), None))):
        _choose(t["id"], bond)                                              # "keertana finserv bond": straight to the bond, no menu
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
    elif cat == "bond":
        t["view"] = "bond"
        _bond_lookup(t, p["text"])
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


def _fund_view(t: dict) -> None:
    f = st.session_state.get("funds", {}).get(t.get("fund"))
    if not f:
        return
    example = config.MODEL_CAPITAL
    st.subheader(f["name"])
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
        if f["history"]:
            st.line_chart(pd.DataFrame(f["history"], columns=["Date", "NAV"]).set_index("Date"), height=240,
                          alt=f"Price per unit (NAV) of {f['name']} over its recent history; worst fall from a high {f['worst_fall']:.0%}")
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


def _fd_view(t: dict) -> None:
    i = t["id"]
    _section("①", f"Your deposit{': ' + t['typed'] if t.get('typed') else ''}", "Type the terms from the bank's rate page, then press the button.")
    with st.form(f"fd_form_{i}", border=True):
        c = st.columns(3)
        amount = c[0].number_input("Amount (₹)", min_value=1.0, value=100000.0, step=10000.0, format="%.0f", key=f"fd_amount_{i}")
        rate = c[1].number_input("Interest rate (% a year)", min_value=0.0, max_value=20.0, value=7.0, step=0.05, key=f"fd_rate_{i}")
        years = c[2].number_input("Years", min_value=0.1, value=1.0, step=0.5, key=f"fd_years_{i}")
        c = st.columns(3)
        comp = c[0].selectbox("Interest added", list(fixed_income.COMPOUNDING), help="How often interest is added to the deposit. Most banks: every 3 months.", key=f"fd_comp_{i}")
        tax = _slab(c[1], "FD interest is taxed at your slab.", key=f"fd_tax_{i}")
        infl = c[2].number_input("Expected price rise (% a year)", min_value=0.0, max_value=15.0, value=5.0, step=0.5, key=f"fd_infl_{i}",
                                 help="Inflation: how fast prices rise. Used to show what the money can buy.")
        if st.form_submit_button("Work it out", icon=":material/calculate:", type="primary"):
            try:
                t["fd_result"] = fixed_income.analyse_deposit(fixed_income.Deposit(amount, rate, years, fixed_income.COMPOUNDING[comp], tax, infl))
                _log("analysis", t["text"], "\n".join(t["fd_result"]["notes"]), picked="Fixed deposit", category="fd",
                     inputs={"amount": amount, "rate": rate, "years": years, "compounding": comp, "slab": tax, "inflation": infl})
            except ValueError as exc:
                st.error(str(exc))
    if o := t.get("fd_result"):
        put_in = o["deposit"].amount
        st.success(f"Put in **{_amt(put_in)}** → **{_amt(o['maturity'])}** at the end. After tax you keep **{_amt(o['after_tax'])}**: "
                   f"**{_amt(o['after_tax'] - put_in)}** more than you put in.", icon=":material/savings:")
        with st.expander(f"② The details · {_amt(o['maturity'] - o['after_tax'])} tax, {o['real']:+.2%} a year after inflation",
                         icon=":material/calculate:", key=f"fd_bar_{i}"), st.container(horizontal=True):
            st.metric("You get at maturity", _amt(o["maturity"]), "before tax", delta_color="off", border=True)
            st.metric("After tax", _amt(o["after_tax"]), f"tax about {_amt(o['maturity'] - o['after_tax'])}", delta_color="off", border=True)
            st.metric("Yearly growth after tax", f"{o['yearly_after_tax']:.2%}", border=True)
            st.metric("After inflation", f"{o['real']:+.2%} a year", "buys more at the end" if o["real"] > 0 else "buys less at the end",
                      delta_color="normal" if o["real"] > 0 else "inverse", border=True,
                      help="Above zero: your money buys more at the end. Below zero: less, even though the number grew.")
        st.caption(" ".join(o["notes"][2:]) + " " + DECISION_NOTE)


def _scheme_view(t: dict) -> None:
    i, s = t["id"], fixed_income.SCHEMES[t["scheme"]]
    st.subheader(s.name)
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


def _ask_instead_text(text: str) -> None:
    st.session_state["pending_question"] = text


def _ask_instead(text: str) -> None:
    st.session_state["pending_question"] = f"What is “{text}” as an investment? Explain how it works, its risks, costs and tax in India."


def _other_view(t: dict) -> None:
    st.info(f"“{t.get('typed', '')}” has no free price feed this app can read. The local model can explain what it is, its risks, costs and tax.", icon=":material/help:")
    st.button("Ask the model about it", icon=":material/forum:", on_click=_ask_instead, args=(t.get("typed", ""),), type="primary", key=f"ask_other_{t['id']}")


VIEWS = {"scheme": _scheme_view, "listed": _listed_view, "fund": _fund_view, "bond": lambda t: _bond_view(t), "fd": _fd_view, "other": _other_view}


def _answer(t: dict, model: str) -> None:
    """Everything below one message. A question turn shows its answer; an investment turn shows the matches (until one is picked), that
    pick's analysis, and, if the message also asked a question, the answer about it once the analysis is ready."""
    if t["kind"] == "question":
        _question_answer(t, model)
        return
    if t["kind"] == "compare":
        _compare_view(t, model)
        return
    if t["kind"] == "plan":
        _plan_view(t, model)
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
        elif t["view"] in ("bond", "fd"):
            st.caption(f"Fill in the form above and press the button: then your question “{t['question']}” is answered from the result.")


def _subject_of(t: dict) -> dict | None:
    """The fact sheet subject for an investment turn, once its analysis exists."""
    if t.get("kind") == "plan" and t.get("result"):
        return _plan_subject(t)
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
    if br := t.get("bond_result"):
        return {"symbol": None, "name": t["name"], "sector": "Bond", "kind": "gsec" if br["bond"].kind in ("gsec", "sdl") else "bond",
                "slab": br["bond"].tax_pct, "amount": br["bond"].price, "notes": fixed_income.bond_notes(br)}
    if fd := t.get("fd_result"):
        return {"symbol": None, "name": "Fixed deposit", "sector": "Bank deposit", "kind": "fd", "amount": fd["deposit"].amount,
                "slab": fd["deposit"].tax_pct, "notes": fd["notes"]}
    return None


def _latest_subject() -> dict | None:
    for t in reversed(_turns()):
        if s := _subject_of(t):
            return s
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


MORE_ELSEWHERE = ("For a longer explanation, ask a general AI assistant (ChatGPT, Gemini, Claude), search Google, or read SEBI's investor "
                  "site (investor.sebi.gov.in) and AMFI (amfiindia.com).")


def _answer_footer(t: dict, subject: dict | None) -> None:
    """One quiet line under an answer: what it was about, that it is done, and whether every number checked out; the steps fold away."""
    about = f"About {subject['name']}" if subject else "General question"
    if t.get("unsupported"):
        st.warning("These numbers in the answer are not in the facts Python worked out, so treat them with care: " + ", ".join(t["unsupported"][:8]),
                   icon=":material/fact_check:")
    check = ":orange[:material/build: rewritten once after a self-check]" if t.get("revised") else \
            ("" if t.get("unsupported") else ":green[:material/fact_check: every number checked]")
    done = ":green[:material/bolt:] Instant answer from the app's own explanations" if t.get("instant") else \
        f":gray[:material/history:] Saved answer from {t['reused']} (nothing new since)" if t.get("reused") else \
        f":green[:material/task_alt:] Done in {dur(t.get('seconds', 0))}"
    st.caption(" · ".join(x for x in [done, about, check,
                                       "small numbers point to the facts used" if t.get("answer") and "[F" in t["answer"] else ""] if x))
    _show_steps(t)
    if subject is None and t.get("answer"):
        if assistant.wants_long_answer(t.get("question") or t["text"]):
            st.info("Your question asked for a lot, so this answer is fuller than usual, but this app is built for short answers from facts "
                    "it has checked, not long guides. " + MORE_ELSEWHERE, icon=":material/menu_book:", title="Want more detail?")
        else:
            st.caption(":material/travel_explore: Short answer on purpose. " + MORE_ELSEWHERE)
    if subject is None and t.get("answer") and t.get("context") and not t.get("unsupported") and not t.get("instant"):
        if not t.get("learned"):
            st.caption(":material/school: **Was this helpful?** A 👍 teaches the app this answer, so future questions like it get better answers.")
        st.feedback("thumbs", key=f"fb_{t['id']}", on_change=_rate, args=(t,))
        if t.get("learned"):
            st.caption(":green[:material/school:] Kept: the next similar question gets this answer in its facts, and it is saved for fine-tuning.")


def _rate(t: dict) -> None:
    """Thumbs up on a general answer: keep it (see assistant.learn). Thumbs down: nothing is kept."""
    if st.session_state.get(f"fb_{t['id']}") == 1 and not t.get("learned"):
        t["learned"] = assistant.learn(t.get("question") or t["text"], t["answer"], t["context"])


def _question_answer(t: dict, model: str, subject: dict | None = None) -> None:
    """Show the stored answer, or write it now the first time. The question agent: Python's fact sheet, the model writes it up, and the
    self-checking loop: Python checks the draft (numbers, sections, fact ids) and, if anything is wrong, sends the model
    its own draft plus the list of problems for one rewrite. The better of the two is kept."""
    subject = subject if subject is not None else t.get("subject")
    if subject is None and model and config.GENERAL_MODEL != config.ASK_MODEL and _installed(config.GENERAL_MODEL):
        model = config.GENERAL_MODEL                          # only when a separate model for general questions is set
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
    if subject is None and (ready := assistant.instant_answer(question)):     # a term the app already explains: no model, no wait
        t.update(answer=ready, checks=["", ""], unsupported=[], seconds=0.001, instant=True,
                 steps=t.get("steps_before", []) + [("Answered from the app's own explanations", "no model needed for a term the app explains")])
        _log("ask", question, ready, model="instant (the app's own explanations)", about="nothing in particular", intent=t.get("intent", ""), seconds=0)
        st.rerun()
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
        args = (job, _history_for_model(t["id"]), question, symbol, model, subject, [] if subject is None else subject.get("required"), t.get("intent") == "question")
        if config.BACKGROUND_ANSWERS:
            threading.Thread(target=_write_answer, args=args, daemon=True).start()
        else:
            _write_answer(*args)
    _await_answer(t, model, subject, question)


def _write_answer(job: dict, history: list, question: str, symbol, model: str, subject, required, general: bool) -> None:
    """Runs in a background thread: no Streamlit calls here, only plain Python writing into `job`, which the screen polls."""
    try:
        if general:
            try:
                news.fetch_sebi()                                 # SEBI's latest releases, at most once a day
            except Exception:
                pass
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
    steps = [s for s in [("Understood the message", t["route"].split("· ")[0].replace(":material/alt_route: ", "") + " · decided by " + t["route"].split("decided by ")[-1])
                         if t.get("route") else None] if s]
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


def _compare_view(t: dict, model: str) -> None:
    """The comparison agent: every option found and analysed by Python, one side-by-side table, then the write-up."""
    if "result" not in t:
        with st.status(f"Comparing {len(t['names'])} options...", expanded=True) as status:
            st.write(f"Options: {', '.join(t['names'])} · for {_amt(t['amount'])} · tax slab {t['slab']:g}%")
            t["result"] = advisor.compare(t["names"], t["amount"], t["slab"])
            status.update(label=f"Compared: {', '.join(r['matched'] for r in t['result']['rows'])}", state="complete", expanded=False)
        _log("analysis", t["text"], "\n".join(t["result"]["subject"]["notes"]), category="compare", names=t["names"], amount=t["amount"], slab=t["slab"])
    rows = t["result"]["rows"]
    ranked = sorted((r["after_tax"] for r in rows if r["after_tax"] is not None), reverse=True)

    def _verdict(r: dict) -> str:
        if r["after_tax"] is None:
            return "No fixed return"
        if len(ranked) > 1 and r["after_tax"] == ranked[0]:
            return "Keeps the most after tax"
        if len(ranked) > 1 and r["after_tax"] == ranked[-1]:
            return "Keeps the least after tax"
        return "In between"
    risk_of = lambda r: assistant.INVESTMENT_TYPES.get(assistant.KIND_ROW.get(r["kind"], r["kind"]), ("", "not known"))[1]

    _section("①", "Who keeps the most after tax", f"For {_amt(t['amount'])} at a {t['slab']:g}% tax slab: what each option leaves you with in a year, after tax.")
    if ranked and len(ranked) > 1:
        best = next(r for r in rows if r["after_tax"] == ranked[0])
        st.success(f"**{best['name']}** keeps the most: about **{_amt(best['after_tax'] * t['amount'])} a year** after tax "
                   f"({best['after_tax']:.2%}). Risk: {risk_of(best)}.", icon=":material/emoji_events:")
    with st.container(horizontal=True):
        for r in sorted(rows, key=lambda r: -(r["after_tax"] if r["after_tax"] is not None else -1)):
            if r["after_tax"] is None:
                st.metric(r["name"][:32], "No fixed return", f"past {r['past']:.1%} a year, not a promise" if r.get("past") is not None else None,
                          delta_color="off", border=True, help=f"Matched as {r['matched']}. Risk: {risk_of(r)}.")
            else:
                st.metric(r["name"][:32], f"{_amt(r['after_tax'] * t['amount'])} a year", f"{r['after_tax']:.2%} after tax · {r['before_tax']:.2%} before",
                          delta_color="off", border=True, help=f"Matched as {r['matched']}. Risk: {risk_of(r)}. {_verdict(r)}.")
    fixed = [r for r in rows if r["before_tax"] is not None]
    if fixed:
        df = pd.DataFrame({"Option": [r["name"][:40] for r in fixed], "Before tax": [round(r["before_tax"] * 100, 2) for r in fixed],
                           "After tax": [round(r["after_tax"] * 100, 2) for r in fixed]})
        best_name = df.loc[df["After tax"].idxmax(), "Option"]
        st.echarts_chart({"legend": {}, "tooltip": {"trigger": "axis", "valueFormatter": "%.2f%%"}, "dataset": {"source": df},
                          "xAxis": {"type": "value", "axisLabel": {"formatter": "{value}%"}}, "yAxis": {"type": "category", "inverse": True},
                          "series": [{"type": "bar", "name": "Before tax", "itemStyle": {"color": "#9CA3AF"}},
                                     {"type": "bar", "name": "After tax", "itemStyle": {"color": "#0F766E"}}]},
                         height=90 + 55 * len(fixed), key=f"compare_chart_{t['id']}",
                         alt=f"Yearly return before and after tax for each option; {best_name} keeps the most after tax")
    with st.expander("② The full comparison table", icon=":material/table:"):
        st.dataframe(pd.DataFrame([{"Option": r["name"], "Ranked": _verdict(r),
                                    "After tax, a year": "no fixed return" if r["after_tax"] is None else f"{_amt(r['after_tax'] * t['amount'])} ({r['after_tax']:.2%})",
                                    "Before tax": "no fixed return" if r["before_tax"] is None else f"{r['before_tax']:.2%}",
                                    "Past yearly return": "" if r.get("past") is None else f"{r['past']:.1%} (not a promise)",
                                    "Risk": risk_of(r), "Matched as": r["matched"]} for r in rows]),
                     hide_index=True, width="stretch", alt="Each option's yearly return before and after tax, its rank, past return, risk and what it was matched to")
    st.caption("Amount and tax slab are read from your message (₹1,00,000 and 30% when not given). A fixed deposit with no rate uses the rate set in config.py, "
               "said so in the facts. " + DECISION_NOTE)
    _question_answer(t, model, t["result"]["subject"])


MONTHS_IN = {"month": 1, "3 months": 3, "6 months": 6, "year": 12}      # fixed_income's payout periods, in months


def _plan_view(t: dict, model: str) -> None:
    """The planner agent: a small form (filled from the message), a rule-based split worked out by Python, then the write-up."""
    pf, i = t["profile"], t["id"]
    _section("①", "Your situation", "Read from your message: check it, change anything, then press the button.")
    with st.form(f"plan_form_{i}", border=True):
        c = st.columns(3)
        amount = c[0].number_input("Amount (₹)", min_value=1000.0, value=float(pf.get("amount") or 500000.0), step=50000.0, format="%.0f", key=f"plan_amount_{i}")
        years = c[1].number_input("For how many years", min_value=0.5, value=float(pf.get("years") or 5.0), step=1.0, key=f"plan_years_{i}")
        goal = c[2].selectbox("Main goal", list(advisor.GOALS), index=list(advisor.GOALS).index(pf.get("goal") or "growth"), format_func=advisor.GOALS.get, key=f"plan_goal_{i}")
        c = st.columns(3)
        risk = c[0].selectbox("How much risk is fine", list(advisor.RISKS), index=list(advisor.RISKS).index(pf.get("risk") or "medium"), format_func=str.capitalize,
                              key=f"plan_risk_{i}", help="Low: you would not want to see the money fall. High: a 30-50% fall for a while would not change your plans.")
        slab = _slab(c[1], "Interest from the fixed parts is taxed at your slab.", key=f"plan_slab_{i}", value=pf.get("slab"))
        senior = c[2].toggle("Aged 60 or over", value=bool(pf.get("senior")), key=f"plan_senior_{i}", help="Opens the Senior Citizens Savings Scheme (SCSS).")
        go = st.form_submit_button("Make the plan", icon=":material/calculate:", type="primary")
    if t.get("changed"):
        st.caption(":material/edit_note: Changed from your last plan: " + ", ".join(t["changed"]))
    ready = all(pf.get(k) is not None for k in ("amount", "years", "slab"))      # run on its own only when the message gave all three
    if pf.get("focus") == "bonds":
        if go or ("bond_ran" not in t and ready):
            t.update(names=list(advisor.BOND_CHOICES), amount=amount, slab=slab, bond_ran=True,
                     used={"amount": amount, "years": years, "goal": goal, "risk": risk, "slab": slab, "senior": senior})
            t.pop("result", None); t.pop("answer", None); t.pop("revised", None)
        if "bond_ran" not in t:
            st.caption("Check the amount, years and your tax slab, then press the button.")
            return
        if years < 3:
            st.info("Under 3 years: prefer the short duration fund or a G-Sec maturing by then. The RBI bond locks money for 7 years.", icon=":material/schedule:")
        _compare_view(t, model)
        _plan_ask_box(t)
        return
    if go or ("result" not in t and ready):
        t["used"] = {"amount": amount, "years": years, "goal": goal, "risk": risk, "slab": slab, "senior": senior}
        try:
            profile = advisor.Profile(amount, years, goal, risk, slab, senior)
            t["result"] = advisor.plan(profile)
            t["plans"], t["plans_error"] = None, None
            with st.spinner("Ranking funds and simulating 5,000 futures for each plan…"):
                try:
                    t["plans"] = advisor.three_plans(profile)
                    from stock_research import ledger
                    ledger.record_plan(amount, years, t["plans"]["plans"])
                except Exception as exc:                 # no network or too little fund history: the single rule-based plan still shows
                    t["plans_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
            t.pop("answer", None)
            t.pop("revised", None)
            _log("analysis", t["text"], "\n".join(_plan_subject(t)["notes"]), category="plan",
                 inputs={"amount": amount, "years": years, "goal": goal, "risk": risk, "slab": slab, "senior": senior})
        except ValueError as exc:
            st.error(str(exc))
            return
    if "result" not in t:
        st.caption("Check the amount, years and your tax slab, then press the button.")
        return
    if t.get("plans"):
        _three_plans_block(t)
    elif t.get("plans_error"):
        st.warning("The three plans with ranges could not be worked out (" + t["plans_error"] + "). The single rule-based plan is below.",
                   icon=":material/cloud_off:")
    parts = t["result"]["parts"]
    if t.get("plans"):                               # name the Balanced plan's real funds instead of a generic "equity index fund"
        bal = next(pl for pl in t["plans"]["plans"] if pl["style"] == "balanced")
        if bal["funds"]:
            parts = [p for p in parts if p["rate"] is not None] + [
                {"part": f"{f['name']} (#{f['rank']} in {f['category']})", "amount": f["amount"], "rate": None, "periodic": None,
                 "every": None, "at_end": None, "after_tax_interest": None} for f in bal["funds"]]
    fixed = [p for p in parts if p["rate"] is not None]
    total = sum(p["amount"] for p in parts)
    _section("③" if t.get("plans") else "②", "Where the money goes" + (" · the Balanced plan in detail" if t.get("plans") else ""), f"{_amt(total)} split by fixed rules: "
             f"{t['result']['equity_share']:.0%} in shares or equity funds for growth, the rest in government-backed options.")
    left, right = st.columns([2, 3], vertical_alignment="center")
    with left:
        split = pd.DataFrame({"Part": [p["part"].split(" (")[0] for p in parts], "Amount": [p["amount"] for p in parts]})
        st.echarts_chart({"tooltip": {"trigger": "item", "valueFormatter": "%,d"}, "legend": {"bottom": 0},
                          "dataset": {"source": split},
                          "series": [{"type": "pie", "radius": ["45%", "72%"], "center": ["50%", "42%"], "label": {"formatter": "{d}%"}}]},
                         height=300, key=f"plan_chart_{t['id']}",
                         alt=f"How the {_amt(total)} is split: largest part {split.loc[split['Amount'].idxmax(), 'Part']}")
    with right:
        for p in parts:
            does = (f"pays {_amt(p['periodic'])} every {p['every']}" if p["periodic"] else
                    "grows with the market, no fixed result" if p["at_end"] is None else f"about {_amt(p['at_end'])} back at the end")
            with st.container(border=True):
                st.markdown(f"**{p['part'].split(' (')[0]}** · {_amt(p['amount'])} ({p['amount'] / total:.0%})  \n"
                            f":gray[{'market-linked' if p['rate'] is None else str(p['rate']) + '% a year'} · {does}]")
    _section("④" if t.get("plans") else "③", "What it adds up to", "Totals for the fixed parts, after tax at your slab, over each part's own term.")
    with st.container(horizontal=True):
        st.metric("Amount planned", _amt(total), border=True)
        st.metric("Fixed, government-backed", _amt(sum(p["amount"] for p in fixed)), f"{sum(p['amount'] for p in fixed) / total:.0%} of it", delta_color="off", border=True)
        st.metric("Interest after tax (fixed parts)", _amt(sum(p["after_tax_interest"] for p in fixed)) if fixed else "none", border=True,
                  help="Over each part's own term, at your tax slab. The equity part has no fixed result.")
        monthly = sum(p["periodic"] / MONTHS_IN[p["every"]] for p in parts if p["periodic"] and p["every"] in MONTHS_IN)
        if monthly:
            st.metric("Paid to you, per month", _amt(monthly), "on average" if any(p["every"] not in (None, "month") for p in parts if p["periodic"]) else None,
                      delta_color="off", border=True)
    with st.expander("The full plan table", icon=":material/table:"):
        st.dataframe([{"Part": p["part"], "Amount": _amt(p["amount"]), "Rate": "market-linked" if p["rate"] is None else f"{p['rate']}%",
                       "Paid out": "" if not p["periodic"] else f"{_amt(p['periodic'])} every {p['every']}",
                       "Back at the end": "moves with the market" if p["at_end"] is None else _amt(p["at_end"]),
                       "Interest after tax": "" if p["after_tax_interest"] is None else _amt(p["after_tax_interest"])} for p in parts], hide_index=True, width="stretch",
                     alt="Each part of the plan: amount, rate, what it pays out and what comes back at the end")
    st.caption(f"A rule-based starting point, worked out by Python: {t['result']['equity_share']:.0%} in equity, the rest in government options. "
               "The rules are listed in the facts below. " + DECISION_NOTE)
    _question_answer(t, model, _plan_subject(t))
    _plan_ask_box(t)


def _plan_ask_box(t: dict) -> None:
    """A box right under the plan, so a follow-up needs no scrolling back up; it goes to this plan's chat like the box at the top."""
    if not t.get("used"):
        return
    with st.form(f"plan_ask_{t['id']}", clear_on_submit=True, border=False):
        c = st.columns([6, 1], vertical_alignment="bottom")
        q = c[0].text_input("Ask about this plan", placeholder="What if I keep it 10 years? · I am in the 20% slab · Why so much in NSC?",
                            key=f"plan_ask_text_{t['id']}", help="A change (years, slab, amount, risk) makes a new plan; anything else is answered from this one.")
        if c[1].form_submit_button("Ask", icon=":material/send:", width="stretch") and q.strip():
            st.session_state["pending_question"], st.session_state["plan_target"] = q.strip(), t["id"]
            st.rerun()


def _plan_subject(t: dict) -> dict:
    """What the model writes from: the three plans when they were worked out, else the single rule-based plan."""
    return t["plans"]["subject"] if t.get("plans") else t["result"]["subject"]


PLAN_COLOUR = {"safe": "#0B84E5", "balanced": "#0F766E", "growth": "#E2590F"}


def _three_plans_block(t: dict) -> None:
    """Three plans side by side: how much goes where, which funds, and the bad / typical / good case after tax, year by year."""
    plans, pf = t["plans"]["plans"], t["result"]["subject"]
    put_in = plans[0]["sim"]["final"]["put_in"]
    _section("②", "Three ways to do it", f"Same {_amt(put_in)}, three equity shares. Ranges replay the chosen funds' real past returns "
             "(5,000 simulated futures, after tax): bad case = 1 in 10 did worse.")
    cols = st.columns(3, gap="small")
    for col, pl in zip(cols, plans):
        f = pl["sim"]["final"]
        with col, st.container(border=True):
            st.markdown(f"#### :{'blue' if pl['style'] == 'safe' else 'green' if pl['style'] == 'balanced' else 'orange'}[{pl['label']}]")
            st.caption(f"{pl['equity_share']:.0%} equity · {1 - pl['equity_share']:.0%} fixed")
            st.metric("Typical at the end", _amt(f["p50"]), f"≈ {f['yearly_p50']:.1%} a year", delta_color="off")
            st.markdown(f":red[Bad case {_amt(f['p10'])}] · :green[good {_amt(f['p90'])}]")
            st.caption(f"Chance of ending below {_amt(put_in)}: **{f['loss_chance']:.0%}**" +
                       (f" · equity part dips {-f['equity_dip']:.0%} along the way in a bad stretch" if pl["equity"] else ""))
            st.caption(f":material/hourglass_top: Bad case above what you put in from **year {f['safe_year']:g}**" if f["safe_year"] else
                       ":material/hourglass_top: Bad case stays below what you put in: give it more years")
            lines = [f"- {_amt(x['amount'])} · {x['part'].split(' (')[0]} ({x['rate']}%)" for x in pl["parts"]]
            lines += [f"- {_amt(x['amount'])} · **{x['name']}** :gray[(#{x['rank']} {x['category']})]" for x in pl["funds"]]
            st.markdown("\n".join(lines))
    fig = go.Figure()
    for pl in plans:
        s_, c = pl["sim"], PLAN_COLOUR[pl["style"]]
        x = [0] + s_["years"]
        fig.add_trace(go.Scatter(x=x + x[::-1], y=[put_in] + s_["p90"] + (s_["p10"][::-1] + [put_in]), fill="toself", fillcolor=c, opacity=0.12,
                                 line=dict(width=0), hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=x, y=[put_in] + s_["p50"], mode="lines+markers", name=pl["label"], line=dict(color=c, width=2.5),
                                 hovertemplate=pl["label"] + " · year %{x}: typical ₹%{y:,.0f}<extra></extra>"))
    fig.add_hline(y=put_in, line=dict(color="#9CA3AF", dash="dot", width=1), annotation_text="put in", annotation_position="bottom right")
    fig.update_layout(height=320, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h", y=1.08), dragmode=False,
                      xaxis_title="Years", yaxis_title="Value after tax (₹)", yaxis=dict(tickformat=",.0f"))
    st.plotly_chart(fig, width="stretch", key=f"plans_chart_{t['id']}", config={"displayModeBar": False},
                    alt="Typical value of each plan year by year, with a shaded band from the bad case to the good case")
    if md := t["plans"].get("mood"):
        rec = md["record"]
        with st.container(border=True):
            st.markdown(f"**:material/thermostat: Market right now: :{MOOD_COLOUR[md['mood']]}[{md['mood']}]** · put **{md['now_share']:.0%}** of "
                        f"the equity part in now and the rest in equal monthly parts over **{md['months']} months**.")
            st.caption(f"Nifty {md['nifty']:,.0f} ({md['from_high']:+.1%} from its 1-year high), {md['trend']}; {md['falls']} days of 1%+ falls in the "
                       f"last 25 sessions; India VIX {md['vix']:.1f}. Since {md['since'][:4]}, Nifty was higher 3 months later "
                       + ", ".join(f"{rec[k]['up_share']:.0%} of the time after {k}" for k in ("calm", "nervous", "fearful") if rec[k]["days"] >= 20)
                       + " readings: fear has been a better time to buy than calm.")
    st.caption("Lines: typical case. Shaded: bad to good case. " + ("Put the equity part in at the pace in the box above. " if t["plans"].get("mood") else
               "Put the equity part in through monthly instalments over 6-12 months. ") +
               "Ranges replay up to 10 years of real fund history (a young fund's earlier months use its category's average); a crash worse "
               "than any in that history is not in them.")


def _clear_turns(store: str = "turns") -> None:
    st.session_state[store] = []


ROUTE_NOTE = {"investment": "Looking it up", "investment_question": "A question about a named investment: looking it up, then answering",
              "followup": "A follow-up about the investment above", "question": "A general question",
              "compare": "A comparison: each option is analysed, then compared side by side", "plan": "A plan: a rule-based split worked out by Python"}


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
            st.chat_input("Type an investment (ITC, Parag Parikh Flexi Cap, Navi Finserv NCD) or ask anything (Is MIS good for retirees?)",
                          key="chat_input", on_submit=_queue_prompt)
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
    elif not turns and not prompt:
        with st.expander("What can this app do?", icon=":material/help:", key=f"about_{st.session_state.get('_store', 'turns')}"):
            st.markdown(ABOUT_APP)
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


def _open_plan(turns: list[dict]) -> dict | None:
    """The plan the chat is on: the latest turn if it is a plan that has run, or the plan the latest follow-up was about."""
    if (target := st.session_state.pop("plan_target", None)) is not None:          # asked from the box under one plan
        return next((x for x in turns if x["id"] == target and x.get("used")), None)
    if not turns:
        return None
    last = turns[-1]
    if last.get("plan_of"):
        last = next((x for x in turns if x["id"] == last["plan_of"]), {})
    return last if last.get("kind") == "plan" and last.get("used") else None


def _new_message(prompt: str, model: str, turns: list[dict]) -> None:
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(prompt)
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        with st.spinner("Working out what you are asking..."):
            subject = _latest_subject()
            r = assistant.route(prompt, has_subject=subject is not None)
        targeted = st.session_state.get("plan_target") is not None   # typed in the box under a plan: it is about that plan
        last_plan = _open_plan(turns)                         # the plan chat carries on while the talk stays on the plan
        changed = advisor.plan_change(last_plan["used"], prompt) if last_plan else {}
        if r["agent"] in ("compare", "plan", "investment") or r["intent"] == "followup":
            _warm_now(model)                                  # load the answer model while the investment's data is fetched
        if r["agent"] == "compare" and not (last_plan and (changed or targeted)):
            t = {"id": _new_id(), "kind": "compare", "text": prompt, "names": r["names"], "amount": advisor.parse_amount(prompt) or 100000.0,
                 "slab": advisor.parse_slab(prompt) or 30.0}
            turns.append(t)
        elif r["agent"] == "plan" and not last_plan:
            t = {"id": _new_id(), "kind": "plan", "text": prompt,
                 "profile": {**advisor.profile_from_text(prompt), "focus": "bonds" if assistant.BOND_WORDS_RE.search(prompt) else None}}
            turns.append(t)
        elif last_plan and (changed or targeted or r["agent"] not in ("investment", "compare")):     # {field: new value} changes it
            if changed:
                t = {"id": _new_id(), "kind": "plan", "text": prompt, "profile": {**last_plan["used"], **changed, "focus": last_plan["profile"].get("focus")},
                     "changed": [f"{k} {last_plan['used'][k]} → {v}" for k, v in changed.items()]}
            else:                                             # nothing to change: answer it from the plan's own facts
                t = {"id": _new_id(), "kind": "question", "text": prompt, "intent": "followup", "subject": _subject_of(last_plan), "plan_of": last_plan["id"]}
                r = {**r, "intent": "followup"}
            turns.append(t)
        elif r["agent"] == "investment":
            t = _lookup(r["name"], r.get("found"), question=prompt if r["intent"] == "investment_question" else "")
        else:
            t = {"id": _new_id(), "kind": "question", "text": prompt, "intent": r["intent"], "subject": subject if r["intent"] == "followup" else None}
            turns.append(t)
        t["intent"], t["route"] = r["intent"], f":material/alt_route: {ROUTE_NOTE[r['intent']]} · decided by {r['how']}"
        _answer(t, model)


# ---------------------------------------------------------------- bonds

def _bond_lookup(t: dict, text: str) -> None:
    with st.status(f"Looking up “{text}” online...", expanded=True) as status:
        try:
            found = fixed_income.lookup(text, progress=lambda r: st.write(
                f"{':green[✓]' if r['ok'] else ':red[✗]'} **{r['step'].capitalize()}** ({dur(r['seconds'])})" + ("" if r["ok"] else f": {r.get('detail', '')}")))
        except ValueError as exc:
            status.update(label="Nothing to look up online", state="error")
            t["bond_note"] = str(exc)
            return
        status.update(label="Found what could be found online", state="complete", expanded=False)
    t["bond_lookup"] = found


def _bond_found(t: dict, found: dict) -> None:
    """What the internet gave us, shown before the form so the person can see what the analysis will use."""
    with st.container(border=True):
        st.markdown(f"#### What was found online for “{found['issuer'] or 'this bond'}”")
        cols = st.columns(2)
        bench = found["benchmark"]
        cols[0].metric("Government 10-year bond pays", f"{bench[0]:.2%}" if bench else "not available", border=True,
                       help=fixed_income.BOND_HELP["gsec"] + (f" As of {bench[1]}." if bench and bench[1] else " The page could not be read just now, so this comparison is skipped."))
        if found["candidates"]:
            labels = [f"{c['name']} · {c['symbol']}" for c in found["candidates"]] + ["None of these"]
            cols[1].selectbox("Listed company behind the bond", labels, key=f"bond_issuer_{t['id']}",
                              help="Found by name. A bond is only as safe as the company that must repay it, so we check this company's health. Pick 'None of these' if it is not the right one.")
        elif found["kind_guess"] in ("corporate", "taxfree"):
            cols[1].caption("No listed company matched that name, so the borrower's own health could not be checked.")
        if found.get("terms"):
            terms = found["terms"]
            pick = st.selectbox("Which bond is it?", range(len(terms)), index=fixed_income.best_bond(terms, t["text"]), key=f"bond_pick_{t['id']}",
                                format_func=lambda n: f"{terms[n]['name']} · {terms[n]['isin']} · {terms[n]['coupon']:g}% · {terms[n]['freq_text'] or 'payouts n/a'} · "
                                                      f"matures {terms[n]['maturity']} · {terms[n]['rating'] or 'rating n/a'}{' (' + terms[n]['agency'] + ')' if terms[n]['agency'] else ''} · yield {terms[n]['ytm']:g}%",
                                help=f"{len(terms)} found on a bond platform and on NSE's list of bonds traded today. The form below is filled from the one picked: check it against your broker app.")
            tm = terms[pick]
            if fixed_income.typed_terms(t["text"]) and fixed_income.bond_match(terms, t["text"]) is None:
                st.warning(f"No bond matching \"{t['text']}\" was found; the ones listed are this borrower's other bonds. If yours is not there, "
                           "type its terms from your broker app below.", icon=":material/search_off:")
            src = (f"NSE's list of bonds traded today (last price ₹{tm['price']:,.2f})" if tm.get("source") == "NSE"
                   else f"[its public page]({tm['url']}), price worked out from the quoted {tm['ytm']:g}% yield")
            st.caption(f":green[✓] Terms filled in from {src}." + (f" :orange[Check: {tm['check']}.]" if tm.get("check") else ""))
        else:
            st.warning("No listed bonds were found for this borrower on the bond platform or on NSE today. Many NCDs trade only on BSE or "
                       "rarely trade: type the terms from your broker app or the offer document below.", icon=":material/search_off:")
        if found["news"]:
            st.markdown("**Recent news about its bonds and borrowing**")
            for n in found["news"][:5]:
                st.markdown(f"{TONE_ICON[n['tone']]} [{n['title']}]({n['url']})" if n.get("url") else f"{TONE_ICON[n['tone']]} {n['title']}",
                            help=f"{n['source']} · {n['published']}" + (" · about a rating or default" if n["rating"] else ""))
        elif found["news"] is not None:
            st.caption("No recent headlines were found.")


def _bond_form(i: int, guess: str, tm: dict | None = None) -> fixed_income.Bond | None:
    """The bond's terms. When they were found online they are filled in (the key carries the ISIN, so picking another bond refills the form)."""
    tm = tm or {}
    k = f"{i}_{tm.get('isin', '')}"
    rating = fixed_income.rating_choice(tm["rating"]) if tm.get("rating") else "Not sure"
    freqs = [1, 2, 4, 12]
    with st.form(f"bond_form_{k}", border=True):
        st.markdown("Check the bond's terms below (filled in from its public page) and change anything that differs from your broker app." if tm else
                    "Type the bond's own terms, from its offer document or your broker app.")
        c = st.columns(3)
        kinds = list(fixed_income.BOND_TYPES)
        kind = c[0].selectbox("Type of bond", kinds, index=kinds.index(guess) if guess in kinds else 0, format_func=fixed_income.BOND_TYPES.get, key=f"bond_kind_{k}",
                              help="G-Secs and SDLs are government loans. SGBs pay 2.5% plus the gold price. Tax-free bonds pay interest that is free of income tax.")
        face = c[1].number_input("Printed value (₹)", min_value=1.0, value=tm.get("face", 1000.0), key=f"bond_face_{k}",
                                 help="The amount printed on the bond that is repaid at the end (G-Secs: ₹100; many company bonds: ₹1,000 or ₹10,000).")
        price = c[2].number_input("Price you would pay (₹)", min_value=0.01, value=tm.get("price", 1000.0), key=f"bond_price_{k}",
                                  help="The quoted price for one bond of that printed value. Below the printed value is a discount; above is a premium.")
        c = st.columns(4)
        coupon = c[0].number_input("Yearly interest (%)", min_value=0.0, max_value=40.0, value=tm.get("coupon", 8.5), step=0.05, key=f"bond_coupon_{k}", help=fixed_income.BOND_HELP["coupon"] + " For an SGB, enter 2.5.")
        years = c[1].number_input("Years left until repaid", min_value=0.1, value=float(tm.get("years", 5.0)), step=0.5, key=f"bond_years_{k}", help=fixed_income.BOND_HELP["years"])
        freq = c[2].selectbox("Interest payments a year", freqs, index=freqs.index(tm["freq"]) if tm.get("freq") in freqs else 0, key=f"bond_freq_{k}", help="G-Secs and SGBs pay twice a year. Company bonds often pay once a year or monthly.")
        rating = c[3].selectbox("Credit rating", fixed_income.RATINGS, index=fixed_income.RATINGS.index(rating), key=f"bond_rating_{k}", help=fixed_income.BOND_HELP["rating"] + " Look it up in the offer document if you are not sure.")
        c = st.columns(2)
        tax = _slab(c[0], "Interest on most bonds is taxed at your slab. Tax-free bonds ignore this.", key=f"bond_tax_{k}")
        fd = c[1].number_input("What a bank FD pays you (%)", min_value=0.0, max_value=20.0, value=7.0, step=0.1, key=f"bond_fd_{k}",
                               help="Used to see whether the bond pays more than a plain bank deposit.")
        if st.form_submit_button("Analyse this bond", icon=":material/calculate:", type="primary"):
            return fixed_income.Bond(kind, face, coupon, price, years, int(freq), rating, tax, fd)
    return None


def _issuer_card(t: dict, found: dict) -> dict | None:
    """Run the full company analysis (prices, statements, news, fetched in parallel) on the company picked as the borrower."""
    label = st.session_state.get(f"bond_issuer_{t['id']}")
    pick = next((c for c in found["candidates"] if label == f"{c['name']} · {c['symbol']}"), None) if label else (found["candidates"][0] if found["candidates"] else None)
    if not pick:
        return None
    cards = st.session_state.setdefault("cards", {})
    if pick["symbol"] not in cards:
        with st.spinner(f"Checking the health of {pick['name']}..."):
            try:
                cards[pick["symbol"]] = research.analyse_listed(pick["symbol"], pick["name"], pick["kind"])
            except Exception as exc:
                st.warning(f"Could not check {pick['name']}: {type(exc).__name__}: {str(exc)[:100]}")
                return None
    return cards[pick["symbol"]]


def _bond_result(o: dict) -> None:
    b: fixed_income.Bond = o["bond"]
    st.divider()
    st.subheader(o["type_name"])
    st.caption(f"Printed value {_money(b.face)} · price {_money(b.price)} · {b.coupon_pct:g}% yearly interest · {b.years:g} years left · rating: {b.rating}")
    cols = st.columns(4)
    cols[0].metric("Yearly return if held to the end", "n/a" if o["ytm"] is None else f"{o['ytm']:.2%}", border=True,
                   help=fixed_income.BOND_HELP["ytm"] if o["ytm"] is not None else "Not worked out for this bond: a gold bond is repaid at the gold price, not a fixed amount.")
    cols[1].metric("Interest as % of the price", f"{o['current_yield']:.2%}", border=True, help=fixed_income.BOND_HELP["current_yield"])
    cols[2].metric("Yearly return after tax", "n/a" if o["after_tax"] is None else f"{o['after_tax']:.2%}", border=True, help=fixed_income.BOND_HELP["aftertax"])
    cols[3].metric("How much the price reacts to interest rates", "n/a" if o["duration"] is None else f"{o['duration']:.1f} years", border=True, help=fixed_income.BOND_HELP["duration"])
    if o["spread"] is not None:
        st.progress(min(1.0, max(0.0, (o["spread"] + 0.02) / 0.06)), text=f"Compared with a bank FD: {o['spread'] * 100:+.2f} points a year (the bar runs from 2 points below to 4 above)")
    buy, sell = st.tabs([":green[:material/trending_up:] Path 1: if you are thinking of buying", ":red[:material/trending_down:] Path 2: if you are thinking of selling"])
    with buy:
        st.caption("Questions a buyer asks before getting in. Each tag shows which way the facts point.")
        for q in o["buy"]:
            _question(q, BUY_LABEL)
        with st.container(border=True):
            st.markdown(f"#### If you decide to buy: how long to hold\n**{o['hold']['range'].capitalize()}**", help="Worked out from the bond's own terms (when it is repaid and how much its price reacts to interest rates), not from a forecast.")
            st.markdown(o["hold"]["why"])
    with sell:
        st.caption("Questions a seller, or someone who already owns it, asks before getting out. These are different questions from the buyer's.")
        for q in o["sell"]:
            _question(q, SELL_LABEL)
    used = [x for x, ok in (("the government bond yield", o["ctx"].get("benchmark")), ("the issuer's company health check", o["ctx"].get("issuer")), ("recent news", o["ctx"].get("news"))) if ok]
    st.caption("Fetched online and used here: " + (", ".join(used) if used else "nothing (every online lookup failed or found no match)") + ". The bond's own terms are the ones you typed.")
    st.caption(DECISION_NOTE)


def _bond_view(t: dict) -> None:
    found = t.get("bond_lookup")
    if found:
        _bond_found(t, found)
    elif t.get("bond_note"):
        st.caption(t["bond_note"])
    terms = (found or {}).get("terms") or []
    tm = terms[st.session_state.get(f"bond_pick_{t['id']}", fixed_income.best_bond(terms, t["text"]))] if terms else None
    b = _bond_form(t["id"], found["kind_guess"] if found else "corporate", tm)
    if b:
        try:
            ctx = {"benchmark": found["benchmark"], "news": found["news"], "issuer": _issuer_card(t, found)} if found else {}
            ctx = {k: v for k, v in ctx.items() if v is not None}
            t["bond_result"] = fixed_income.analyse_bond(b, ctx)
            _log("analysis", t["text"], "\n".join(fixed_income.bond_notes(t["bond_result"])), picked=fixed_income.BOND_TYPES[b.kind], category="bond", inputs=vars(b),
                 fetched=sorted(ctx))
        except ValueError as exc:
            t.pop("bond_result", None)
            st.error(str(exc))
    if res := t.get("bond_result"):
        _bond_result(res)


def _log(kind: str, query: str, response: str, **meta) -> None:
    """Save to the database and data/logs/queries.log straight away; logging must never break the screen."""
    try:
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
    return "red" if AVOID_WORDS.search(decision) or "not good" in decision.lower() or "poor" in decision.lower() else \
           "green" if BUY_WORDS.search(decision) or "good for" in decision.lower() or "strong buy" in decision.lower() else "gray"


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
    return rows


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
        st.caption(f"Every decision is written down with its price and checked when its time is up: {card['total']} so far, "
                   f"{card['open']} not due yet. A buy call is right if the price was higher by then, an avoid call if it was not; "
                   "'wait' is not scored. Plans are checked against their own range.")
        if card["shares"]:
            st.dataframe(pd.DataFrame([{"Time frame": portfolio.HORIZONS[h], "Calls checked": s["calls"], "Right": s["right_share"],
                                        "Average return after": s["avg_ret"]} for h, s in card["shares"].items()]),
                         hide_index=True, width="stretch",
                         column_config={"Right": st.column_config.NumberColumn(format="percent"),
                                        "Average return after": st.column_config.NumberColumn(format="percent")})
        if card["plans"]:
            st.caption("Plans: " + " · ".join(f"{n} {where}" for where, n in card["plans"].items()))
        if card["recent"]:
            st.caption("Latest checked: " + " · ".join(f"{r['subject']} {r['decision'].lower()} → {r['ret']:+.1%} ({r['verdict']})"
                                                        for r in card["recent"][:3]))
        elif not scored:
            st.caption("Nothing has fallen due yet: the first 1-month calls are checked 30 days after they were made.")


SLABS = [0, 5, 10, 15, 20, 25, 30]


@st.dialog("My holdings", width="large")
def _holdings_dialog() -> None:
    """What you own: value, exact tax if sold today, when waiting saves tax, tax-free gain booking, and warning signs per holding."""
    from datetime import date
    from stock_research import holdings
    with st.expander("Add a purchase", icon=":material/add_circle:", expanded=not holdings.lots()):
        kind = st.segmented_control("What", ["Share", "Mutual fund"], default="Share", key="h_kind")
        if kind == "Mutual fund":
            q = st.text_input("Fund name", key="h_fund_q", placeholder="e.g. Parag Parikh Flexi Cap")
            found = products.search_funds(q) if len(q.strip()) >= 3 else []
            pick = st.selectbox("Which one", found, format_func=lambda f: f["name"], key="h_fund_pick") if found else None
        else:
            sym = st.text_input("NSE symbol", key="h_sym", placeholder="e.g. ITC").strip().upper()
        with st.form("h_add", border=False):
            c = st.columns(3)
            qty = c[0].number_input("Units" if kind == "Mutual fund" else "Shares", min_value=0.0, step=1.0, key="h_qty")
            price = c[1].number_input("Buy price / NAV (₹)", min_value=0.0, step=1.0, format="%.2f", key="h_price")
            when = c[2].date_input("Bought on", value=date.today(), max_value=date.today(), key="h_date")
            if st.form_submit_button("Add", icon=":material/add:", type="primary"):
                try:
                    if kind == "Mutual fund":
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
        rows.append({"Holding": lot["name"], "Qty": lot["qty"], "Bought": lot["buy_date"], "Buy": lot["buy_price"], "Now": r["price"],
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
    show_all = st.toggle("Show every share, not only those passing all tests", key="scan_all")
    rows = ok if show_all else [r for r in ok if r["passed"] == r["out_of"]]
    st.caption(f"{scanner.INDEXES[key]} · {len(ok)} checked on {res['as_of']}" + (f", {res['failed']} could not be read" if res["failed"] else "")
               + f" · **{sum(r['passed'] == r['out_of'] for r in ok)}** pass every test. Strong business: health 60/100+, at most one warning. "
               "Fair price: within 15% of fair value, or the price assumes little more than the business shows (growth for companies, return on "
               "equity for banks and NBFCs; skipped for insurers). "
               "Rising: above its 50- and 200-day averages.")
    mark = {True: "✅", False: "—", None: "n/a"}
    st.dataframe(pd.DataFrame([{"Share": r["symbol"], "Company": r["name"], "Industry": r["industry"], "Passed": f"{r['passed']}/{r['out_of']}",
                                "Strong": mark[r["strong"]], "Fair price": mark[r["fair"]], "Rising": mark[r["rising"]], "Health": r["score"],
                                "Price": r["price"], "Fair value": r["fair_value"], "Valued on": r.get("method"),
                                "Price assumes": r.get("implied"), "Business shows": r.get("actual"),
                                "Of": {"roe": "return on equity", "growth": "growth a year"}.get(r.get("measure"), ""),
                                "1 year": r["return_1y"]} for r in rows]),
                 hide_index=True, width="stretch", height=380,
                 column_config={"Price": st.column_config.NumberColumn(format="₹%.2f"), "Fair value": st.column_config.NumberColumn(format="₹%.0f"),
                                **{k: st.column_config.NumberColumn(format="percent") for k in ("Price assumes", "Business shows", "1 year")},
                                "Health": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d")})
    if rows:
        c = st.columns([2, 1], vertical_alignment="bottom")
        pick = c[0].selectbox("Open one as a full card", [r["symbol"] for r in rows], key="scan_pick")
        if c[1].button("Open", icon=":material/open_in_new:", type="primary", key="scan_open"):
            st.session_state["pending_question"] = pick
            st.rerun()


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
        tiers = [(name, t["listing"]) for name, t in ev["tiers"].items() if t["listing"].get("n", 0) >= ipo.MIN_SAMPLE]
        fig = go.Figure(go.Bar(x=[n for n, _ in tiers], y=[x["median"] for _, x in tiers], text=[f"{x['median']:+.0%}" for _, x in tiers],
                               marker_color=["#0F766E" if n == v["tier"] else "#9CA3AF" for n, _ in tiers],
                               hovertemplate="%{x}: median listing gain %{y:+.0%}<extra></extra>"))
        fig.update_layout(height=220, margin=dict(t=10, b=10, l=10, r=10), dragmode=False, yaxis=dict(tickformat="+.0%"),
                          xaxis_title="Times the institutions' part was subscribed")
        st.plotly_chart(fig, width="stretch", key=f"ipo_ev_{pick['symbol']}", config={"displayModeBar": False},
                        alt="Median listing-day gain of past IPOs by institutional demand, this IPO's group highlighted")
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
        if st.button("IPOs: apply or skip?", icon=":material/rocket_launch:", key="open_ipos", width="stretch") \
                or st.session_state.pop("reopen_ipos", False):
            _ipo_dialog()
        _track_record()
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
[class*="st-key-bar_"] details, [class*="st-key-fund_bar"] details, [class*="st-key-fd_bar"] details {
  border: 1px solid rgba(15,118,110,.40) !important; border-left: 4px solid #0F766E !important; border-radius: .75rem; overflow: hidden; }
[class*="st-key-bar_"] summary, [class*="st-key-fund_bar"] summary, [class*="st-key-fd_bar"] summary {
  background: rgba(15,118,110,.16); font-weight: 600; }
[class*="st-key-bar_"] summary:hover, [class*="st-key-fund_bar"] summary:hover, [class*="st-key-fd_bar"] summary:hover { background: rgba(15,118,110,.26); }
[class*="st-key-bar_"] details[open] > summary, [class*="st-key-fund_bar"] details[open] > summary, [class*="st-key-fd_bar"] details[open] > summary {
  border-bottom: 1px solid rgba(15,118,110,.35); }
[class*="st-key-bar_"] [data-testid="stExpanderDetails"], [class*="st-key-fund_bar"] [data-testid="stExpanderDetails"],
[class*="st-key-fd_bar"] [data-testid="stExpanderDetails"] { background: rgba(128,128,128,.06); padding-top: .9rem; }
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
    head = st.columns([3, 3.2, 1.5], vertical_alignment="top")
    with head[0]:
        st.title("Stock helper", icon=":material/candlestick_chart:")
        st.caption("Research for Indian investments · Python does the numbers, a local model writes them up")
    model = ""
    with head[1], st.container(key="hdr-time"):
        market_status()
    with head[2]:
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
