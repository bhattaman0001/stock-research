import json

from streamlit.testing.v1 import AppTest

from stock_research import assistant, market_data, products, storage

SCRIPT = "from stock_research import app\napp.page_home()"


def test_an_entry_goes_to_the_database_and_the_json_log():
    row = storage.record("ask", "Is MIS good?", "**Bottom line:** it pays monthly [F3].", session="s1", model="gemma4:12b", seconds=31.2)
    line = json.loads(storage.LOG_FILE.read_text().splitlines()[-1])
    assert line["query"] == "Is MIS good?" and line["meta"]["model"] == "gemma4:12b" and line["id"] == row["id"]
    saved = storage.recent(5)
    assert saved[0]["response"] == "**Bottom line:** it pays monthly [F3]." and saved[0]["meta"]["seconds"] == 31.2 and saved[0]["session"] == "s1"


def test_newest_first_and_filter_by_kind():
    for i in range(3):
        storage.record("lookup" if i % 2 else "ask", f"q{i}", f"r{i}")
    assert [r["query"] for r in storage.recent(10)] == ["q2", "q1", "q0"]
    assert [r["query"] for r in storage.recent(10, kind="lookup")] == ["q1"]


def test_the_screen_logs_lookups_analyses_and_answers_and_a_new_session_still_has_them(monkeypatch):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(assistant, "_classify_with_model", lambda text, model=None: {"intent": "question", "name": ""})

    def fake_reply(history, question, symbol, model, stream=None, subject=None):
        assistant.last_context = "[F1] Pays ₹3,083 a month."
        yield "**Bottom line:** ₹3,083 a month [F1]."
    monkeypatch.setattr(assistant, "reply", fake_reply)
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.chat_input(key="chat_input").set_value("Post Office Monthly Income Scheme").run()
    at.button(key="choice_0_0").click().run()
    at.get("form_submit_button")[0].click().run()
    at.chat_input(key="chat_input").set_value("Is it good for income?").run()
    assert not at.exception and [r["kind"] for r in storage.recent(10)] == ["ask", "analysis", "lookup"]
    ask = storage.recent(1)[0]
    assert ask["response"] == "**Bottom line:** ₹3,083 a month [F1]." and ask["meta"]["model"] == "gemma4:12b" and ask["meta"]["unsupported_numbers"] == []
    assert "Monthly Income Scheme" in ask["meta"]["about"] and ask["meta"]["fact_sheet"] == "[F1] Pays ₹3,083 a month."
    analysis = storage.recent(1, kind="analysis")[0]
    assert "₹" in analysis["response"] and analysis["meta"]["inputs"]["slab"] == 30.0
    fresh = AppTest.from_string(SCRIPT, default_timeout=30).run()                       # a page refresh is a brand-new session
    assert not fresh.exception and any(b.key and b.key.startswith("hist_") for b in fresh.button)
    assert len(storage.recent(10)) == 3                                                  # the saved entries are still there


def _offline(monkeypatch, context):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(assistant, "_classify_with_model", lambda text, model=None: {"intent": "question", "name": ""})
    monkeypatch.setattr(assistant, "build_context", lambda *a, **k: context)
    calls = []
    monkeypatch.setattr(assistant, "reply", lambda *a, **k: calls.append(1) or iter(["**Bottom line:** fresh answer.\n**Key numbers:**\n- a\n**Watch out:**\n- b"]))
    return calls


def test_history_is_a_short_list_and_opens_in_its_own_closable_tab(monkeypatch):
    calls = _offline(monkeypatch, "[F1] Pays ₹3,083 a month.")
    old = "**Bottom line:** It pays ₹3,083 a month [F1] and suits someone who needs a monthly income. " * 3
    row = storage.record("ask", "Is MIS good for retirees?", old, model="gemma4:12b", seconds=12.0, fact_sheet="[F1] Pays ₹3,083 a month.",
                         prompt_version=assistant.PROMPT_VERSION)
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    caps = " ".join(c.value for c in at.sidebar.caption)
    assert "Question" in caps and caps.count("It pays ₹3,083 a month and suits someone who needs a monthly income.") == 1 and "[F1]" not in caps
    # the first sentence of the answer only, not the whole answer
    at.button(key=f"hist_{row['id']}").click().run()
    assert not at.exception and [t.label for t in at.tabs][0].endswith("Current chat") and "Is MIS good for retirees? · " in at.tabs[1].label and len(at.tabs) == 2
    assert calls == [] and "nothing new since" in " ".join(m.value for m in at.markdown)        # same facts: the saved answer, no model call
    at.button(key=f"close_{row['id']}").click().run()
    assert not at.exception and len(at.tabs) == 0


