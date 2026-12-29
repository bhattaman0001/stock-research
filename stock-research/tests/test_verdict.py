import re

import pytest

from stock_research import verdict


def card(score=80, flags=(), margin=0.30, growth=0.18, roe=0.20, trend="uptrend", kind="stock", value=True, implied=0.08):
    v = None
    if value:
        base = 100 * (1 + margin)
        v = {"ok": True, "margin": margin, "price": 100.0, "cases": {"bear": base * 0.7, "base": base, "bull": base * 1.4},
             "implied_growth": implied, "inputs": {"growth_seen": growth}}
    return {"symbol": "ABC", "kind": kind, "sector": "Industrials", "quality": {"score": score}, "flags": list(flags), "value": v,
            "snap": {"trend": trend}, "metrics": {"profit_cagr_all": growth, "roe": roe, "fcf_conversion": 0.9}}


@pytest.mark.parametrize("kw, call, hold", [
    (dict(score=80, margin=0.30, growth=0.18, roe=0.20), "Invest", "5+ years"),
    (dict(score=70, margin=0.0, growth=0.10, roe=0.12, implied=0.08), "Invest", "3-5 years"),
    (dict(score=55, margin=0.50), "Invest small", "until it reaches about ₹150"),
])
def test_a_good_business_at_a_good_price_is_an_invest_with_a_duration(kw, call, hold):
    v = verdict.decide(card(**kw))
    assert v["call"] == call and hold in v["hold"]


def test_a_strong_business_at_a_stretched_price_is_a_wait_with_the_price_it_becomes_fair_at():
    v = verdict.decide(card(score=70, margin=-0.40, growth=0.08, implied=0.30))
    assert v["call"] == "Wait" and any("becomes fair below ₹60" in r for r in v["reasons"])


@pytest.mark.parametrize("kw, call", [
    (dict(score=55, margin=0.0, growth=0.10, implied=0.08), "Wait"),
    (dict(score=55, margin=-0.40, growth=0.08, implied=0.30), "Don't invest"),
    (dict(score=40), "Don't invest"),
    (dict(score=80, flags=("debt above equity", "profit shrank")), "Don't invest"),
    (dict(score=None), "Not enough data"),
])
def test_weak_or_average_businesses_without_a_price_edge_are_not_investments(kw, call):
    assert verdict.decide(card(**kw))["call"] == call


def test_no_fair_price_is_judged_on_the_business_and_said_so():
    v = verdict.decide(card(score=80, value=False))
    assert v["call"] == "Invest" and any("fair price could not be worked out" in r for r in v["reasons"])


def test_a_worth_far_above_the_price_is_treated_as_fair_with_a_data_note():
    v = verdict.decide(card(score=55, margin=1.5))
    assert v["call"] == "Wait" and any("too good to trust" in r for r in v["reasons"])        # average + fair, not average + cheap


def test_the_chart_only_sets_the_timing():
    assert verdict.decide(card(trend="downtrend"))["timing"] == "Buy in 3 parts over 3 months"
    assert verdict.decide(card(trend="uptrend"))["timing"] == "Buy now"
    assert verdict.decide(card(trend="downtrend"))["call"] == verdict.decide(card(trend="uptrend"))["call"] == "Invest"
    assert verdict.decide(card(score=40))["timing"] is None


def test_funds_and_trusts_get_no_business_verdict_and_reasons_carry_numbers():
    assert verdict.decide(card(kind="etf")) is None and verdict.decide(card(kind="reit")) is None
    for kw in (dict(), dict(score=55, margin=0.3), dict(score=70, margin=-0.4, implied=0.3), dict(score=40)):
        v = verdict.decide(card(**kw))
        assert v["reasons"] and all(re.search(r"\d", r) for r in v["reasons"]) and "share" not in v["hold"]


def test_card_lines_start_with_the_verdict():
    from stock_research import research
    c = {"verdict": {"call": "Invest", "hold": "5+ years", "timing": "Buy now", "reasons": ["Business health 80/100 (strong)."]},
         "buy": [], "sell": [], "holding": {"range": "x", "why": []}, "stats": [], "headlines": []}
    lines = research.card_lines(c)
    assert lines[0].startswith("Verdict (Python rules): Invest, hold 5+ years") and lines[1] == "Verdict reason: Business health 80/100 (strong)."


