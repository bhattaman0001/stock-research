from datetime import datetime

import pytest
from streamlit.testing.v1 import AppTest

from stock_research import app as home, assistant, fixed_income, market_data, products, research

SCRIPT = "from stock_research import app\napp.page_home()"


def card(kind="stock"):
    return {
        "symbol": "ABC", "name": "Abc Ltd", "kind": kind, "sector": "IT", "made": "2026-12-13", "note": "",
        "facts": {"as_of": "11 Dec 2026", "open": 100.0, "close": 102.5, "prev_close": 101.0, "change_pct": 1.49, "high52": 130.0, "low52": 80.0, "pos52": 0.45, "return1y": 0.12, "max_drawdown1y": -0.2},
        "snap": {"trend": "uptrend"}, "quality": {"score": 71.0, "coverage": 0.9}, "flags": ["debt/equity above 1.0"],
        "gauges": [{"metric": "roe", "group": "Profitability", "label": "Return on equity", "value_text": "20.0%", "frac": 1.0, "word": "Strong", "colour": "green", "period": "Year ended Mar 2026", "help": "Profit on owners' money."},
                   {"metric": "pe", "group": "Valuation", "label": "Price to earnings", "value_text": "22.00", "frac": None, "word": "", "colour": "", "period": "As of 13 Dec 2026", "help": "Price per ₹1 of profit."}],
        "headlines": [{"title": f"Headline {i}", "source": "ET", "published": "2026-12-1%d" % i, "tone": "positive" if i % 2 else "neutral", "url": "https://x.test/%d" % i} for i in range(5)],
        "buy": [{"q": "Is it a good business?", "light": "pro", "answer": "Health score 71 out of 100.", "help": "What a trend is."},
                {"q": "Is the price fair?", "light": "con", "answer": "Near its 1-year high.", "help": ""}],
        "sell": [{"q": "Has it already gone up a lot?", "light": "pro", "answer": "Up 12% in a year.", "help": "About a year."},
                 {"q": "What does selling cost?", "light": "neutral", "answer": "About ₹70 on ₹50,000.", "help": ""}],
        "stats": [{"horizon": "1 year", "days": 252, "windows": 500, "positive": 0.65, "median": 0.07, "bad_case": -0.2}],
        "holding": {"range": "about 1 year", "why": ["Held 1 year: profit 65% of the time."]},
        "steps": [{"step": "prices", "ok": True, "detail": "1 new rows", "seconds": 0.4}, {"step": "news", "ok": False, "detail": "HTTPError", "seconds": 0.2}],
    }


