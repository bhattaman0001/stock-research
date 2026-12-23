import pytest
from streamlit.testing.v1 import AppTest

from stock_research import advisor, assistant, market_data, products

SCRIPT = "from stock_research import app\napp.page_home()"
GOOD = """**Bottom line:** MIS pays monthly [F2].

**Key numbers:**
- MIS pays 7.4% [F2].

**Watch out:**
- MIS suits regular income [F2]."""


@pytest.mark.parametrize("text, amount, years", [("5 lakh", 500000, None), ("₹10,00,000 for 3 years", 1000000, 3), ("50k for 18 months", 50000, 1.5),
                                                 ("1.5 cr", 15000000, None), ("I am 65 years old, 20 lakh for 5 years", 2000000, 5), ("at 7% for 2 yrs", None, 2)])
def test_amounts_and_years_are_read_from_plain_words(text, amount, years):
    assert advisor.parse_amount(text) == amount and advisor.parse_years(text) == years


def test_option_names_are_split_out_of_a_comparison():
    assert advisor.split_names("Compare MIS vs FD vs Navi Finserv NCD for 5 lakh") == ["MIS", "FD", "Navi Finserv NCD"]
    assert advisor.split_names("Is PPF better or NSC?") == ["PPF", "NSC"]


def fake_find(name):
    if name in ("MIS", "PPF"):
        key = name.lower()
        return {"matches": [{"category": "scheme", "label": name, "detail": "", "payload": {"key": key}}], "errors": []}
    return {"matches": [{"category": "fd", "label": "Fixed deposit", "detail": "", "payload": {"text": name}}], "errors": []}


def test_a_comparison_works_out_every_option_with_the_same_tools():
    out = advisor.compare(["MIS", "FD", "PPF"], 500000, 30, find=fake_find)
    rows = {r["name"]: r for r in out["rows"]}
    assert rows["MIS"]["before_tax"] == pytest.approx(0.074) and rows["MIS"]["after_tax"] == pytest.approx(0.074 * (1 - 0.312))
    assert rows["PPF"]["after_tax"] == pytest.approx(0.071)                                   # tax-free
    assert rows["FD"]["before_tax"] > 0.07 and "assumed rate set in config.py" in " ".join(rows["FD"]["lines"])
    notes = out["subject"]["notes"]
    assert notes[0].startswith("Comparing 3 options for ₹500,000") and any(n.startswith("Option 1, MIS: return 7.40%") for n in notes)
    assert out["subject"]["format"] == advisor.COMPARE_FORMAT


def test_one_option_that_fails_does_not_stop_the_comparison():
    out = advisor.compare(["MIS", "BROKEN"], 100000, 30, find=lambda n: 1 / 0 if n == "BROKEN" else fake_find(n))
    assert [r["category"] for r in out["rows"]] == ["scheme", "error"]


@pytest.mark.parametrize("profile, equity, first", [
    (advisor.Profile(1000000, 2, "growth", "high"), 0.0, "Post Office Time Deposit, 2 years"),            # under 3 years: no equity
    (advisor.Profile(1000000, 4, "growth", "high"), 0.35, "Post Office Time Deposit, 3 years"),           # 3-5 years: half
    (advisor.Profile(2000000, 5, "income", "low", 20, senior=True), 0.10, "Senior Citizens Savings Scheme (SCSS)"),
    (advisor.Profile(1000000, 15, "growth", "medium"), 0.40, "Public Provident Fund (PPF)"),
])
def test_the_plan_follows_its_written_rules(profile, equity, first):
    out = advisor.plan(profile)
    assert out["equity_share"] == pytest.approx(equity) and out["parts"][0]["part"] == first
    assert sum(p["amount"] for p in out["parts"]) == pytest.approx(profile.amount)
    assert "Rules used (Python, fixed)" in out["subject"]["notes"][1]


def test_scheme_limits_spill_into_the_next_option():
    out = advisor.plan(advisor.Profile(2000000, 5, "income", "low", 30))
    mis = next(p for p in out["parts"] if "Monthly Income" in p["part"])
    assert mis["amount"] == 900000 and any("Time Deposit, 5 years" in p["part"] for p in out["parts"])