def test_a_fair_price_by_growth_says_why_it_is_fair():
    v = verdict.decide(card(score=85, margin=-0.24, growth=0.05, implied=0.06))
    assert v["call"] == "Invest" and any("you pay for about 6% growth a year; it has grown 5%" in r for r in v["reasons"])


def bank(margin, implied_roe, roe):
    c = card(score=80, kind="bank")
    base = 100 * (1 + margin)
    c["value"] = {"ok": True, "method": "pb", "margin": margin, "price": 100.0, "cases": {"bear": base * 0.7, "base": base, "bull": base * 1.4},
                  "implied_roe": implied_roe, "implied_growth": None, "inputs": {"roe": roe, "growth_seen": None}}
    return c


def test_a_bank_fair_on_return_on_equity_says_so_not_close_to_its_worth():
    r = " ".join(verdict.decide(bank(-0.25, 0.16, 0.15))["reasons"])
    assert "close to its worth" not in r and "you pay for about 16% return on equity; it earns 15%" in r


def test_an_expensive_bank_states_the_gap_correctly():
    r = " ".join(verdict.decide(bank(-0.30, 0.25, 0.12))["reasons"])
    assert "43% above its worth of about ₹70" in r and "assumes 25% return on equity; it earns 12%" in r


def test_a_missing_margin_is_judged_on_the_business_alone():
    c = card(score=80); c["value"]["margin"] = None
    v = verdict.decide(c)
    assert v["call"] == "Invest" and any("could not be worked out" in x for x in v["reasons"])


def test_the_model_gets_the_verdict_not_the_old_time_frame_call(monkeypatch):
    from stock_research import portfolio, research
    monkeypatch.setattr(portfolio, "setup_lines", lambda s: ["A few days to 1 month: Avoid buying now."])
    c = {"verdict": {"call": "Invest", "hold": "5+ years", "timing": "Buy now", "reasons": ["Business health 80/100 (strong)."]}, "setup": {"x": 1},
         "buy": [], "sell": [], "holding": {"range": "x", "why": []}, "stats": [], "headlines": [], "backtest": None}
    assert not any("Avoid buying now" in l for l in research.card_lines(c))


UNIVERSE = [i / 100 for i in range(-50, 50)]          # 100 shares' 6-month returns, -50% to +49%


def short_card(ret, score=80, kind="stock"):
    return card(score=score, kind=kind) | {"return_6m": ret, "facts": {"close": 100.0}}


def test_the_top_fifth_by_6_month_return_is_an_invest_for_6_months():
    v = verdict.short_decide(short_card(0.45), UNIVERSE)
    assert v["call"] == "Invest" and v["hold"] == "6 months" and "Sell sooner" not in v["exit"] and v["exit"].startswith("Review on ")
    assert v["rank"] >= 0.8 and any("13 of 20 half-years" in r for r in v["reasons"])


@pytest.mark.parametrize("ret, call", [(0.20, "Wait"), (-0.20, "Don't invest")])
def test_below_the_top_fifth_it_waits_or_stays_out(ret, call):
    assert verdict.short_decide(short_card(ret), UNIVERSE)["call"] == call


def test_a_weak_business_is_never_a_6_month_invest():
    assert verdict.short_decide(short_card(0.48, score=40), UNIVERSE)["call"] == "Don't invest"


def test_too_little_to_rank_against_or_no_return_is_not_enough_data():
    assert verdict.short_decide(short_card(0.45), UNIVERSE[:40])["call"] == "Not enough data"
    assert verdict.short_decide(short_card(None), UNIVERSE)["call"] == "Not enough data"
    assert verdict.short_decide(short_card(0.45, kind="etf"), UNIVERSE) is None


