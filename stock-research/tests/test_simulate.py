import numpy as np
import pandas as pd
import pytest

from stock_research import simulate


def navs(rates: dict[str, float], months: int = 72, wobble: float = 0.0, seed: int = 1) -> dict[str, pd.Series]:
    idx = pd.date_range(end="2026-11-30", periods=months, freq="ME")
    rng = np.random.default_rng(seed)
    out = {}
    for k, r in rates.items():
        monthly = (1 + r) ** (1 / 12) - 1 + rng.normal(0, wobble, months)
        out[k] = pd.Series(100 * np.cumprod(1 + monthly), index=idx)
    return out


def test_a_fixed_only_plan_has_no_range_and_grows_at_its_after_tax_rate():
    part = {"amount": 100000.0, "after_tax_interest": 21000.0, "years": 2}       # 10% a year after tax, compounded
    out = simulate.run([part], 0.0, None, None, 2)
    assert out["p10"] == out["p50"] == out["p90"]
    assert out["final"]["p50"] == pytest.approx(121000.0, rel=1e-6) and out["final"]["loss_chance"] == 0.0
    assert out["final"]["safe_year"] == 1


def test_a_steady_fund_compounds_and_long_term_gains_above_the_exemption_are_taxed():
    r = simulate.joint_returns(navs({"A": 0.12}))
    out = simulate.run([], 1_000_000.0, r, {"A": 1.0}, 5, paths=200)
    gross = 1_000_000 * 1.12 ** 5
    tax = (gross - 1_000_000 - 125000) * 0.125 * 1.04
    assert out["final"]["p50"] == pytest.approx(gross - tax, rel=1e-3)
    assert out["final"]["p10"] == pytest.approx(out["final"]["p90"], rel=1e-3)          # no wobble, no range
    assert out["years"] == [1, 2, 3, 4, 5]


def test_a_jumpy_fund_gives_a_wide_range_and_a_chance_of_loss_that_shrinks_with_time():
    r = simulate.joint_returns(navs({"A": 0.10}, months=120, wobble=0.06))
    short = simulate.run([], 100000.0, r, {"A": 1.0}, 1, paths=2000)["final"]
    long = simulate.run([], 100000.0, r, {"A": 1.0}, 10, paths=2000)["final"]
    assert short["p10"] < 100000 < short["p90"]
    assert long["loss_chance"] < short["loss_chance"] and long["equity_dip"] < 0


def test_too_little_shared_history_is_refused():
    with pytest.raises(ValueError, match="share only"):
        simulate.joint_returns(navs({"A": 0.1}, months=20))


def test_the_three_plans_scale_equity_around_the_planners_own_rule():
    from stock_research.advisor import Profile, plan_mixes, equity_share
    p = Profile(1_000_000, 5, "growth", "medium")
    m = plan_mixes(p)
    assert m["balanced"] == equity_share(p) and m["safe"] < m["balanced"] < m["growth"] <= 0.9
    assert plan_mixes(Profile(1_000_000, 2, "growth", "high")) == {"safe": 0.0, "balanced": 0.0, "growth": 0.0}     # no equity under 3 years
    assert plan_mixes(Profile(1_000_000, 10, "income", "high"))["growth"] <= 0.35


def test_three_plans_name_their_funds_and_more_equity_means_a_wider_range():
    from stock_research.advisor import Profile, three_plans
    picks = {"Nifty 50 Index": {"code": 1, "name": "Index A", "rank": 1, "score": 90, "sip_xirr": 0.11, "cagr3": 0.12, "cagr5": 0.13, "max_drawdown": -0.3},
             "Flexi Cap": {"code": 2, "name": "Flexi B", "rank": 1, "score": 88, "sip_xirr": 0.14, "cagr3": 0.15, "cagr5": 0.16, "max_drawdown": -0.32},
             "Mid Cap": {"code": 3, "name": "Mid C", "rank": 1, "score": 85, "sip_xirr": 0.18, "cagr3": 0.2, "cagr5": 0.21, "max_drawdown": -0.4}}
    series = navs({"1": 0.11, "2": 0.13, "3": 0.16}, months=120, wobble=0.05)
    r = three_plans(Profile(1_000_000, 7, "growth", "medium"), top_fn=picks.get, nav_fn=lambda code, cat: series[str(code)], paths=1000)
    safe, bal, growth = r["plans"]
    assert [f["name"] for f in growth["funds"]] == ["Flexi B", "Mid C", "Index A"]
    assert sum(f["amount"] for f in bal["funds"]) == pytest.approx(bal["equity"], abs=100)
    spread = [pl["sim"]["final"]["p90"] - pl["sim"]["final"]["p10"] for pl in r["plans"]]
    assert spread[0] < spread[1] < spread[2]
    notes = " ".join(r["subject"]["notes"])
    assert "Growth plan, equity: ₹" in notes and "Mid C (#1 in Mid Cap" in notes and "chance of ending below" in notes
