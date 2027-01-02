"""Door 1: the mentor card's lines, read only from the existing share card (Plan 20)."""

import re

import pytest

from stock_research import door_lookup as dl


def _card(**over):
    card = {"symbol": "TCS", "name": "Tata Consultancy Services", "quote": {"price": 3412.0, "time": "02 Jan 15:30"},
            "facts": {"as_of": "2027-01-01", "close": 3412.0},
            "verdict": {"call": "Invest", "colour": "green", "hold": "5+ years"}, "short": {"call": "Invest", "colour": "green"},
            "size": {"line": "Put in ₹40,000 (8%)", "shares": 11},
            "metrics": {"eps_cagr_all": 0.11, "roe": 0.24, "debt_equity": 0.1},
            "value": {"fair": 3300.0}, "flags": ["a", "b"],
            "snap": {"close": 3412.0, "trend": "uptrend", "sma": {20: 3390.0, 50: 3350.0, 200: 3200.0}, "volatility_pct": 1.4,
                     # the real shape (technicals.support_resistance): three zones each side, lowest first
                     "levels": {"support": [{"level": 3100.0, "touches": 2}, {"level": 3250.0, "touches": 2}, {"level": 3320.0, "touches": 3}],
                                "resistance": [{"level": 3560.0, "touches": 2}, {"level": 3700.0, "touches": 1}, {"level": 3900.0, "touches": 1}]}}}
    return card | over


RANKED = {"status": "ranked", "rank": 12, "of": 196, "in_top": True, "asof": "2027-01-02"}


def test_verdict_line_uses_the_action_hold_and_amount(monkeypatch):
    m = dl.mentor_card(_card(), RANKED)
    assert m["verdict"]["call"] and m["verdict"]["hold"] == "5+ years" and "₹40,000" in m["verdict"]["amount_line"]


def test_financials_include_growth_roe_debt_valuation_and_flags(monkeypatch):
    monkeypatch.setattr(dl.valuation, "stretch", lambda v: (0.03, "growth"))       # the real shape: (gap, method)
    monkeypatch.setattr(dl.valuation, "is_stretched", lambda v: False)
    monkeypatch.setattr(dl.valuation, "is_fair", lambda v: True)
    text = " ".join(dl.mentor_card(_card(), RANKED)["financials"])
    for part in ("11%", "24%", "0.1", "Price vs worth: fair", "3% more growth than it has shown", "2 red flags"):
        assert part in text, part
    assert "worth: growth" not in text


@pytest.mark.parametrize("fair, stretched, word", [(True, False, "fair"), (False, True, "stretched"), (False, False, "a little dear")])
def test_price_vs_worth_uses_the_apps_own_fair_and_stretched_rules(monkeypatch, fair, stretched, word):
    monkeypatch.setattr(dl.valuation, "stretch", lambda v: (0.12, "roe"))
    monkeypatch.setattr(dl.valuation, "is_fair", lambda v: fair)
    monkeypatch.setattr(dl.valuation, "is_stretched", lambda v: stretched)
    text = " ".join(dl.mentor_card(_card(), RANKED)["financials"])
    assert f"Price vs worth: {word}" in text and "12% more return on equity than it has shown" in text


def test_technicals_include_trend_averages_levels_and_volatility():
    text = " ".join(dl.mentor_card(_card(), RANKED)["technicals"])
    for part in ("Trend: uptrend", "50-day", "200-day", "Nearest support ₹3,320", "Nearest resistance ₹3,560", "1.4%"):
        assert part in text, part
    assert "3,100" not in text and "3,900" not in text


def test_missing_values_drop_their_lines():
    m = dl.mentor_card(_card(metrics={}, value=None, flags=[], snap={}), {"status": "not_listed", "rank": None, "of": 0})
    assert m["technicals"] == []
    assert all("None" not in x and "nan" not in x for x in m["financials"] + m["technicals"])


@pytest.mark.parametrize("rank, words", [
    (RANKED, "rank 12 of 196 — in the top 30 (if the swap were today)"),
    ({"status": "not_listed", "rank": None, "of": 196}, "not scored (not in the Nifty 200 list)"),
    ({"status": "short_history", "rank": None, "of": 196}, "not scored (too little history)")])
def test_momentum_line_for_each_status(rank, words):
    assert words in dl.mentor_card(_card(), rank)["momentum_line"]


def test_facts_hold_the_same_numbers_as_the_lines(monkeypatch):
    monkeypatch.setattr(dl.valuation, "stretch", lambda v: (0.03, "growth"))
    monkeypatch.setattr(dl.valuation, "is_fair", lambda v: True)
    monkeypatch.setattr(dl.valuation, "is_stretched", lambda v: False)
    m = dl.mentor_card(_card(), RANKED)
    facts = " ".join(m["facts"])
    for line in m["financials"] + m["technicals"] + [m["verdict"]["amount_line"], m["momentum_line"]]:
        for num in re.findall(r"\d[\d,.]*", line):
            assert num in facts, (num, line)


# ---- drawing it on the home page (AppTest)

from streamlit.testing.v1 import AppTest

from stock_research import assistant, products, research, tested
from tests.test_home import SCRIPT, card as home_card


@pytest.fixture
def looked_up(monkeypatch):
    calls = []
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(research, "analyse_listed",
                        lambda sym, name, kind, info=None, progress=None: calls.append(sym) or home_card(kind) | {"symbol": sym, "name": name})
    monkeypatch.setattr(tested, "momentum_rank", lambda sym, **k: RANKED)
    at = AppTest.from_string(SCRIPT, default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("share").run()
    at.chat_input(key="chat_input").set_value("RELIANCE").run()
    return at, calls


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])


def test_lookup_shows_the_mentor_card_by_default(looked_up):
    at, _ = looked_up
    t = _text(at)
    assert not at.exception
    for part in ("Financials", "Technicals", "rank 12 of 196", "not a licensed advisor"):
        assert part in t, part
    assert "Headline 0" not in t                                           # the full card stays behind the switch


def test_full_report_switch_shows_todays_card_without_a_new_analysis(looked_up):
    at, calls = looked_up
    sc = next(s for s in at.get("button_group") if "Full report" in s.options)
    sc.set_value("Full report").run()
    assert "Headline 0" in _text(at) and len(calls) == 1


def test_explain_this_card_asks_the_question_path(looked_up):
    at, _ = looked_up
    btn = next(b for b in at.button if b.key and b.key.startswith("door1_explain_"))
    btn.click().run()
    turns = at.session_state["turns"]
    assert any(t.get("question", "").startswith("Explain") for t in turns)


def test_no_expander_on_the_first_screen_still_holds(looked_up):
    at, _ = looked_up
    assert not at.main.expander


def test_a_card_without_a_verdict_says_not_enough_data():
    m = dl.mentor_card(_card(verdict=None, short=None), RANKED)
    assert m["verdict"]["call"] == "Not enough data" and "None" not in " ".join(m["facts"])