def test_card_lines_give_the_6_month_verdict_first():
    from stock_research import research
    c = {"short": {"call": "Invest", "hold": "6 months", "exit": "Hold the full 6 months, then check it again in 6 months.",
                   "reasons": ["Up +45% in the last 6 months: better than 95% of 100 large Indian shares."]},
         "verdict": {"call": "Wait", "hold": "", "timing": None, "reasons": ["Business health 70/100 (strong)."]},
         "buy": [], "sell": [], "holding": {"range": "x", "why": []}, "stats": [], "headlines": []}
    lines = research.card_lines(c)
    assert lines[0].startswith("6-month verdict (Python rules): Invest, hold 6 months") and any(l.startswith("Verdict (Python rules): Wait") for l in lines)


def test_the_reason_names_the_comparison_group_and_its_date():
    v = verdict.short_decide(short_card(0.45) | {"in_universe": True}, UNIVERSE, asof="2026-12-24")
    assert "better than 95% of 100 Nifty 200 shares (prices to 2026-12-24)" in v["reasons"][0]


def test_a_share_outside_nifty_200_is_not_called_invest_on_untested_evidence():
    v = verdict.short_decide(short_card(0.45) | {"in_universe": False}, UNIVERSE, asof="2026-12-24")
    assert v["call"] == "Wait" and any("not in Nifty 200" in r for r in v["reasons"])


def test_stale_or_short_universes_are_not_used_or_kept(monkeypatch, tmp_path):
    import sqlite3
    from stock_research import config, scanner
    db = tmp_path / "p.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE prices (symbol TEXT, date TEXT, close REAL)")
        for i in range(60):
            c.executemany("INSERT INTO prices VALUES (?,?,?)", [(f"S{i}", f"2026-{1 + d // 28:02d}-{1 + d % 28:02d}", 100 + d) for d in range(127)])
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(scanner, "members", lambda key: [{"symbol": f"S{i}"} for i in range(60)])
    verdict._universe.clear()
    assert verdict.universe_returns("nifty200", today="2026-12-24") == []          # newest prices are from May: too old to compare
    assert ("nifty200", "2026-12-24") not in verdict._universe                      # an empty answer is not kept for the day
    assert len(verdict.universe_returns("nifty200", today="2026-05-10")) == 60
    monkeypatch.setattr(scanner, "members", lambda key: 1 / 0)
    verdict._universe.clear()
    assert verdict.universe_returns("nifty200", today="2026-05-10") == []          # a failed member list gives Not enough data, no crash


# ---- Buffett and Coffee Can move the long-run call one step when they agree

def _ck(buffett, can):
    return {"buffett": {"pass": buffett, "score": 85 if buffett else 40, "breaker": None},
            "coffee_can": {"pass": can, "label": "10 of 10 years" if can is not None else "too new"}}


def _with(ck, **kw):
    return card(**kw) | {"checklists": ck}


def test_both_pass_raises_invest_small():
    v = verdict.decide(_with(_ck(True, True), score=55, margin=0.50))
    assert v["call"] == "Invest" and v["hold"] == "5+ years" and v["timing"]


def test_both_pass_gives_invest_five_years():
    v = verdict.decide(_with(_ck(True, True), score=70, margin=0.0, growth=0.10, roe=0.12, implied=0.08))
    assert v["call"] == "Invest" and v["hold"] == "5+ years"


def test_both_fail_lowers_invest_and_invest_small():
    assert verdict.decide(_with(_ck(False, False), score=80, margin=0.30))["call"] == "Invest small"
    v = verdict.decide(_with(_ck(False, False), score=55, margin=0.50))
    assert v["call"] == "Wait" and v["hold"] == "" and v["timing"] is None


@pytest.mark.parametrize("ck", [_ck(True, False), _ck(False, True), _ck(True, None), _ck(None, False), None])
def test_one_pass_too_new_or_missing_no_change(ck):
    assert verdict.decide(_with(ck, score=55, margin=0.50))["call"] == "Invest small"
    assert verdict.decide(_with(ck, score=80, margin=0.30))["call"] == "Invest"


