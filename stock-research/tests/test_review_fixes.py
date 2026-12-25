"""Fixes from the full review (docs/reviews/2026-12-25-full-review.md)."""
from datetime import date

from stock_research import verdict

UNIVERSE = [i / 100 for i in range(-50, 50)]


def card(score=80, margin=0.0, growth=0.05, implied=0.09, ret6=0.21):
    base = 100 * (1 + margin)
    return {"symbol": "ABC", "kind": "stock", "quality": {"score": score}, "flags": [], "snap": {"trend": "uptrend"},
            "metrics": {"profit_cagr_all": growth, "roe": 0.3}, "return_6m": ret6, "in_universe": True,
            "value": {"ok": True, "margin": margin, "price": 100.0, "cases": {"bear": base * 0.7, "base": base, "bull": base * 1.3},
                      "implied_growth": implied, "inputs": {"growth_seen": growth}}}


def test_returns_read_without_a_double_sign():
    up = verdict.short_decide(card(ret6=0.45), UNIVERSE)["reasons"][0]
    down = verdict.short_decide(card(ret6=-0.05), UNIVERSE)["reasons"][0]
    assert up.startswith("Up 45% in the last 6 months") and down.startswith("Down 5% in the last 6 months")


def test_the_6_month_exit_gives_a_review_date_in_one_line():
    v = verdict.short_decide(card(ret6=0.45), UNIVERSE, today=date(2026, 12, 25))
    assert v["exit"].startswith("Review on 25 Jun 2027.") and "Hold the full 6 months, then check it again" not in v["exit"]


def test_a_fair_price_by_growth_says_what_you_pay_for_not_close():
    r = " ".join(verdict.decide(card(margin=-0.24, growth=0.05, implied=0.09))["reasons"])
    assert "you pay for about 9% growth a year; it has grown 5%" in r and "close to the" not in r


def test_history_shows_the_verdicts_not_the_fair_value_jargon():
    from stock_research import app
    look = {"kind": "lookup", "query": "TCS", "session": "s", "ts": "2026-12-25T10:00", "meta": {}, "response": "TCS · NSE"}
    ana = {"kind": "analysis", "query": "TCS", "session": "s", "ts": "2026-12-25T10:01", "meta": {"picked": "Tata Consultancy Services"},
           "response": "6-month verdict (Python rules): Invest, hold 6 months; Review on 25 Jun 2027.\nVerdict (Python rules): Invest, hold 3-5 years; Buy now.\n"
                       "Fair value per share (discounted cash flow, Python): bear ₹1,469"}
    head, body = app.history_summary(look, [look, ana])
    assert "Tata Consultancy Services" in head and "6 months: :green[Invest]" in body and "Long run: :green[Invest · 3-5 years]" in body
    assert "discounted cash flow" not in body
    bond = {"kind": "analysis", "query": "navi ncd", "session": "t", "ts": "2026-12-25T11:01", "meta": {"category": "bond"},
            "response": "Bond researched: navi ncd (borrower navi). The call, decided by fixed Python rules: Buy a small part.\nReason..."}
    blook = {"kind": "lookup", "query": "navi ncd", "session": "t", "ts": "2026-12-25T11:00", "meta": {}, "response": ""}
    assert "Buy a small part" in app.history_summary(blook, [blook, bond])[1]


def test_health_is_shown_with_a_colour_that_means_good_or_bad():
    from stock_research import app
    assert [app.health_text(s) for s in (85, 55, 30, None)] == ["🟢 85", "🟡 55", "🔴 30", "—"]