def test_a_reopened_question_is_written_again_when_new_data_came_in(monkeypatch):
    calls = _offline(monkeypatch, "[F1] Pays ₹3,100 a month.")
    row = storage.record("ask", "Is MIS good for retirees?", "**Bottom line:** old.", model="gemma4:12b", seconds=12.0, fact_sheet="[F1] Pays ₹3,083 a month.")
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.button(key=f"hist_{row['id']}").click().run()
    assert not at.exception and calls == [1] and "new data since" in " ".join(m.value for m in at.markdown)


def test_a_share_seen_before_is_worded_differently_from_a_new_one(monkeypatch):
    import pandas as pd
    from stock_research import research
    monkeypatch.setattr(market_data, "update_prices", lambda s: 0)
    monkeypatch.setattr(market_data, "last_date", lambda s: None)
    assert research._prices_step("X").startswith("first look")
    monkeypatch.setattr(market_data, "last_date", lambda s: pd.Timestamp("2026-12-21"))
    assert research._prices_step("X") == "saved before and already up to date (to 21 Dec)"
    monkeypatch.setattr(market_data, "update_prices", lambda s: 1)
    assert research._prices_step("X") == "saved before (to 21 Dec); added 1 newer day"


def test_clear_history_empties_the_database_and_the_log_file():
    storage.record("ask", "q", "r")
    assert storage.clear_history() == 1 and storage.recent(10) == [] and storage.LOG_FILE.read_text() == ""


def test_the_clock_is_a_round_svg_dial():
    import datetime as dt
    from stock_research import app
    svg = app._dial(dt.datetime(2026, 12, 22, 10, 30, 0), "open")
    assert svg.startswith("<svg") and "<circle" in svg and svg.count("<line") == 63 and "10:30 IST" in svg     # 60 ticks + 3 hands


def test_an_emptied_history_tab_offers_a_rerun_not_a_second_welcome_page(monkeypatch):
    _offline(monkeypatch, "[F1] x")
    row = storage.record("ask", "Is MIS good?", "**Bottom line:** old.", model="gemma4:12b", seconds=1.0, fact_sheet="[F1] x")
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.button(key=f"hist_{row['id']}").click().run()
    at.session_state[f"hist_turns_{row['id']}"] = []
    at.run()
    assert not at.exception and at.button(key=f"rerun_{row['id']}")


def test_a_looked_up_share_is_summarised_by_its_decisions():
    from stock_research import app
    look = storage.record("lookup", "ITC", "ITC Limited · Company share · ITC · NSE", session="s1", matches=3)
    storage.record("analysis", "ITC", "Decision rules (Python, fixed) ...\nIntraday (last session 2026-12-22): Good day to trade (above VWAP); 0 shares now.\n"
                   "Intraday note: The market is closed.\nA few days to 1 month: Wait (no strong signal); 0 shares now.\n"
                   "About 3 months: Okay to buy (uptrend); buy about 7 shares.\n1 year or more: Don't buy now (downtrend); 0 shares now.",
                   session="s1", picked="ITC Limited")
    rows = storage.recent(10)
    what, result = app.history_summary(next(r for r in rows if r["id"] == look["id"]), rows)
    assert "ITC Limited" in what
    assert result == ("Intraday: :green[Good day to trade] · 1 month: :gray[Wait] · 3 months: :green[Okay to buy] · "
                      "1 year+: :red[Don't buy now]")


def test_an_answer_saved_under_older_instructions_is_written_again_even_with_the_same_facts(monkeypatch):
    calls = _offline(monkeypatch, "[F1] x")
    row = storage.record("ask", "Is gold a good investment?", "**Bottom line:** not worked out here.", model="gemma4:12b", seconds=0.0, fact_sheet="[F1] x")
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.button(key=f"hist_{row['id']}").click().run()
    assert not at.exception and calls == [1]