@pytest.mark.parametrize("text, intent", [("Compare MIS vs FD for 5 lakh", "compare"), ("ITC vs HDFC Bank", "compare"),
                                          ("Where should I put 10 lakh for 5 years?", "plan"), ("Plan 20 lakh for 15 years", "plan")])
def test_the_router_spots_comparisons_and_plans_by_rules(text, intent):
    assert assistant.detect_intent(text, classify=lambda t: 1 / 0)["intent"] == intent


@pytest.fixture
def screen(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(products, "find", fake_find)
    return AppTest.from_string(SCRIPT, default_timeout=30).run()


def test_a_comparison_message_shows_the_table_and_a_written_comparison(screen, monkeypatch):
    seen = {}
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: seen.update(subject=subject) or iter([GOOD]))
    screen.chat_input(key="chat_input").set_value("Compare MIS vs FD for 5 lakh").run()
    assert not screen.exception
    table = screen.dataframe[0].value
    assert list(table["Option"]) == ["MIS", "FD"] and table["Before tax"][0] == "7.40%"
    assert "keeps the most" in " ".join(a.value for a in screen.success) and any(m.value.endswith("a year") for m in screen.metric)
    assert seen["subject"]["kind"] == "compare" and seen["subject"]["amount"] == 500000


def test_a_plan_message_fills_the_form_and_works_out_the_split(screen, monkeypatch):
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: iter(["**Bottom line:** ok.\n\n**Key numbers:**\n\n**Watch out:**"]))
    screen.chat_input(key="chat_input").set_value("Where should I put 10 lakh for 15 years for growth?").run()
    assert not screen.exception and screen.number_input(key="plan_amount_0").value == 1000000 and screen.number_input(key="plan_years_0").value == 15
    assert not screen.dataframe                                                                  # no slab in the message: it waits for the form
    screen.get("form_submit_button")[0].click().run()
    parts = list(screen.dataframe[0].value["Part"])
    assert parts[0] == "Public Provident Fund (PPF)" and parts[-1].startswith("Equity index fund")
    screen.selectbox(key="plan_risk_0").set_value("low")
    screen.get("form_submit_button")[0].click().run()
    assert screen.dataframe[0].value["Amount"].iloc[-1] == "₹1,00,000"                        # low risk: 10% in equity


def test_the_self_check_rewrites_a_bad_draft_once_and_keeps_the_better_one(screen, monkeypatch):
    calls = []
    def bad_draft(h, q, sym, model, stream=None, subject=None):
        assistant.build_messages(h, q, sym, subject)                                           # the real reply builds the fact sheet first
        yield "**Bottom line:** it pays ₹99,999 a month."                                          # a made-up number and missing sections
    def fixed(history, question, answer, problem, *a, **k):
        calls.append(problem)
        yield GOOD
    monkeypatch.setattr(assistant, "reply", bad_draft)
    monkeypatch.setattr(assistant, "revise", fixed)
    screen.chat_input(key="chat_input").set_value("Compare MIS vs FD for 5 lakh").run()
    assert not screen.exception and calls and "₹99,999" in calls[0]
    text = " ".join(m.value for m in screen.markdown) + " ".join(c.value for c in screen.caption)
    assert "MIS suits regular income" in text and "it pays ₹99,999 a month" not in " ".join(m.value for m in screen.markdown)   # the rejected draft is gone
    assert "rewritten once after a self-check" in text


def test_typed_words_beat_a_fund_that_happens_to_share_them():
    found = {"matches": [{"category": "fund", "label": "Sundaram Fixed Term Plan FD", "detail": "", "payload": {"code": 1}},
                         {"category": "fd", "label": "Fixed deposit", "detail": "", "payload": {"text": "FD"}}], "errors": []}
    row = advisor.option_facts("FD", 100000, 30, find=lambda n: found)
    assert row["category"] == "fd" and row["kind"] == "fd"


def test_a_run_on_bottom_line_is_sent_back_for_a_rewrite():
    from stock_research import assistant as a
    tail = "\n**Key numbers:**\n- x\n**Watch out:**\n- y"
    short = "**Bottom line:**\n- **About 3 months: Better not to buy yet.** Buy nothing now; about 37 shares if it turns to buy [F34]." + tail
    long_ = ("**Bottom line:** **About 3 months: Better not to buy yet** (downtrend, at support, under resistance); 0 shares now; if the signal turns to buy "
             "near the price, about 37 shares; stop-loss low; target high; worst case large if the stop is hit, and more words for length [F34]." + tail)
    assert a.check_answer(short, "[F34] 37 shares") == ""
    assert "one sentence per time frame" in a.check_answer(long_, "[F34] 37 shares")


