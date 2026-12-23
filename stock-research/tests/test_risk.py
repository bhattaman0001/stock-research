import random

import pytest

from stock_research import portfolio


@pytest.fixture
def free(monkeypatch):
    """Zero transaction costs so the arithmetic is exact and checkable by hand."""
    monkeypatch.setattr(portfolio.technicals, "side_costs", lambda side, order_value=0: 0.0)


def P(**kw):
    base = dict(capital=100000.0, risk_per_trade_pct=1.0, max_stock_pct=100.0)
    return portfolio.Profile(**{**base, **kw})


def size(profile, entry=100.0, atr=2.0, supports=(), resistances=(), horizon="medium"):
    return portfolio.size_position(profile, entry, atr, list(supports), list(resistances), "TST", horizon)


# ---- the core formula: (capital x risk%) / (entry - stop) ----
def test_basic_position_size(free):
    p = size(P())                                   # stop = 100 - 2.5 x 2 = 95, risk/share 5, budget 1000
    assert p["stop"] == 95.0 and p["risk_per_share"] == 5.0 and p["qty"] == 200
    assert p["limited_by"] == "risk budget" and p["worst_case_loss"] == 1000.0


def test_per_stock_cap_binds(free):
    p = size(P(max_stock_pct=15))                   # 15% of 1,00,000 = 15,000 -> 150 shares
    assert p["qty"] == 150 and p["limited_by"] == "per-stock limit" and p["worst_case_loss"] == 750.0


def test_never_exceeds_any_cap_for_random_inputs(free):
    rng = random.Random(1)
    for _ in range(200):
        pr = P(capital=rng.uniform(20000, 2e6), risk_per_trade_pct=rng.choice([0.5, 1, 2]), max_stock_pct=rng.choice([10, 15, 20]))
        entry, atr = rng.uniform(50, 3000), rng.uniform(1, 80)
        p = size(pr, entry=entry, atr=atr, horizon=rng.choice(["short", "medium", "long"]))
        assert p["qty"] * entry <= pr.capital * pr.resolved()["max_stock_pct"] / 100 + 1e-6
        assert p["qty"] >= 0 and p["qty"] <= min(p["caps"].values())
        assert p["worst_case_loss"] <= p["risk_budget"] + 1e-6


# ---- costs are inside the worst case ----
def test_costs_are_included_and_loss_stays_within_budget():
    p = size(P(), entry=500.0, atr=10.0)            # real Groww costs
    assert p["worst_case_loss"] <= p["risk_budget"]
    assert p["qty"] <= int(p["risk_budget"] // p["risk_per_share"])         # costs can only reduce the share count
    assert p["gap_loss"] > p["worst_case_loss"]


def test_costs_reduce_shares_compared_with_free_trading(monkeypatch):
    with_costs = size(P(), entry=500.0, atr=10.0)["qty"]
    monkeypatch.setattr(portfolio.technicals, "side_costs", lambda side, order_value=0: 0.0)
    assert with_costs <= size(P(), entry=500.0, atr=10.0)["qty"]


# ---- stop placement ----
def test_support_stop_used_when_it_is_a_sensible_distance(free):
    p = size(P(), supports=[{"level": 96.0, "touches": 4}])        # stop 96 - 0.5 x 2 = 95
    assert p["stop"] == 95.0 and "support zone" in p["stop_method"]


def test_support_too_close_falls_back_to_atr_stop(free):
    p = size(P(), supports=[{"level": 99.5, "touches": 4}])        # would be only 0.75 ATR away: noise
    assert p["stop"] == 95.0 and "ATR" in p["stop_method"] and "support" not in p["stop_method"]


def test_skips_a_too_close_zone_and_uses_the_next_one_down(free):
    zones = [{"level": 99.5, "touches": 4}, {"level": 96.0, "touches": 8}]      # 99.5 is noise; 96 -> stop 95
    p = size(P(), supports=zones)
    assert p["stop"] == 95.0 and "96.00" in p["stop_method"] and "8 touches" in p["stop_method"]


def test_weak_zones_with_few_touches_are_not_used_as_support(free):
    zones = [{"level": 96.0, "touches": 1}, {"level": 90.0, "touches": 6}]      # 96 has 1 touch; 90 is too far for the range
    p = size(P(), supports=zones)
    assert "support" not in p["stop_method"] and p["stop"] == 95.0


def test_support_above_price_is_ignored(free):
    assert "support" not in size(P(), supports=[{"level": 110.0, "touches": 2}])["stop_method"]


def test_longer_horizon_means_wider_stop_and_fewer_shares(free):
    short, long_ = size(P(), horizon="short"), size(P(), horizon="long")
    assert long_["stop"] < short["stop"] and long_["qty"] < short["qty"]
    assert short["worst_case_loss"] == pytest.approx(long_["worst_case_loss"], abs=5)   # same rupee risk either way


# ---- reward/risk and warnings ----
def test_reward_risk_and_warning(free):
    good = size(P(), resistances=[{"level": 110.0, "touches": 3}])
    assert good["reward_risk"] == 2.0 and not any("Not much room to rise" in w for w in good["warnings"])
    bad = size(P(), resistances=[{"level": 105.0, "touches": 3}])
    assert bad["reward_risk"] == 1.0 and any("Not much room to rise" in w for w in bad["warnings"])


def test_zero_shares_explains_why_and_how_much_capital_is_needed(free):
    p = size(P(capital=1000.0), entry=5000.0, atr=100.0)
    assert p["qty"] == 0 and any("1 share costs ₹5,000, more than the ₹1,000 you put in" in w for w in p["warnings"])


def test_high_volatility_is_warned(free):
    assert any("It swings a lot" in w for w in size(P(), atr=6.0)["warnings"])
    assert not any("It swings a lot" in w for w in size(P(), atr=2.0)["warnings"])


def test_tolerance_presets_and_explicit_values():
    assert portfolio.Profile(risk_tolerance="conservative").resolved() == {"risk_per_trade_pct": 5.0, "max_stock_pct": 100}
    assert portfolio.Profile(risk_tolerance="aggressive", max_stock_pct=12).resolved() == {"risk_per_trade_pct": 20.0, "max_stock_pct": 12}


def test_plan_says_which_capital_it_was_sized_for(free):
    p = size(P(capital=250000.0))
    assert p["capital"] == 250000.0 and "sector" not in p and set(p["caps"]) == {"risk budget", "per-stock limit"}


def test_a_plan_where_no_share_fits_returns_a_warning_instead_of_crashing():
    prof = portfolio.Profile(capital=1000)
    plan = portfolio.size_position(prof, 5000.0, 100.0, [], [], "BIG", "medium")
    assert plan["qty"] == 0 and plan["worst_case_loss"] == 0 and plan["gap_loss"] == 0
    assert any("more than the ₹1,000 you put in" in w for w in plan["warnings"])


def test_small_orders_get_a_fixed_cost_warning_and_big_ones_do_not():
    small = portfolio.size_position(portfolio.Profile(capital=500, risk_tolerance="moderate"), 161.81, 3.67, [], [], "NXST", "medium")
    assert any("Fixed costs take" in w for w in small["warnings"])
    big = portfolio.size_position(portfolio.Profile(capital=5_000_000, risk_tolerance="moderate"), 161.81, 3.67, [], [], "NXST", "medium")
    assert not any("Fixed costs take" in w for w in big["warnings"])