def full(at):
    """Door 1 shows the mentor card first; tests of the full card switch every share to "Full report" (Plan 20)."""
    for s in at.get("button_group"):
        if "Full report" in (s.options or []) and s.value != "Full report":
            s.set_value("Full report")
    return at.run()


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["qwen2.5:7b-instruct", "gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: card(kind) | {"symbol": sym, "name": name})
    at = AppTest.from_string(SCRIPT, default_timeout=30)
    return at.run()


def md(at):
    """All visible text: markdown elements and captions."""
    return " ".join(m.value for m in at.markdown) + " " + " ".join(c.value for c in at.caption)


def test_the_screen_opens_with_one_chat_box_and_every_local_model_listed(app):
    assert not app.exception
    assert not app.get("button_group") or "Look up any investment" not in app.get("button_group")[0].options      # no more two tabs
    assert app.selectbox(key="ask_model").options == ["qwen2.5:7b-instruct", "gemma4:12b"]
    assert app.selectbox(key="ask_model").value == "gemma4:12b"                       # the default writer, chosen by the side-by-side test
    assert app.chat_input(key="chat_input") and not app.main.expander
    assert not any(jargon in md(app) for jargon in ("REIT", "ETF", "RSI", "ROE"))                  # the first screen uses everyday words


def test_a_typed_name_gives_the_full_card_with_two_paths_and_hover_text(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("abc").run(); full(app)
    assert not app.exception
    text_ = " ".join(m.value for m in app.markdown)
    assert "Last stored close · 11 Dec 2026" in text_ and "## ₹102.50" in text_ and "company · " in text_ and "news" in text_.lower()
    bars = [e.label for e in app.expander]
    assert bars[0].startswith("① Price today · ₹") and not any("intraday" in b.lower() for b in bars) and not any("The last year on a chart" in b for b in bars)
    text = md(app)
    for part in ("Is it a good business?", "Is the price fair?", "Headline 0", "Headline 4", "on the owners' money", "Yes", "Good to know"):
        assert part in text
    assert len(app.progress) >= 1 and "1-year low **₹80.00** · high **₹130.00**" in text_      # health score bar; the year as one plain line
    helped = [m for m in app.markdown if m.help]
    assert any("Profit on owners" in (m.help or "") for m in helped)
    assert "Some data could not be fetched" in " ".join(w.value for w in app.warning)           # the failed news step is shown, not hidden
    advice = text.lower().replace(home.DECISION_NOTE.lower(), "")                              # the disclaimer itself says "whether you should buy or sell"
    assert not any(w in advice for w in ("you should buy", "you should sell", "we recommend", "must buy"))


def test_an_unclear_name_asks_which_one_and_picking_runs_the_analysis(app, monkeypatch):
    found = [{"symbol": "ITC", "name": "ITC Limited", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"},
             {"symbol": "ITCHOTELS", "name": "ITC Hotels Limited", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}]
    monkeypatch.setattr(market_data, "search_listed", lambda q: found)
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("itc ltd").run(); full(app)
    assert "Pick the one you mean" in md(app) and not app.metric
    app.button(key="choice_0_1").click().run(); full(app)
    assert not app.exception and "## ₹" in md(app) and "ITC Hotels Limited" in " ".join(s.value for s in app.subheader)


def test_an_exact_ticker_skips_the_question(app, monkeypatch):
    found = [{"symbol": "ITC", "name": "ITC Limited", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"},
             {"symbol": "ITCHOTELS", "name": "ITC Hotels", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}]
    monkeypatch.setattr(market_data, "search_listed", lambda q: found)
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("itc").run(); full(app)
    assert "## ₹" in md(app) and "Pick the one" not in md(app)


def test_nothing_found_says_so_and_explains_bse_codes(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("532540").run()
    msg = " ".join(w.value for w in app.warning)
    assert "Nothing listed on NSE or BSE matched" in msg and "BSE scrip codes" in msg and "pick another type above" in msg
    assert not [b for b in app.button if b.key and b.key.startswith("choice_")]                     # the type is picked above, so no type menu


def test_a_failed_search_or_analysis_is_explained_not_a_crash(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: 1 / 0)
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("abc").run()
    assert not app.exception and "Could not search listed shares" in md(app)
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(research, "analyse_listed", lambda *a, **k: (_ for _ in ()).throw(ValueError("No price history could be loaded for ABC.")))
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("abc").run()
    assert not app.exception and "No price history" in " ".join(e.value for e in app.error)


def test_every_query_and_its_answer_stay_on_the_page_like_a_chat(app, monkeypatch):
    for sym in ("AAA", "BBB"):
        monkeypatch.setattr(market_data, "search_listed", lambda q, s=sym: [{"symbol": s, "name": s + " Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
        app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value(sym).run(); full(app)
    assert not app.exception
    assert [m.name for m in app.chat_message] == ["user", "assistant", "user", "assistant"]
    heads = " ".join(s.value for s in app.subheader)
    assert "AAA Ltd" in heads and "BBB Ltd" in heads and heads.index("BBB Ltd") < heads.index("AAA Ltd")     # newest first, right under the chat box
    app.button(key="clear_turns").click().run()
    assert not app.chat_message and not app.main.expander


def test_an_earlier_answer_still_works_after_a_new_query(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.selectbox(key="inv_type").set_value("scheme"); app.chat_input(key="chat_input").set_value("Post Office Monthly Income Scheme").run()
    app.button(key="choice_0_0").click().run()
    app.selectbox(key="inv_type").set_value("scheme"); app.chat_input(key="chat_input").set_value("PPF").run()
    app.button(key="choice_1_0").click().run()
    [b for b in app.main.get("form_submit_button") if b.label == "Work it out"][-1].click().run()   # the MIS form from the first query (newest is on top)
    whats = [w for t in app.main.table if "What" in t.value for w in t.value["What"]]
    assert not app.exception and "Paid to you every month" in whats and "PPF" in md(app)






















def test_a_stopped_model_does_not_block_looking_things_up(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: 1 / 0)
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    assert not at.exception and "The local model is not running." in [e.value for e in at.error] and at.chat_input(key="chat_input")


@pytest.mark.parametrize("hour, state, colour", [(10, "open", "46,160,67"), (9, "pre-open", "245,166,35"), (20, "closed", None)])
def test_the_page_turns_green_while_the_market_is_open(app, monkeypatch, hour, state, colour):
    real = market_data.status
    monkeypatch.setattr(market_data, "status", lambda now=None: real(datetime(2026, 12, 14, hour, 5 if state == "pre-open" else 0, tzinfo=market_data.IST)))
    app.run()
    html = " ".join(h.value for h in app.html)
    assert (colour in html) if colour else not any(c in html for c in ("46,160,67", "245,166,35"))       # closed: no market tint
    word = {"open": "Market open", "pre-open": "Pre-open", "closed": "Market closed"}[state]
    assert any(word in c.value for c in app.caption)                                         # the status word under the round clock


def test_the_status_line_shows_the_time_market_state_and_next_holiday(app):
    assert "Market holidays and hours" not in [e.label for e in app.expander]
    line = next(c.value for c in app.caption if " IST** · " in c.value)
    assert "Market" in line or "Pre-open" in line


def test_a_mutual_fund_is_listed_and_picking_it_shows_its_returns(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(products, "search_funds", lambda q: [{"code": 1, "name": "Abc Flexi Cap Fund - Direct Plan - Growth"}])
    raw = {"meta": {"scheme_name": "Abc Flexi Cap Fund - Direct Plan - Growth", "fund_house": "Abc MF", "scheme_category": "Equity Scheme - Flexi Cap Fund"},
           "data": [{"date": "18-12-2026", "nav": "121.0"}, {"date": "18-12-2025", "nav": "110.0"}, {"date": "18-12-2023", "nav": "100.0"}]}
    monkeypatch.setattr(products, "_get", lambda url: raw)
    app.selectbox(key="inv_type").set_value("fund"); app.chat_input(key="chat_input").set_value("abc flexi").run()
    assert "Mutual fund" in app.button(key="choice_0_0").label
    app.button(key="choice_0_0").click().run()
    assert not app.exception and not app.main.expander                                   # one report, no drop-downs
    returns = app.table[0].value
    got = dict(zip(returns["Period"], returns["Yearly return"]))
    assert got == {"1 year": "10.0%", "3 years": "6.6%", "5 years": "too new"} and "→" not in str(returns)
    text = " ".join(m.value for m in app.markdown)
    assert "How it has done" in text and "The rough patches" in text and "Plan type" in text






@pytest.mark.parametrize("text, first", [("SBI FD", "fd"), ("Bajaj Finance fixed deposit", "fd"), ("Navi Finserv NCD", "bond"), ("7.26% G-Sec", "bond"),
                                         ("SGB gold bond", "bond"), ("gold", "other"), ("PPF", "other")])
def test_the_words_typed_put_the_likely_category_first(text, first):
    from stock_research import products
    assert products.hint(text)[0] == first


def test_short_keywords_do_not_match_inside_other_words():
    from stock_research import products
    assert products.hint("FDC Ltd") == [] and products.hint("ITC") == []


def test_post_office_monthly_income_scheme_is_found_and_pays_monthly(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.selectbox(key="inv_type").set_value("scheme"); app.chat_input(key="chat_input").set_value("Post Office Monthly Income Scheme").run()
    assert "Monthly Income Scheme" in app.button(key="choice_0_0").label and not app.warning      # found, so no "nothing matched" warning
    app.button(key="choice_0_0").click().run()
    next(n for n in app.number_input if not (n.key or "").startswith("jn_")).set_value(100000.0)
    app.get("form_submit_button")[[b.label for b in app.get("form_submit_button")].index("Work it out")].click().run()
    paid = dict(zip(app.main.table[-1].value["What"], app.main.table[-1].value["Amount"]))      # the result table
    assert not app.exception and list(paid) == ["You put in", "Paid to you every month", "Tax on the interest", "Back to you at the end"]
    assert paid["Paid to you every month"] == "₹617" and paid["Back to you at the end"] == "₹1,00,000"   # 7.4% of ₹1 lakh / 12; the deposit comes back


def test_scheme_limits_are_enforced(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.selectbox(key="inv_type").set_value("scheme"); app.chat_input(key="chat_input").set_value("PPF").run()
    app.button(key="choice_0_0").click().run()
    next(n for n in app.number_input if not (n.key or "").startswith("jn_")).set_value(200000.0)
    app.get("form_submit_button")[[b.label for b in app.get("form_submit_button")].index("Work it out")].click().run()
    assert "at most ₹150,000 a year" in " ".join(e.value for e in app.error)






def test_good_to_know_shows_the_one_concern_that_needs_care(app, monkeypatch):
    strong = card() | {"buy": [{"q": "Is it a good business?", "light": "pro", "answer": "Health score 85. It grew fast.", "help": "", "strength": 2},
                                {"q": "Is the price fair?", "light": "con", "answer": "Near its high.", "help": "", "strength": 1}]}
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: strong | {"symbol": sym, "name": name})
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("abc").run(); full(app)
    text = md(app)
    assert not app.exception and "**Good to know**" in text
    good = next(m.value for m in app.markdown if m.value.startswith("**Good to know**"))
    assert "Near its high." in good and "It grew fast." not in good       # only what needs care


def test_messy_headlines_become_short_clean_links():
    raw = "[Zee Business. . 3 Picks\n\nShort Term - Shilpa Medicare #SPLMidcapStocks #stocktobuy] (https://news.google.com/x?oc=5)"
    clean = home.clean_headline(raw)
    assert clean == "Zee Business. . 3 Picks Short Term - Shilpa Medicare SPLMidcapStocks stocktobuy"
    assert home.clean_headline("word " * 60).endswith("…") and len(home.clean_headline("word " * 60)) <= 141


def test_fact_ids_become_small_footnote_numbers():
    assert home._cite("₹3,083 a month [F3].") == "₹3,083 a month :gray[³]."
    assert home._cite("slab rate [F16, F17]") == "slab rate :gray[¹⁶˒¹⁷]"


def test_official_documents_are_grouped_with_their_age(app, monkeypatch):
    from streamlit.testing.v1 import AppTest
    script = ("import streamlit as st\nfrom stock_research import app\n"
              "app._official_block({'symbol': 'ABC', 'name': 'Abc Ltd', 'official': ["
              "{'title': 'Financial Results for Q2', 'date': None, 'url': 'https://nse/x.pdf', 'kind': 'results', 'source': 'NSE'},"
              "{'title': 'Annual Report 2026', 'date': None, 'url': 'data/filings/ar.pdf', 'kind': 'annual_report', 'source': 'file'}]}, 7)")
    at = AppTest.from_string(script).run()
    assert not at.exception and home._official_summary([{"kind": "results"}, {"kind": "annual_report"}]) == "1 quarterly results · 1 annual report"
    text = " ".join(m.value for m in at.markdown)
    assert "[open ↗](<https://nse/x.pdf>)" in text and "saved file" in text and "undated" in text
    assert not at.button                                                                  # no "ask about them": questions were removed


def test_step_times_show_milliseconds_instead_of_zero_seconds():
    assert home.dur(0.0004) == "1 ms" and home.dur(0.35) == "350 ms" and home.dur(1.26) == "1.3s"


def test_a_plain_answer_ending_with_who_it_suits_keeps_that_line_as_its_own_section():
    parts = home.split_sections("PPF is a 15-year government savings scheme [F2].\n**Who it suits:** long-term savers · **Not for:** money needed soon")
    assert [t for t, _ in parts] == ["", "Who it suits"] and "**Not for:**" in parts[1][1]




def test_business_health_is_one_plain_row_per_question():
    g = {"metric": "debt_equity", "label": "Borrowed money for every ₹1 the owners put in", "value_text": "0.14", "word": "Strong"}
    assert home._plain(g) == "It borrows **0.14** for every ₹1 of its own money (under 0.5 is safe)"
    assert home._plain({"metric": "unknown", "label": "Odd measure", "value_text": "3"}) == "Odd measure: **3**"
    assert all(text[0].isupper() for text in home.PLAIN_METRIC.values())                  # full sentences, no stray "It"



@pytest.mark.parametrize("value", [
    {"ok": True, "cases": {"bear": 80.0, "base": 100.0, "bull": 130.0}, "price": 102.5, "margin": -0.02, "verdict": "around its fair value",
     "implied_growth": 0.09, "inputs": {"basis": "free cash flow", "start": 1e9, "growth": 0.08, "growth_seen": 0.08, "cash": 1e8, "debt": 2e8, "shares": 1e8, "years_of_data": 4}},
    {"ok": True, "method": "pb", "cases": {"bear": 70.0, "base": 90.0, "bull": 120.0}, "price": 102.5, "margin": -0.12, "verdict": "around its fair value",
     "implied_growth": None, "implied_roe": 0.16, "inputs": {"roe": 0.15, "growth": 0.09, "growth_seen": 0.12, "pb": 2.0, "book": 51.0, "years_of_data": 4}},
    {"ok": False, "why": "Insurers are valued on embedded value."}])
def test_the_fair_value_and_checklist_sections_draw_for_every_kind_of_value(monkeypatch, value):
    """A real card carries a fair value and checklists; the made-up card above does not, so this draws them explicitly."""
    rule = lambda ok: {"rule": "A rule", "value": 1.0, "pass": ok, "shown": "1.0"}
    checks = {"buffett": {"rules": [rule(True) | {"points": 25}, rule(False) | {"points": 15}, rule(None) | {"points": 20}], "passed": 1,
                          "out_of": 2, "score": 63, "pass": False, "breaker": None},
              "coffee_can": {"pass": True, "years": 10, "label": "10 of 10 years",
                             "rows": [{"year": 2016 + i, "sales_growth": 0.12, "roe": 0.2, "negative_equity": False, "ok": True,
                                       "sales_growth_skipped": 2016 + i in (2017, 2018)} for i in range(10)]}}
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None:
                        card(kind) | {"symbol": sym, "name": name, "value": value, "checklists": checks})
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("share"); at.chat_input(key="chat_input").set_value("abc").run(); full(at)
    assert not at.exception
    bars = [e.label for e in at.expander]
    assert any(b.startswith(("④ What would famous investors say?", "③ What would famous investors say?")) for b in bars)
    assert not any("Is the price fair?" in b for b in bars)          # the verdict already shows price against worth
    text = md(at)
    assert "Warren Buffett" in text and "63/100" in text and "Coffee Can" in text and "10 of 10 years" in text
    assert "; 25 points)" in text and "return on equity in place of" in text.lower()


def test_a_bond_is_researched_online_and_the_call_is_shown_before_the_write_up(app, monkeypatch):
    from stock_research import bond_research
    result = {"issuer": "Navi Finserv", "key": "BOND:NAVI_FINSERV", "docs": [{"url": "https://www.careratings.com/x.pdf", "title": "Navi Finserv - CARE",
              "source": "CARE (rating agency)", "official": True, "pdf": True}], "failed": [], "passages": [], "terms": [], "picked": None, "gsec": 0.0725,
              "facts": {"ratings": {"CARE": {"rating": "A+", "outlook": "Stable", "source": "CARE (rating agency)", "url": "x", "date": "2026-10-09"}},
                        "worst": {"rating": "A+", "outlook": "Stable", "source": "CARE (rating agency)", "date": "2026-10-09"}, "warnings": [], "secured": ["secured"]},
              "verdict": {"call": "Buy a small part", "colour": "orange", "reasons": ["Rating: A+ (Stable) from CARE (rating agency)."]}}
    monkeypatch.setattr(bond_research, "research", lambda name, progress=None: progress("search", "“x”: 3 results") or result)
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: iter(["**Bottom line:** Buy a small part.\n\n**Key numbers:**\n\n**Watch out:**"]))
    app.selectbox(key="inv_type").set_value("bond"); app.chat_input(key="chat_input").set_value("Navi Finserv NCD").run()
    facts = {x["Fact"]: x["Value"] for x in app.main.table[0].value.to_dict("records")}
    assert not app.exception and "Buy a small part" in md(app) and facts["Rating"] == "A+ stable · CARE" and facts["Security"] == "secured"
    assert "1 document (1 official)" in md(app) and not app.main.expander and "A written explanation" in md(app)   # one report, no drop-downs


VERDICT_CARD = {"verdict": {"call": "Invest", "colour": "green", "hold": "5+ years", "timing": "Buy now", "business": "strong", "price": "cheap",
                            "reasons": ["Business health 80/100 (strong).", "Worth about ₹130 against a price of ₹100: 30% above it."]},
                "metrics": {"profit_cagr_all": 0.18, "roe": 0.20, "promoter_holding": 0.52, "institutional_holding": 0.31},
                "short": {"call": "Don't invest", "colour": "red", "hold": "", "exit": "", "rank": 0.4,
                          "reasons": ["Up -5% in the last 6 months: better than 40% of 200 large Indian shares."]}}


def test_a_share_opens_with_one_verdict_and_no_time_frames(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: card(kind) | VERDICT_CARD | {"symbol": sym, "name": name})
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("share"); at.chat_input(key="chat_input").set_value("abc").run(); full(at)
    text = md(at)
    assert not at.exception and "#### :green[Buy in parts over 3 months" in text and "Hold 5+ years" in text and "30% above it" in text
    assert "52%" in text and "no dividend in the last year" in text and "Business health 80/100" in text
    assert not any((s.key or "").startswith("hz_") for s in at.get("segmented_control"))
    assert not at.main.expander and "The business" in text and "Should you buy" not in text   # one report, no drop-downs


def test_an_etf_has_no_verdict_box(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "NIFTYBEES", "name": "Nifty BeES", "kind": "etf", "exchange": "NSE", "quote_type": "ETF"}])
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("niftybees").run()
    assert not app.exception and "### :green[Invest]" not in md(app)


def test_a_verdict_card_has_no_old_checklist_bar(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    wait = {"verdict": {**VERDICT_CARD["verdict"], "call": "Wait", "colour": "gray", "hold": "", "timing": None}, "metrics": VERDICT_CARD["metrics"]}
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: card(kind) | wait | {"symbol": sym, "name": name})
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("share"); at.chat_input(key="chat_input").set_value("abc").run(); full(at)
    assert not at.exception and "#### :gray[Wait" in md(at) and not at.main.expander and "Before you decide" not in md(at)
    assert "" not in [m.value for m in at.markdown]                                       # no empty line when there is no hold or timing


def test_the_6_month_verdict_comes_before_the_long_run_one(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: card(kind) | VERDICT_CARD | {"symbol": sym, "name": name})
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("share"); at.chat_input(key="chat_input").set_value("abc").run(); full(at)
    text = " ".join(m.value for m in at.markdown)
    assert not at.exception and text.index("Up to 6 months") < text.index("Long run")
    assert ":red[Don't invest]" in text and ":green[Invest]" in text and "better than 40%" in text


def test_a_bond_shows_a_fact_table_with_after_tax_pay_and_maturity(app, monkeypatch):
    from stock_research import allocation, bond_research
    monkeypatch.setattr(allocation, "profile", lambda: {"investable": 800_000.0, "slab": 30.0})
    w = {"rating": "A+", "outlook": "Stable", "source": "CARE (rating agency)", "url": "x", "date": "2026-10-09"}
    result = {"issuer": "Navi Finserv", "key": "K", "docs": [], "failed": [], "passages": [], "terms": [], "gsec": 0.0725,
              "picked": {"name": "Navi Finserv", "coupon": 10.3, "ytm": 10.5, "maturity": "May 2028", "years": 1.4, "price": 10035.1,
                         "face": 10000.0, "freq_text": "Monthly"},
              "facts": {"ratings": {"CARE": w, "India Ratings": w | {"source": "India Ratings (rating agency)"}}, "worst": w, "warnings": [],
                        "secured": ["secured"]},
              "verdict": {"call": "Buy a small part", "colour": "orange", "reasons": ["Rating A+."]},
              "size": {"pct": 0.025, "amount": 20000, "reasons": [], "line": "Put in up to ₹20,000 (2.5% of your ₹8,00,000)"}}
    monkeypatch.setattr(bond_research, "research", lambda name, progress=None: result)
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: iter(["**Bottom line:** ok.\n\n**Key numbers:**\n\n**Watch out:**"]))
    app.selectbox(key="inv_type").set_value("bond"); app.chat_input(key="chat_input").set_value("Navi Finserv NCD").run()
    facts = {r["Fact"]: r["Value"] for r in app.main.table[0].value.to_dict("records")}
    assert facts["Rating"] == "A+ stable · CARE, India Ratings agree" and facts["Pays"] == "10.5% a year · 7.2% after your 30% tax · Monthly"
    assert facts["Until"] == "May 2028 (about 1.4 years)" and facts["vs govt bond"].startswith("+3.3 points before tax · +2.2 after")
    assert "hard to sell" in facts["Selling early"] and "Put in up to ₹20,000" in md(app)


# ---- Door 1: the three doors and page navigation (Plan 20)

def test_home_shows_three_door_cards_until_something_is_looked_up(app, monkeypatch):
    text = md(app)
    for title in ("Look up a share", "Find a trade", "Grow long-term"):
        assert title in text, title
    assert not {"door_trade", "door_grow"} & {b.key for b in app.button}        # no pages registered: cards only, no fallback
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    app.selectbox(key="inv_type").set_value("share"); app.chat_input(key="chat_input").set_value("abc").run()
    assert "Grow long-term" not in md(app)                                  # the doors step aside once there is an answer


def test_door_cards_link_to_their_pages(monkeypatch):
    import streamlit as st
    linked = []
    monkeypatch.setattr(st, "page_link", lambda page, **k: linked.append(page))
    monkeypatch.setattr(st, "session_state", {"_pages": {"trade": "TRADE-PAGE", "grow": "GROW-PAGE"}})
    home.door_cards()
    assert linked == ["TRADE-PAGE", "GROW-PAGE"]


def test_main_uses_navigation_with_the_look_up_page(monkeypatch):
    import streamlit as st
    got = {}

    class Nav:
        def run(self):
            got["ran"] = True
    monkeypatch.setattr(st, "set_page_config", lambda **k: None)
    monkeypatch.setattr(st, "Page", lambda fn, **k: {"fn": fn} | k)
    monkeypatch.setattr(st, "navigation", lambda pages, **k: got.update(pages=pages, kw=k) or Nav())
    home.main()
    assert got["ran"] and got["pages"][0]["title"] == "Look up a share" and got["pages"][0]["fn"] is home.page_home


def test_main_has_look_up_and_find_a_trade_pages(monkeypatch):
    import streamlit as st
    got = {}

    class Nav:
        def run(self):
            pass
    monkeypatch.setattr(st, "set_page_config", lambda **k: None)
    monkeypatch.setattr(st, "Page", lambda fn, **k: {"fn": fn} | k)
    monkeypatch.setattr(st, "navigation", lambda pages, **k: got.update(pages=pages) or Nav())
    home.main()
    assert [p["title"] for p in got["pages"]][:3] == ["Look up a share", "Find a trade", "Grow long-term"]


def test_main_has_four_pages_and_starts_the_background_loops(monkeypatch):
    import streamlit as st
    from stock_research import practice, reading, storage
    got, started = {}, []

    class Nav:
        def run(self):
            got["ran_after"] = list(started)
    monkeypatch.setattr(st, "set_page_config", lambda **k: None)
    monkeypatch.setattr(st, "Page", lambda fn, **k: {"fn": fn} | k)
    monkeypatch.setattr(st, "navigation", lambda pages, **k: got.update(pages=pages) or Nav())
    monkeypatch.setattr(storage, "enable_wal", lambda: started.append("wal"))
    monkeypatch.setattr(reading, "ensure_auto", lambda: started.append("reading"))
    monkeypatch.setattr(practice, "ensure_checker", lambda: started.append("checker"))
    home.main()
    assert [p["title"] for p in got["pages"]] == ["Look up a share", "Find a trade", "Grow long-term", "More"]
    assert set(got["ran_after"]) == {"wal", "reading", "checker"}          # started before any page runs


def test_look_up_sidebar_keeps_only_history_settings_and_holdings(app):
    keys = {b.key for b in app.sidebar.button}
    assert "open_holdings" in keys and not keys & {"open_discover", "open_ipos", "open_swing", "open_practice"}
