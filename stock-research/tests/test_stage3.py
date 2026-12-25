"""Stage 3 of the review improvements: one action, the scorecard, the honest track record, the decision strip."""
from datetime import date

import pytest

from stock_research import ledger, verdict


@pytest.mark.parametrize("short, long, action", [
    ("Invest", "Invest", "Buy now"), ("Wait", "Invest", "Buy in parts over 3 months"), ("Don't invest", "Invest", "Buy in parts over 3 months"),
    ("Invest", "Invest small", "Buy a little now"), ("Wait", "Invest small", "Buy a little, in parts"),
    ("Invest", "Wait", "Short-term buy only (up to 6 months)"), ("Wait", "Wait", "Wait"), ("Invest", "Don't invest", "Avoid"),
    (None, "Not enough data", "Not enough data")])
def test_one_action_combines_the_two_calls(short, long, action):
    assert verdict.action(short, long)["action"] == action


@pytest.mark.parametrize("short, long, says", [
    ("Invest", "Invest", "Good for 3 months, 6 months and the long run"),
    ("Wait", "Invest", "Good for the long run; no edge for the next 3 or 6 months, so spread the buying"),
    ("Invest", "Invest small", "Good for 3 and 6 months; only a small part for the long run"),
    ("Wait", "Invest small", "A small part for the long run; no edge for the next 3 or 6 months"),
    ("Invest", "Wait", "Only a short trade: rising now (3 to 6 months), but no case for the long run"),
    ("Wait", "Wait", "Nothing to do now: no edge for 3 months, 6 months or the long run"),
    ("Invest", "Don't invest", "Avoid: rising now, but the long run says don't invest"),
    ("Wait", "Don't invest", "Avoid: not for 3 months, 6 months or the long run")])
def test_the_action_says_what_all_three_calls_mean(short, long, says):
    assert verdict.action(short, long)["says"] == says


def test_the_3_month_call_follows_the_6_month_ranking_and_says_it_is_weaker():
    t = verdict.three_decide({"call": "Invest", "hold": "6 months", "rank": 0.9})
    assert t["call"] == "Invest" and t["hold"] == "3 months"
    assert any("25 of 41" in r and "weaker" in r for r in t["reasons"])
    assert verdict.three_decide({"call": "Wait", "rank": 0.6})["call"] == "Wait"
    assert verdict.three_decide(None) is None


def test_the_3_month_call_is_recorded_for_the_track_record(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    n = ledger.record_calls("ABC", 100.0, {"call": "Invest", "hold": "6 months"}, {"call": "Invest", "hold": "5+ years"},
                            three={"call": "Invest", "hold": "3 months"}, made=date(2026, 12, 25))
    assert n == 3


def test_the_scorecard_rows_carry_a_number_a_mark_and_what_good_looks_like():
    card = {"quality": {"score": 85}, "metrics": {"profit_cagr_all": 0.05, "roe": 0.49, "debt_equity": 0.1}, "return_6m": 0.21,
            "short": {"rank": 0.86}, "value": {"ok": True, "margin": -0.24, "price": 2475.0, "cases": {"bear": 1469, "base": 1869, "bull": 2332},
                                                  "implied_growth": 0.09, "inputs": {"growth_seen": 0.05}}}
    rows = {r["label"]: r for r in verdict.scorecard(card)}
    assert rows["Business health"]["value"] == "85/100" and rows["Business health"]["mark"] == "✅"
    assert rows["Profit growth"]["mark"] == "⚠️" and rows["Debt"]["mark"] == "✅" and rows["Return on equity"]["value"] == "49%"
    assert rows["Last 6 months"]["value"] == "Up 21%" and "86%" in rows["Last 6 months"]["note"]
    assert rows["Price vs worth"]["mark"] == "⚠️" and "₹2,475 vs ₹1,869" in rows["Price vs worth"]["value"]


def test_the_ruler_places_the_price_against_the_range():
    assert "▶ above the range" in verdict.ruler({"ok": True, "price": 2475.0, "cases": {"bear": 1469, "base": 1869, "bull": 2332}})
    assert "◀ below the range" in verdict.ruler({"ok": True, "price": 1000.0, "cases": {"bear": 1469, "base": 1869, "bull": 2332}})
    assert verdict.ruler(None) == ""


def test_the_track_record_grades_the_calls_shown(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    n = ledger.record_calls("TCS", 2475.0, {"call": "Invest"}, {"call": "Wait", "hold": ""}, made=date(2026, 12, 25))
    assert n == 2
    rows = ledger._connect().execute("SELECT horizon, due, decision, level FROM decisions ORDER BY horizon").fetchall()
    assert rows == [("6 months", "2027-06-25", "Invest", 1), ("long run", "2029-12-24", "Wait", 0)]
    assert ledger.record_calls("TCS", 2475.0, {"call": "Invest"}, {"call": "Wait"}, made=date(2026, 12, 25)) == 0   # once a day


def test_the_worth_line_names_the_likely_worth():
    line = verdict.ruler({"ok": True, "price": 465.0, "cases": {"bear": 88, "base": 120, "bull": 153}})
    assert line.endswith("(bad case · likely ● ₹120 · good case)") and line.startswith("worth ₹88 ")


def _price_note(seen, implied, margin=-0.1):
    c = {"metrics": {}, "value": {"ok": True, "margin": margin, "price": 100.0, "implied_growth": implied,
                                  "cases": {"bear": 60, "base": 90, "bull": 120}, "inputs": {"growth_seen": seen}}}
    return next(r["note"] for r in verdict.scorecard(c) if r["label"] == "Price vs worth")


def test_the_price_note_says_what_the_price_needs_and_what_was_counted():
    assert _price_note(0.37, 0.23) == ("the price needs 23% growth a year for 10 years; it grew 37% a year, "
                                       "but the worth counts at most 20% because growth that fast rarely lasts")
    assert _price_note(0.15, 0.10) == "the price needs 10% growth a year for 10 years; it grew 15% a year"
    assert _price_note(0.08, 0.25) == "the price needs 25% growth a year for 10 years; it grew only 8% a year"
