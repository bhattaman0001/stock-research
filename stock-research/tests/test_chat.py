import pytest

from stock_research import assistant, llm

chat = assistant


def test_the_prompt_carries_the_rules_the_project_terms_and_the_stock_facts(monkeypatch):
    monkeypatch.setattr(assistant.research, "price_row", lambda s: {"open": 100.0, "close": 102.5, "change_pct": 1.5, "as_of": "2026-12-11"})
    monkeypatch.setattr(assistant.research, "technical_snapshot", lambda s: {})
    monkeypatch.setattr(assistant.research, "fundamentals_view", lambda s, sec: {"rows": [], "kind": "operating", "quality": {}, "red_flags": []})
    monkeypatch.setattr(assistant.llm, "search", lambda *a, **k: [{"published": "2026-12-10", "title": "Abc wins a deal", "source": "ET"}])
    msgs = assistant.build_messages([], "What is RSI?", "ABC", subject={"name": "Abc Ltd", "sector": "IT"})
    system = msgs[0]["content"]
    assert msgs[0]["role"] == "system" and msgs[-1] == {"role": "user", "content": "What is RSI?"}
    assert "Use ONLY facts from the FACT SHEET" in system and "never as \"buy\", \"sell\" or \"hold\"" in system
    assert "Momentum (RSI)" in system and "[F1] ABC (Abc Ltd, sector IT): open ₹100.00, close ₹102.50 on 2026-12-11" in system and "Abc wins a deal" in system
    assert "FORMULAS (how Python made the numbers below)" in system and "**Bottom line:**" in system


def test_without_a_stock_the_model_is_told_there_are_no_stock_numbers():
    ctx = assistant.build_context("What is a stop-loss?")
    assert "FACT SHEET: general" in ctx and "Comparison map" not in ctx and "PROJECT TERMS" not in ctx   # short: nothing it does not need
    assert "Comparison map" in assistant.build_context("Is a share riskier than an FD?")


def test_a_named_metric_pulls_in_its_plain_definition():
    assert "METRIC DEFINITIONS" in assistant.build_context("what is return on equity?") and "tea stall" in assistant.build_context("what is return on equity?")


def test_only_the_last_turns_are_sent_and_the_reply_streams(monkeypatch):
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(20)]
    seen = {}
    def fake_stream(model, messages):
        seen.update(model=model, messages=messages)
        yield from ("Hel", "lo")
    out = "".join(assistant.reply(history, "next?", None, "gemma4:12b", stream=fake_stream))
    assert out == "Hello" and seen["model"] == "gemma4:12b"
    assert [m["content"] for m in seen["messages"][1:]] == [f"m{i}" for i in range(12, 20)] + ["next?"]


def test_embedding_models_are_not_offered_for_chat(monkeypatch):
    monkeypatch.setattr(llm, "available_models", lambda: ["qwen2.5:7b-instruct", "nomic-embed-text:latest", "gemma4:12b"])
    assert assistant.chat_models() == ["qwen2.5:7b-instruct", "gemma4:12b"]


def test_chat_stream_parses_ollama_lines_and_raises_its_errors(monkeypatch):
    import json
    class Resp:
        def __init__(self, lines): self.lines = lines
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(self.lines)
    ok = [json.dumps({"message": {"content": "Hi "}}).encode(), b"", json.dumps({"message": {"content": "there"}, "done": True}).encode()]
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda req, timeout: Resp(ok))
    assert "".join(llm.chat_stream("m", [])) == "Hi there"
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda req, timeout: Resp([json.dumps({"error": "model not found"}).encode()]))
    with pytest.raises(RuntimeError, match="model not found"):
        list(llm.chat_stream("m", []))


def test_a_name_that_is_not_on_the_watchlist_is_described_by_its_subject(monkeypatch):
    for f, v in (("price_row", {}), ("technical_snapshot", {})):
        monkeypatch.setattr(assistant.research, f, lambda s, v=v: v)
    monkeypatch.setattr(assistant.research, "fundamentals_view", lambda s, sec: {"rows": []})
    monkeypatch.setattr(assistant.llm, "search", lambda *a, **k: [])
    ctx = assistant.build_context("Why the warning?", "XYZ", subject={"name": "Xyz Ltd", "sector": "IT", "notes": ["Points for buying: strong trend."]})
    assert "FACT SHEET: XYZ" in ctx and "[F1] Points for buying: strong trend." in ctx


