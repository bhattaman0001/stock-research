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

    def fake_reply(history, question, symbol, model, stream=None, subject=None):
        assistant.last_context = "[F1] Pays ₹3,083 a month."
        yield "**Bottom line:** ₹3,083 a month [F1]."
    monkeypatch.setattr(assistant, "reply", fake_reply)
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("scheme"); at.chat_input(key="chat_input").set_value("Post Office Monthly Income Scheme").run()
    at.button(key="choice_0_0").click().run()
    at.get("form_submit_button")[[b.label for b in at.get("form_submit_button")].index("Work it out")].click().run()
    assert not at.exception and [r["kind"] for r in storage.recent(10)] == ["analysis", "lookup"]
    analysis = storage.recent(1, kind="analysis")[0]
    assert "₹" in analysis["response"] and analysis["meta"]["inputs"]["slab"] == 30.0
    fresh = AppTest.from_string(SCRIPT, default_timeout=30).run()                       # a page refresh is a brand-new session
    assert not fresh.exception and any(b.key and b.key.startswith("hist_") for b in fresh.button)
    assert len(storage.recent(10)) == 2                                                  # the saved entries are still there


def _offline(monkeypatch, context):
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(market_data, "search_listed", lambda q: [])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(assistant, "build_context", lambda *a, **k: context)
    calls = []
    monkeypatch.setattr(assistant, "reply", lambda *a, **k: calls.append(1) or iter(["**Bottom line:** fresh answer.\n**Key numbers:**\n- a\n**Watch out:**\n- b"]))
    return calls






def test_prices_are_downloaded_fresh_on_every_search(monkeypatch):
    import pandas as pd
    import pytest
    from stock_research import research
    monkeypatch.setattr(market_data, "refresh_prices", lambda s: 2470)
    monkeypatch.setattr(market_data, "last_date", lambda s: None)
    assert research._prices_step("X") == "first look: downloaded 2,470 days of prices"
    monkeypatch.setattr(market_data, "last_date", lambda s: pd.Timestamp("2026-12-24"))
    assert research._prices_step("X") == "downloaded fresh: 2,470 days, replacing the saved copy (now to 24 Dec)"
    monkeypatch.setattr(market_data, "refresh_prices", lambda s: 1 / 0)
    with pytest.raises(RuntimeError, match=r"download failed \(ZeroDivisionError.*\); using the copy saved to 24 Dec"):
        research._prices_step("X")


def test_clear_history_empties_the_database_and_the_log_file():
    storage.record("ask", "q", "r")
    assert storage.clear_history() == 1 and storage.recent(10) == [] and storage.LOG_FILE.read_text() == ""


def test_an_emptied_history_tab_offers_a_rerun_not_a_second_welcome_page(monkeypatch):
    _offline(monkeypatch, "[F1] x")
    row = storage.record("lookup", "PPF", "Public Provident Fund (PPF)", type="scheme", matches=1)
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


