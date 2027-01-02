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
            "snap": {"close": 3412.0, "trend": "up", "sma": {20: 3390.0, 50: 3350.0, 200: 3200.0}, "volatility_pct": 1.4,
                     "levels": {"support": [{"level": 3320.0, "touches": 3}], "resistance": [{"level": 3560.0, "touches": 2}]}}}
    return card | over


RANKED = {"status": "ranked", "rank": 12, "of": 196, "in_top": True, "asof": "2027-01-02"}


def test_verdict_line_uses_the_action_hold_and_amount(monkeypatch):
    m = dl.mentor_card(_card(), RANKED)
    assert m["verdict"]["call"] and m["verdict"]["hold"] == "5+ years" and "₹40,000" in m["verdict"]["amount_line"]


def test_financials_include_growth_roe_debt_valuation_and_flags(monkeypatch):
    monkeypatch.setattr(dl.valuation, "stretch", lambda v: (0.03, "fair"))
    text = " ".join(dl.mentor_card(_card(), RANKED)["financials"])
    for part in ("11%", "24%", "0.1", "fair", "2 red flags"):
        assert part in text, part


def test_technicals_include_trend_averages_levels_and_volatility():
    text = " ".join(dl.mentor_card(_card(), RANKED)["technicals"])
    for part in ("up", "50-day", "200-day", "3,320", "3,560", "1.4%"):
        assert part in text, part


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
    monkeypatch.setattr(dl.valuation, "stretch", lambda v: (0.03, "fair"))
    m = dl.mentor_card(_card(), RANKED)
    facts = " ".join(m["facts"])
    for line in m["financials"] + m["technicals"] + [m["verdict"]["amount_line"], m["momentum_line"]]:
        for num in re.findall(r"\d[\d,.]*", line):
            assert num in facts, (num, line)