def test_numbers_the_model_made_up_are_caught():
    ctx = "[F1] Yearly return over 3 years: 11.5%. [F2] Latest NAV ₹96.53 on 18 Dec 2026. [F3] Total interest ₹37,000."
    ok = "**Bottom line:** it grew 11.5% a year [F2]... NAV ₹96.53 [F2], interest ₹37,000 [F3]. 1. first 2. second"
    assert assistant.unsupported_numbers(ok, ctx) == []
    assert assistant.unsupported_numbers("It will reach ₹120 and returned 14.2%.", ctx) == ["₹120", "14.2%"]


def test_a_fund_or_scheme_gets_its_own_formulas():
    assert "NAV" in assistant.build_context("why?", subject={"name": "X", "sector": "Mutual fund, Equity", "notes": []})
    assert "KVP doubles" in assistant.build_context("why?", subject={"name": "MIS", "sector": "Government small-savings scheme", "notes": []})


def test_the_model_does_not_think_and_runs_cold(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "chat_stream", lambda model, msgs, temperature, think, **k: seen.update(think=think, temperature=temperature) or iter(["ok"]))
    assert "".join(assistant.reply([], "q", None, "gemma4:12b")) == "ok" and seen == {"think": False, "temperature": 0.1}


def test_python_adds_costs_tax_suitability_and_the_comparison_map():
    ctx = assistant.build_context("is it good?", subject={"name": "MIS", "sector": "Government small-savings scheme", "kind": "scheme", "notes": ["Pays ₹3,083 a month."]})
    assert "[F1] Pays ₹3,083 a month." in ctx and "What kind of investment this is: Government small-savings scheme" in ctx
    assert "Comparison map of investment types" in ctx and "Bank fixed deposit" in ctx and "Equity mutual fund" in ctx
    share = assistant.build_context("costs?", subject={"name": "X", "sector": "IT", "kind": "stock", "notes": []})
    assert "Cost to buy ₹100,000 and later sell it" in share and "first ₹125,000 of long-term gains" in share


@pytest.mark.parametrize("text, has_subject, model_says, intent", [
    ("ITC", False, None, "investment"),                                           # a bare name: rules, no model call
    ("Parag Parikh Flexi Cap", False, None, "investment"),
    ("Is it good for 5 years?", True, None, "followup"),                          # a pronoun with something analysed above
    ("Is Tata good for the long term?", False, {"intent": "question", "name": ""}, "question"),
    ("Is ITC good for 5 years?", False, {"intent": "investment_question", "name": "ITC"}, "investment_question"),
    ("Is ITC good?", False, {"intent": "investment_question", "name": ""}, "question"),     # a named question needs a name
])
def test_intent_is_decided_by_rules_first_then_the_model(text, has_subject, model_says, intent):
    calls = []
    def classify(t):
        calls.append(t)
        return model_says
    out = chat.detect_intent(text, has_subject, classify)
    assert out["intent"] == intent and (calls == [] if model_says is None else calls == [text])


def test_a_stopped_model_makes_a_question_general_not_an_error():
    assert chat.detect_intent("Is Tata good for the long term?", classify=lambda t: 1 / 0) == {"intent": "question", "name": "", "how": "rules (the model is not running)"}


def test_the_router_graph_sends_names_to_the_investment_agent_and_questions_to_the_question_agent():
    found = {"matches": [{"category": "listed"}], "errors": []}
    r = chat.route("ITC", find=lambda name: found)
    assert r["agent"] == "investment" and r["found"] is found and r["name"] == "ITC"
    r = chat.route("Is ITC good for 5 years?", classify=lambda t: {"intent": "investment_question", "name": "ITC"}, find=lambda name: found)
    assert r["agent"] == "investment" and r["intent"] == "investment_question" and r["name"] == "ITC"
    r = chat.route("What is NAV?", classify=lambda t: {"intent": "question", "name": ""}, find=lambda name: 1 / 0)
    assert r["agent"] == "question" and "found" not in r
