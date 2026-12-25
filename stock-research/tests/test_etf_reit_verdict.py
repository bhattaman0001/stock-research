import pytest

from stock_research import allocation, verdict

UNIVERSE = [i / 100 for i in range(-50, 50)]


def etf(name, kind="etf", turnover=50e7, ret6=0.05):
    return {"name": name, "kind": kind, "turnover": turnover, "return_6m": ret6}


@pytest.mark.parametrize("name, kind, call, hold, pct", [
    ("Nippon India ETF Nifty 50 BeES", "etf", "Invest", "5+ years", 0.25),
    ("Nippon India ETF Gold BeES", "etf", "Invest", "3+ years", 0.10),
    ("ICICI Prudential Silver ETF", "etf", "Invest small", "3+ years", 0.05),
    ("Bharat Bond ETF April 2030", "bond_fund", "Invest", "to maturity, or 1-3 years", 0.20),
    ("Motilal Oswal Nasdaq 100 ETF", "etf", "Invest small", "5+ years", 0.05),
    ("Nippon India ETF Nifty IT", "etf", "Wait", "", 0.0)])
def test_an_etf_is_judged_by_what_it_holds(name, kind, call, hold, pct):
    v = verdict.etf_decide(etf(name, kind), UNIVERSE)
    assert (v["call"], v["hold"]) == (call, hold)
    assert allocation.size_etf(name, v, {"investable": 1_000_000.0, "slab": 30.0}, holdings_fn=lambda: [])["pct"] == pct


def test_a_sector_etf_is_a_6_month_buy_only_when_it_is_running_strong():
    v = verdict.etf_decide(etf("Nippon India ETF Nifty IT", ret6=0.45), UNIVERSE)
    assert v["call"] == "Invest small" and v["hold"] == "6 months" and any("80%" in r for r in v["reasons"])


def test_an_etf_that_hardly_trades_is_not_bought():
    v = verdict.etf_decide(etf("Some Nifty 50 ETF", turnover=0.4e7), UNIVERSE)
    assert v["call"] == "Don't invest" and any("₹0.4 crore" in r for r in v["reasons"])


def reit(yield_=0.085, payout=0.8, debt=0.3, score=70):
    return {"name": "Embassy Office Parks REIT", "kind": "reit", "quality": {"score": score},
            "metrics": {"distribution_yield": yield_, "distribution_payout_of_ocf": payout, "fcf_distribution_coverage": 0.37,
                         "net_debt_to_assets": debt}}


@pytest.mark.parametrize("kw, call", [(dict(), "Invest"), (dict(score=55), "Invest small"), (dict(yield_=0.06), "Wait"),
                                      (dict(payout=1.2), "Don't invest"), (dict(debt=0.55), "Don't invest")])
def test_a_reit_is_judged_on_its_payout_cash_and_debt(kw, call):
    v = verdict.reit_decide(reit(**kw), gsec=0.0725)
    assert v["call"] == call
    if call == "Invest":
        assert v["hold"] == "5+ years" and allocation.size_etf("Embassy", v, {"investable": 1_000_000.0, "slab": 30.0}, kind="reit",
                                                                holdings_fn=lambda: [])["pct"] == 0.10