def test_a_general_question_gets_the_plain_format_and_intraday_facts():
    from stock_research import assistant as a
    msgs = a.build_messages([], "explain me about intra day trading")
    assert "a general question" in msgs[0]["content"] and "Exactly these headings" not in msgs[0]["content"]
    assert "0.025% on the sell side" in a.last_context and "does not plan intraday trades" in a.last_context
    assert a.check_answer("Intraday means buying and selling the same day. " * 10, a.last_context, []) == ""   # no headings needed


def test_bold_labels_inside_bullets_are_not_taken_as_section_headings():
    from stock_research import app
    parts = app.split_sections("Plain answer.\n* **Risk:** high [F9].\n* **Tax:** slab [F9].")
    assert parts == [("", "Plain answer.\n* **Risk:** high [F9].\n* **Tax:** slab [F9].")]


def test_a_question_naming_a_measure_by_its_short_form_gets_its_definition():
    from stock_research import assistant as a
    assert a._metric_help("What is a P/E ratio?")[0].startswith("- Price compared with yearly profit (P/E):")
    assert a._metric_help("explain ROE")[0].startswith("- Return on equity:")
    assert a._metric_help("is MIS good for retirees?") == []


def test_an_approved_general_answer_is_kept_for_retrieval(tmp_path, monkeypatch):
    from stock_research import assistant as a, llm
    fake = lambda model, texts: [[1.0, 0.0, 0.5] for _ in texts]
    ctx = "[F1] P/E: price compared with a year's profit."
    assert not a.learn("What is P/E?", "It is 99 times [F1].", ctx, embed=fake)          # a number not in its facts: not kept
    assert a.learn("What is P/E?", "It compares the price with a year's profit [F1].", ctx, embed=fake)
    monkeypatch.setattr(llm, "embed", fake)
    lines = a.learned_passages("What is P/E?", min_score=0.0)
    assert lines and "earlier answer you approved" in lines[0] and "[F1]" not in lines[0]


def test_a_general_question_gets_only_the_map_rows_it_is_about_and_a_word_limit():
    from stock_research import assistant as a, config
    rows = a.map_lines_for("How does PPF work?")
    assert rows and any("scheme rates" in r.lower() for r in rows) and not any(r.startswith("Bank fixed deposit") for r in rows)
    assert a.map_lines_for("What is inflation?") == []
    assert "longer than" in a.check_answer("word " * (config.GENERAL_MAX_WORDS + 5), "", [])
    assert a.check_answer("word " * 100, "", []) == ""


def test_only_questions_asking_for_detail_get_the_short_answers_note():
    from stock_research import assistant as a
    assert a.wants_long_answer("Explain mutual funds in detail")
    assert a.wants_long_answer("Give me a complete guide to investing from scratch")
    assert a.wants_long_answer("What is NAV? What is SIP? What is an exit load?")
    assert not a.wants_long_answer("What is a P/E ratio?")
    assert not a.wants_long_answer("how to invest in Equity index fund (Nifty 50), invested monthly over 6-12 months?")


def test_a_long_question_may_get_a_fuller_answer():
    from stock_research import assistant as a, config
    long_q = "I am 30 and earn well; " + "please explain " * 12 + "how I should split my savings between funds, FDs and PPF?"
    assert len(long_q.split()) > config.LONG_QUESTION_WORDS and a.max_words(long_q) == config.GENERAL_LONG_MAX_WORDS
    assert a.max_words("What is NAV?") == config.GENERAL_MAX_WORDS
    assert "At most 320 words" in a.build_messages([], long_q)[0]["content"]
    assert a.check_answer("word " * 200, "", [], a.max_words(long_q)) == "" and "longer than" in a.check_answer("word " * 200, "", [])


