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


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["qwen2.5:7b-instruct", "gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(assistant, "_classify_with_model", lambda text, model=None: {"intent": "question", "name": ""})    # no model calls in tests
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
    assert app.chat_input(key="chat_input") and "What can this app do?" in [e.label for e in app.expander]
    assert not any(jargon in md(app) for jargon in ("REIT", "ETF", "RSI", "ROE"))                  # the first screen uses everyday words


def test_a_typed_name_gives_the_full_card_with_two_paths_and_hover_text(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    app.chat_input(key="chat_input").set_value("abc").run()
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
    app.chat_input(key="chat_input").set_value("itc ltd").run()
    assert "Pick the one you mean" in md(app) and not app.metric
    app.button(key="choice_0_1").click().run()
    assert not app.exception and "## ₹" in md(app) and "ITC Hotels Limited" in " ".join(s.value for s in app.subheader)


def test_an_exact_ticker_skips_the_question(app, monkeypatch):
    found = [{"symbol": "ITC", "name": "ITC Limited", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"},
             {"symbol": "ITCHOTELS", "name": "ITC Hotels", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}]
    monkeypatch.setattr(market_data, "search_listed", lambda q: found)
    app.chat_input(key="chat_input").set_value("itc").run()
    assert "## ₹" in md(app) and "Pick the one" not in md(app)


def test_nothing_found_says_so_and_explains_bse_codes(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.chat_input(key="chat_input").set_value("532540").run()
    msg = " ".join(w.value for w in app.warning)
    assert "Nothing listed" in msg and "BSE scrip codes" in msg and "pick that below" in msg
    assert [b.label.split(" · ")[0] for b in app.button if b.key and b.key.startswith("choice_")] == ["**Bond, NCD, G-Sec or gold bond**", "**Fixed deposit**", "**Something else**"]


def test_a_failed_search_or_analysis_is_explained_not_a_crash(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: 1 / 0)
    app.chat_input(key="chat_input").set_value("abc").run()
    assert not app.exception and "Could not search listed shares" in md(app)
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(research, "analyse_listed", lambda *a, **k: (_ for _ in ()).throw(ValueError("No price history could be loaded for ABC.")))
    app.chat_input(key="chat_input").set_value("abc").run()
    assert not app.exception and "No price history" in " ".join(e.value for e in app.error)


def test_every_query_and_its_answer_stay_on_the_page_like_a_chat(app, monkeypatch):
    for sym in ("AAA", "BBB"):
        monkeypatch.setattr(market_data, "search_listed", lambda q, s=sym: [{"symbol": s, "name": s + " Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
        app.chat_input(key="chat_input").set_value(sym).run()
    assert not app.exception
    assert [m.name for m in app.chat_message] == ["user", "assistant", "user", "assistant"]
    heads = " ".join(s.value for s in app.subheader)
    assert "AAA Ltd" in heads and "BBB Ltd" in heads and heads.index("BBB Ltd") < heads.index("AAA Ltd")     # newest first, right under the chat box
    app.button(key="clear_turns").click().run()
    assert not app.chat_message and "What can this app do?" in [e.label for e in app.expander]


def test_an_earlier_answer_still_works_after_a_new_query(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.chat_input(key="chat_input").set_value("SBI FD").run()
    app.button(key="choice_0_0").click().run()
    app.chat_input(key="chat_input").set_value("PPF").run()
    app.button(key="choice_1_0").click().run()
    app.get("form_submit_button")[-1].click().run()                        # the FD form from the first query (newest is on top)
    assert not app.exception and "You get at maturity" in [m.label for m in app.metric] and "PPF" in md(app)


FOUND = {"issuer": "Jio Credit", "kind_guess": "corporate", "benchmark": (0.0722, "2026-12-11"),
         "candidates": [{"symbol": "JIOFIN", "name": "Jio Financial Services", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"},
                        {"symbol": "JPL", "name": "Jio Platforms", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}],
         "news": [{"title": "Jio Credit raises ₹1,025 crore in bond sale", "source": "ET", "published": "2026-12-09", "url": "https://x.test/1", "tone": "neutral", "rating": False}],
         "steps": [{"step": "government bond yield", "ok": True, "seconds": 0.5}, {"step": "bond and rating news", "ok": False, "detail": "TimeoutError", "seconds": 8.0}]}


@pytest.fixture
def bond_app(app, monkeypatch):
    monkeypatch.setattr(fixed_income, "lookup", lambda text, progress=None, **k: [progress(s) for s in FOUND["steps"]] and FOUND)
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.chat_input(key="chat_input").set_value("Jio Credit bonds").run()
    app.button(key="choice_0_0").click().run()                                    # "Bond, NCD, G-Sec or gold bond"
    return app


def test_a_bond_name_fetches_online_context_and_shows_it_before_the_form_is_used(bond_app):
    assert not bond_app.exception
    text = md(bond_app)
    assert "What was found online for “Jio Credit”" in text and "Jio Credit raises ₹1,025 crore in bond sale" in text
    assert [m.value for m in bond_app.metric] == ["7.22%"] and bond_app.selectbox(key="bond_issuer_0").options == ["Jio Financial Services · JIOFIN", "Jio Platforms · JPL", "None of these"]
    assert bond_app.get("form") is not None


def test_the_bond_analysis_uses_what_was_fetched_and_says_so(bond_app, monkeypatch):
    checked = []
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: checked.append(sym) or card(kind) | {"symbol": sym, "name": name})
    bond_app.selectbox(key="bond_issuer_0").set_value("Jio Platforms · JPL").run()
    bond_app.get("form_submit_button")[0].click().run()
    assert not bond_app.exception and checked == ["JPL"]                                  # the company the person picked was analysed
    assert [m.label for m in bond_app.metric][-4:] == ["Yearly return if held to the end", "Interest as % of the price", "Yearly return after tax", "How much the price reacts to interest rates"]
    text = md(bond_app)
    assert "How strong is the company behind it?" in text and "Does it pay more than the government?" in text and "What would you give up by selling?" in text
    assert "Fetched online and used here: the government bond yield, the issuer's company health check, recent news" in text and "how long to hold" in text


def test_choosing_none_of_these_skips_the_company_check(bond_app, monkeypatch):
    monkeypatch.setattr(research, "analyse_listed", lambda *a, **k: 1 / 0)                      # must not be called
    bond_app.selectbox(key="bond_issuer_0").set_value("None of these").run()
    bond_app.get("form_submit_button")[0].click().run()
    assert not bond_app.exception and "How strong is the company behind it?" not in md(bond_app) and "Does it pay more than the government?" in md(bond_app)


def test_the_form_still_works_when_nothing_could_be_looked_up_online(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(fixed_income, "lookup", lambda *a, **k: (_ for _ in ()).throw(ValueError("Type the borrower's name, for example 'Jio Credit'.")))
    app.chat_input(key="chat_input").set_value("bonds").run()
    app.button(key="choice_0_0").click().run()
    assert not app.exception and "Type the borrower's name" in md(app)
    app.get("form_submit_button")[0].click().run()
    assert not app.exception and "nothing (every online lookup failed or found no match)" in md(app) and "How safe is the borrower?" in md(app)


def test_bad_bond_terms_show_an_error(bond_app, monkeypatch):
    from stock_research import fixed_income
    monkeypatch.setattr(fixed_income, "analyse_bond", lambda b, ctx=None: (_ for _ in ()).throw(ValueError("Years to maturity must be above zero.")))
    bond_app.get("form_submit_button")[0].click().run()
    assert "Years to maturity" in " ".join(e.value for e in bond_app.error)


def test_a_follow_up_question_is_routed_to_the_question_agent_with_the_analysed_names_facts(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    app.chat_input(key="chat_input").set_value("abc").run()
    seen = {}
    def fake_reply(history, question, symbol, model, stream=None, subject=None):
        seen.update(symbol=symbol, model=model, subject=subject, question=question)
        yield from ("It is ", "fine.")
    monkeypatch.setattr(assistant, "reply", fake_reply)
    app.selectbox(key="ask_model").set_value("gemma4:12b").run()
    app.chat_input(key="chat_input").set_value("Is its debt a problem?").run()
    assert not app.exception and seen["symbol"] == "ABC" and seen["model"] == "gemma4:12b" and seen["question"] == "Is its debt a problem?"
    assert any(n.startswith("Buying, question") for n in seen["subject"]["notes"]) and any(n.startswith("Selling, question") for n in seen["subject"]["notes"])
    assert [m.name for m in app.chat_message] == ["user", "assistant"] * 2 and "A follow-up about the investment above" in md(app) and "It is fine." in md(app)


def test_a_general_question_goes_to_the_question_agent_without_a_subject(app, monkeypatch):
    seen = {}
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: seen.update(subject=subject, q=q) or iter(["**In short:** fine."]))
    app.chat_input(key="chat_input").set_value("Is gold a good investment?").run()
    assert not app.exception and seen == {"subject": None, "q": "Is gold a good investment?"} and "A general question" in md(app)
    assert not app.get("button") or not any((b.key or "").startswith("choice_") for b in app.button)         # no investment search ran


def test_a_question_naming_an_investment_looks_it_up_then_answers_from_its_facts(app, monkeypatch):
    monkeypatch.setattr(assistant, "_classify_with_model", lambda text, model=None: {"intent": "investment_question", "name": "abc ltd"})
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"},
                                                                 {"symbol": "ABCX", "name": "Abc X", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    seen = {}
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: seen.update(sym=sym, q=q) or iter(["**In short:** ok."]))
    app.chat_input(key="chat_input").set_value("Is Abc good for 5 years?").run()
    assert not app.exception and "## ₹" in md(app)                                                       # analysed straight away: no "which one?" question
    assert seen == {"sym": "ABC", "q": "Is Abc good for 5 years?"} and "the closest match to what you typed" in md(app) and "Your question" in md(app)


def test_a_stopped_model_does_not_block_looking_things_up(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: 1 / 0)
    monkeypatch.setattr(assistant, "_classify_with_model", lambda text, model=None: 1 / 0)
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    assert not at.exception and "The local model is not running." in [e.value for e in at.error] and at.chat_input(key="chat_input")
    at.chat_input(key="chat_input").set_value("Is Tata good for the long term?").run()
    assert not at.exception and "Start the local model above" in " ".join(i.value for i in at.info)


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
    app.chat_input(key="chat_input").set_value("abc flexi").run()
    assert "Mutual fund" in app.button(key="choice_0_0").label
    app.button(key="choice_0_0").click().run()
    assert not app.exception and app.metric[0].label == "Latest NAV" and app.metric[1].label == "Yearly return, last 3 years" and app.metric[1].value == "6.6%"
    later = {m.label: m for m in app.metric[4:]}
    assert later["Last 1 year"].value == "10.0% a year" and later["Last 5 years"].value == "too new" and "→" in later["Last 1 year"].delta
    bars = [e.label for e in app.expander if e.label[0] in "①②③"]
    assert bars == ["① How it has done · 6.6% a year over 3 years", "② The rough patches · hardly any fall so far", "③ Good to know · all good"]
    seen = {}
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: seen.update(subject=subject) or iter(["ok"]))
    app.chat_input(key="chat_input").set_value("How risky is this fund?").run()
    assert seen["subject"]["name"].startswith("Abc Flexi Cap Fund") and seen["subject"]["kind"] == "fund_equity"


def test_a_fixed_deposit_is_worked_out_after_tax_and_inflation(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.chat_input(key="chat_input").set_value("SBI FD").run()
    app.button(key="choice_0_0").click().run()                                            # "Fixed deposit" comes first for "SBI FD"
    slab = next(sb for sb in app.selectbox if sb.label == "Your income-tax slab")
    assert slab.options[0].startswith("0%") and slab.value == 30                            # a fixed list, not a typed number
    slab.set_value(10)
    app.get("form_submit_button")[0].click().run()
    assert not app.exception and [m.label for m in app.metric][-4:] == ["You get at maturity", "After tax", "Yearly growth after tax", "After inflation"]
    assert app.metric[-4].value == "₹1,07,186"                                       # ₹1 lakh at 7% added quarterly for a year
    assert app.metric[-3].value == "₹1,06,467"                                       # 10% slab: tax ₹718.59 on ₹7,185.90 interest


def test_something_else_is_handed_to_the_question_section(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    asked = []
    def fake_reply(history, question, symbol, model, stream=None, subject=None):
        asked.append(question)
        yield "PPF is a government savings scheme."
    monkeypatch.setattr(assistant, "reply", fake_reply)
    app.chat_input(key="chat_input").set_value("bitcoin").run()
    app.button(key="choice_0_0").click().run()
    next(b for b in app.button if b.label == "Ask the model about it").click().run()
    assert not app.exception and asked and "bitcoin" in asked[0] and "A general question" in md(app)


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
    app.chat_input(key="chat_input").set_value("Post Office Monthly Income Scheme").run()
    assert "Monthly Income Scheme" in app.button(key="choice_0_0").label and not app.warning      # found, so no "nothing matched" warning
    app.button(key="choice_0_0").click().run()
    app.number_input[0].set_value(100000.0)
    app.get("form_submit_button")[0].click().run()
    assert not app.exception and [m.label for m in app.metric] == ["You put in", "Paid to you every month", "Tax on the interest", "Back to you at the end"]
    assert app.metric[1].value == "₹617" and app.metric[3].value == "₹1,00,000"           # 7.4% of ₹1 lakh / 12; the deposit comes back
    seen = {}
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: seen.update(subject=subject) or iter(["ok"]))
    app.chat_input(key="chat_input").set_value("Is it good for income?").run()
    assert "Monthly Income Scheme" in seen["subject"]["name"] and seen["subject"]["amount"] == 100000.0          # the amount typed in the form is used


def test_scheme_limits_are_enforced(app, monkeypatch):
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    app.chat_input(key="chat_input").set_value("PPF").run()
    app.button(key="choice_0_0").click().run()
    app.number_input[0].set_value(200000.0)
    app.get("form_submit_button")[0].click().run()
    assert "at most ₹150,000 a year" in " ".join(e.value for e in app.error)


def test_bond_terms_found_online_fill_in_the_form(app, monkeypatch):
    from stock_research import fixed_income
    terms = [{"isin": "INE342T07684", "name": "Navi Finserv", "url": "https://x.test/b", "ytm": 10.5, "coupon": 10.3, "rating": "A+", "agency": "CRISIL",
              "freq": 12, "freq_text": "Monthly", "maturity": "May 2028", "years": 1.44, "face": 10000.0, "price": 10035.1}]
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(fixed_income, "lookup", lambda text, progress=None, **k: dict(FOUND, candidates=[], terms=terms))
    app.chat_input(key="chat_input").set_value("Navi Finserv Ltd. May '28").run()
    app.button(key="choice_0_0").click().run()
    assert not app.exception and "Terms filled in from" in md(app)
    vals = {w.label: w.value for w in list(app.number_input) + list(app.selectbox)}
    assert vals["Printed value (₹)"] == 10000.0 and vals["Price you would pay (₹)"] == 10035.1 and vals["Yearly interest (%)"] == 10.3
    assert vals["Years left until repaid"] == 1.44 and vals["Interest payments a year"] == 12 and vals["Credit rating"] == "A+"
    app.get("form_submit_button")[0].click().run()
    assert not app.exception and app.metric[-4].label == "Yearly return if held to the end" and app.metric[-4].value == "10.50%"


@pytest.mark.parametrize("light, strength, level", [("pro", 2, 2), ("pro", 1, 1), ("neutral", 2, 0), ("con", 1, -1), ("con", 2, -2)])
def test_direction_and_strength_map_onto_one_five_step_scale(light, strength, level):
    assert home.signal_level(light, strength) == level


def test_good_to_know_shows_the_one_concern_that_needs_care(app, monkeypatch):
    strong = card() | {"buy": [{"q": "Is it a good business?", "light": "pro", "answer": "Health score 85. It grew fast.", "help": "", "strength": 2},
                                {"q": "Is the price fair?", "light": "con", "answer": "Near its high.", "help": "", "strength": 1}]}
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: strong | {"symbol": sym, "name": name})
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    app.chat_input(key="chat_input").set_value("abc").run()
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


def test_official_documents_are_grouped_with_their_age_and_ready_questions(app, monkeypatch):
    from streamlit.testing.v1 import AppTest
    script = ("import streamlit as st\nfrom stock_research import app\n"
              "app._official_block({'symbol': 'ABC', 'name': 'Abc Ltd', 'official': ["
              "{'title': 'Financial Results for Q2', 'date': None, 'url': 'https://nse/x.pdf', 'kind': 'results', 'source': 'NSE'},"
              "{'title': 'Annual Report 2026', 'date': None, 'url': 'data/filings/ar.pdf', 'kind': 'annual_report', 'source': 'file'}]}, 7)")
    at = AppTest.from_string(script).run()
    assert not at.exception and home._official_summary([{"kind": "results"}, {"kind": "annual_report"}]) == "1 quarterly results · 1 annual report"
    text = " ".join(m.value for m in at.markdown)
    assert "[open ↗](<https://nse/x.pdf>)" in text and "saved file" in text and "undated" in text
    assert [b.label for b in at.button] == ["What did the latest quarterly results say?", "What does the annual report say about risks?"]


def test_step_times_show_milliseconds_instead_of_zero_seconds():
    assert home.dur(0.0004) == "1 ms" and home.dur(0.35) == "350 ms" and home.dur(1.26) == "1.3s"


def test_with_passwords_set_the_app_asks_for_one_and_guests_see_only_their_own_history(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("STOCK_HELPER_PUBLIC", "1")
    script = "import streamlit as st\nfrom stock_research import app\nif app.gate():\n    st.write('role: ' + st.session_state['role'])"
    at = AppTest.from_string(script)
    at.secrets["passwords"] = {"owner": "own-pass", "guest": "guest-pass"}
    at.run()
    assert not at.markdown or "role:" not in " ".join(m.value for m in at.markdown)
    at.text_input(key="pw_typed").set_value("wrong")
    at.get("form_submit_button")[0].click().run()
    assert any("not right" in e.value for e in at.error)
    at.text_input(key="pw_typed").set_value("guest-pass")
    at.get("form_submit_button")[0].click().run()
    assert "role: guest" in " ".join(m.value for m in at.markdown)
    monkeypatch.delenv("STOCK_HELPER_PUBLIC")
    open_ = AppTest.from_string(script)
    open_.secrets["passwords"] = {"owner": "own-pass"}
    open_.run()                                                                       # the copy on your own laptop stays open
    assert "role: owner" in " ".join(m.value for m in open_.markdown)


def test_a_plain_answer_ending_with_who_it_suits_keeps_that_line_as_its_own_section():
    parts = home.split_sections("PPF is a 15-year government savings scheme [F2].\n**Who it suits:** long-term savers · **Not for:** money needed soon")
    assert [t for t, _ in parts] == ["", "Who it suits"] and "**Not for:**" in parts[1][1]


def test_a_term_the_app_explains_is_answered_at_once_without_the_model(app, monkeypatch):
    monkeypatch.setattr(assistant, "reply", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no model for this")))
    app.chat_input(key="chat_input").set_value("What is P/E?").run()
    text = md(app) + " ".join(c.value for c in app.caption)
    assert not app.exception and "Price compared with yearly profit (P/E)" in text and "Instant answer" in text and "ChatGPT" in text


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
    checks = {k: {"rules": [rule(True), rule(False), rule(None)], "passed": 1, "out_of": 2} for k in ("graham", "lynch", "buffett")}
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None:
                        card(kind) | {"symbol": sym, "name": name, "value": value, "checklists": checks})
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.chat_input(key="chat_input").set_value("abc").run()
    assert not at.exception
    bars = [e.label for e in at.expander]
    assert any(b.startswith(("④ What would famous investors say?", "③ What would famous investors say?")) for b in bars)
    assert any("Is the price fair?" in b for b in bars)
    text = md(at)
    assert ("Return on equity the price assumes" in " ".join(m.label for m in at.metric)) == (value.get("method") == "pb")
    assert "Benjamin Graham" in text and ("embedded value" in " ".join(i.value for i in at.info)) == (not value["ok"])