@pytest.mark.parametrize("kw", [dict(score=70, margin=-0.40, growth=0.08, implied=0.30),     # strong but expensive: Wait
                                dict(score=40),                                              # weak: Don't invest
                                dict(score=55, margin=0.0)])                                 # average at a fair price: Wait
def test_never_raises_wait_expensive_or_weak(kw):
    before = verdict.decide(card(**kw))["call"]
    assert verdict.decide(_with(_ck(True, True), **kw))["call"] == before


def test_a_cyclical_kept_small_is_not_raised():
    c = _with(_ck(True, True), score=80, margin=0.30) | {"sector": "Basic Materials", "industry": "Steel"}
    assert verdict.decide(c)["call"] == "Invest small"


def test_switch_off_no_change(monkeypatch):
    monkeypatch.setattr(verdict, "INVESTOR_ADJUST", False)
    assert verdict.decide(_with(_ck(True, True), score=55, margin=0.50))["call"] == "Invest small"


def test_reason_names_both_checks():
    v = verdict.decide(_with(_ck(True, True), score=55, margin=0.50))
    assert any("Buffett (85/100)" in r and "Coffee Can (10 of 10 years)" in r and r.startswith("Raised to Invest") for r in v["reasons"])
    v = verdict.decide(_with(_ck(False, False), score=80, margin=0.30))
    assert any(r.startswith("Lowered to Invest small") for r in v["reasons"])


def test_a_failed_past_test_turns_the_adjustment_off(monkeypatch):
    from stock_research import investor_backtest
    monkeypatch.setattr(verdict, "OWNER_KEEPS_ON", False)
    investor_backtest.save({"years": [], "wins": 2, "judged": 9, "kept": False})
    assert verdict.decide(_with(_ck(True, True), score=55, margin=0.50))["call"] == "Invest small"
    investor_backtest.save({"years": [], "wins": 7, "judged": 9, "kept": True})
    assert verdict.decide(_with(_ck(True, True), score=55, margin=0.50))["call"] == "Invest"


def test_an_unreadable_or_unjudged_past_test_does_not_break_the_verdict(monkeypatch):
    from stock_research import investor_backtest
    investor_backtest.save({"years": [], "wins": 0, "judged": 0, "kept": None})
    assert verdict.decide(_with(_ck(True, True), score=55, margin=0.50))["call"] == "Invest"
    monkeypatch.setattr(investor_backtest, "load", lambda: (_ for _ in ()).throw(OSError("disk")))
    assert verdict.decide(_with(_ck(True, True), score=55, margin=0.50))["call"] == "Invest"


def test_your_choice_keeps_the_adjustment_on_after_a_failed_past_test(monkeypatch):
    from stock_research import investor_backtest
    investor_backtest.save({"years": [], "wins": 3, "judged": 6, "kept": False})
    monkeypatch.setattr(verdict, "OWNER_KEEPS_ON", True)
    assert verdict.decide(_with(_ck(True, True), score=55, margin=0.50))["call"] == "Invest"
    monkeypatch.setattr(verdict, "OWNER_KEEPS_ON", False)
    assert verdict.decide(_with(_ck(True, True), score=55, margin=0.50))["call"] == "Invest small"


def test_summary_says_on_by_your_choice(monkeypatch):
    from stock_research import investor_backtest
    monkeypatch.setattr(verdict, "OWNER_KEEPS_ON", True)
    s = investor_backtest.summary({"at": "2026-12-29T22:00:00", "wins": 3, "judged": 6, "kept": False})
    assert "3 of 6" in s and "on by your choice" in s


def test_the_past_result_is_read_once_until_it_is_saved_again(monkeypatch):      # 10
    from stock_research import investor_backtest
    investor_backtest.save({"years": [], "wins": 5, "judged": 9, "kept": True})
    reads = []
    real = investor_backtest._read
    monkeypatch.setattr(investor_backtest, "_read", lambda: reads.append(1) or real())
    for _ in range(3):
        verdict.decide(_with(_ck(True, True), score=55, margin=0.50))
    assert len(reads) <= 1
    investor_backtest.save({"years": [], "wins": 1, "judged": 9, "kept": False})
    assert investor_backtest.load()["kept"] is False