def test_terms_the_app_explains_are_answered_instantly_and_others_go_to_the_model():
    from stock_research import assistant as a
    assert a.instant_answer("What is P/E?").startswith("**Price compared with yearly profit (P/E)**")
    assert "7.1% a year" in a.instant_answer("What is PPF?") or "% a year" in a.instant_answer("What is PPF?")
    assert a.instant_answer("What is a debt fund?").startswith("**Debt mutual fund**") and "**Who it suits:**" in a.instant_answer("What is a debt fund?")
    assert a.instant_answer("Is gold a good investment?") is None and a.instant_answer("What are mutual funds?") is None


def test_questions_naming_no_investment_skip_the_model_router():
    from stock_research import assistant as a
    boom = lambda t: (_ for _ in ()).throw(AssertionError("the model should not be asked"))
    assert a.detect_intent("Is FD better than a savings account?", classify=boom)["how"] == "rules"
    assert a.detect_intent("What is P/E?", classify=boom)["intent"] == "question"
    for q in ("Is ITC a good buy?", "is itc share good?", "What does Infosys do?"):
        assert not a.clearly_general(q)


def test_money_questions_about_bonds_compare_the_bond_options(monkeypatch):
    from stock_research import advisor, assistant, fixed_income, fund_rank
    for q in ("I am planning to invest 20000 in bonds what is the plan?", "Where should I put 5 lakh in government bonds?"):
        assert assistant.detect_intent(q)["intent"] == "plan" and assistant.BOND_WORDS_RE.search(q)     # the plan form asks years and slab first
    assert assistant.detect_intent("Where should I put 10 lakh for 7 years?")["intent"] == "plan"
    monkeypatch.setattr(fixed_income, "gsec_yield", lambda: (0.07, "2026-12-23"))
    monkeypatch.setattr(fund_rank, "top", lambda cat, n=1: [{"name": f"Best {cat} Fund", "score": 90, "cagr3": 0.075, "max_drawdown": -0.01}])
    rows = {r["name"]: r for r in advisor.compare(list(advisor.BOND_CHOICES), 20000, 30)["rows"]}
    assert rows["Government bond (G-Sec)"]["before_tax"] == 0.07
    frsb = rows["RBI Floating Rate Savings Bond"]
    assert frsb["before_tax"] == pytest.approx((fixed_income.SCHEMES["nsc"].rate + 0.35) / 100) and frsb["after_tax"] < frsb["before_tax"]
    assert rows["Best short duration debt fund"]["matched"] == "Best Short Duration Debt Fund (#1 Short Duration Debt)"
    assert rows["Best corporate bond fund"]["past"] == 0.075


def test_a_follow_up_changes_the_plan_only_when_it_changes_an_input(screen, monkeypatch):
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: iter(["**Bottom line:** ok.\n\n**Key numbers:**\n\n**Watch out:**"]))
    screen.chat_input(key="chat_input").set_value("Where should I put 10 lakh for 15 years for growth at 30% slab?").run()
    assert not screen.exception and screen.dataframe                                            # amount, years and slab given: runs at once
    screen.chat_input(key="chat_input").set_value("what if I keep it 4 years?").run()
    assert not screen.exception and any("years 15.0 → 4.0" in c.value for c in screen.caption)
    screen.chat_input(key="chat_input").set_value("why is so much in the post office deposit?").run()
    assert not screen.exception and len([w for w in screen.number_input if w.key.startswith("plan_years_")]) == 2   # answered, no third plan
    from stock_research import advisor
    assert advisor.plan_change({"amount": 1e6, "years": 4.0, "goal": "growth", "risk": "medium", "slab": 30.0, "senior": False},
                               "why is so much in the post office deposit?") == {}


def test_the_box_under_a_plan_asks_about_that_plan(screen, monkeypatch):
    monkeypatch.setattr(assistant, "reply", lambda h, q, sym, model, stream=None, subject=None: iter(["**Bottom line:** ok.\n\n**Key numbers:**\n\n**Watch out:**"]))
    screen.chat_input(key="chat_input").set_value("Where should I put 10 lakh for 15 years for growth at 30% slab?").run()
    screen.text_input(key="plan_ask_text_0").set_value("I am in the 20% slab")
    next(b for b in screen.get("form_submit_button") if b.label == "Ask").click().run()
    assert not screen.exception and any("slab 30.0 → 20.0" in c.value for c in screen.caption)
