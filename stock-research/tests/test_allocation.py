import pytest

from stock_research import allocation

PROFILE = {"investable": 800_000.0, "slab": 30.0}


def held(*items):
    """[(symbol, sector, value)] as the holdings the sizing rule sees."""
    return lambda: [{"symbol": s, "sector": sec, "value": v} for s, sec, v in items]


@pytest.mark.parametrize("short, long, pct", [("Invest", "Invest", 0.08), ("Wait", "Invest", 0.05), ("Invest", "Wait", 0.05),
                                              ("Don't invest", "Invest small", 0.025), ("Wait", "Wait", 0.0), ("Invest", "Don't invest", 0.0)])
def test_a_share_gets_a_share_of_your_money_by_how_strong_its_calls_are(short, long, pct):
    s = allocation.size_share("TCS", "Technology", short, long, PROFILE, holdings_fn=held())
    assert s["pct"] == pct and s["amount"] == round(800_000 * pct)


def test_what_you_already_hold_counts_against_the_limit():
    s = allocation.size_share("TCS", "Technology", "Invest", "Invest", PROFILE, holdings_fn=held(("TCS", "Technology", 50_000)))
    assert s["amount"] == 64_000 - 50_000 and any("already hold ₹50,000" in r for r in s["reasons"])


def test_one_industry_is_kept_under_a_quarter_of_your_money():
    s = allocation.size_share("TCS", "Technology", "Invest", "Invest", PROFILE,
                              holdings_fn=held(("INFY", "Technology", 120_000), ("WIPRO", "Technology", 70_000)))
    assert s["amount"] == 200_000 - 190_000 and any("25%" in r and "Technology" in r for r in s["reasons"])


@pytest.mark.parametrize("call, rating, pct", [("Buy", "AAA", 0.20), ("Buy", "AA+", 0.10), ("Buy a small part", "A+", 0.025),
                                               ("Do not buy", "BBB", 0.0), ("Not enough to judge", None, 0.0)])
def test_a_bond_gets_a_share_by_its_rating(call, rating, pct):
    assert allocation.size_bond("NAVI", call, rating, PROFILE, holdings_fn=held())["pct"] == pct


def test_without_your_investable_money_it_gives_the_share_only_and_asks_for_it():
    s = allocation.size_share("TCS", "Technology", "Invest", "Invest", {"investable": None, "slab": 30.0}, holdings_fn=held())
    assert s["amount"] is None and s["pct"] == 0.08 and "set your investable money" in s["line"]


def test_the_profile_is_kept(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    assert allocation.profile() == {"investable": None, "slab": 30.0, "split": allocation.DEFAULT_SPLIT, "share_pct": allocation.SHARE_PCT}
    allocation.save_profile(500_000, 20.0)
    assert allocation.profile() == {"investable": 500_000.0, "slab": 20.0, "split": allocation.DEFAULT_SPLIT, "share_pct": allocation.SHARE_PCT}


def test_the_line_shown_says_the_amount_and_the_share():
    s = allocation.size_share("TCS", "Technology", "Wait", "Invest", PROFILE, holdings_fn=held())
    assert s["line"] == "Put in up to ₹40,000 (5% of your ₹8,00,000)"
    assert allocation.size_share("TCS", "Technology", "Wait", "Wait", PROFILE, holdings_fn=held())["line"] == "Put in nothing for now"


def test_a_limit_smaller_than_one_share_says_you_cannot_buy_it():
    size = {"pct": 0.025, "amount": 375, "reasons": ["Long run says Invest small: up to 2.5% of your money."],
            "line": "Put in up to ₹375 (2.5% of your ₹15,000)"}
    out = allocation.in_shares(size, 464.0)
    assert out["shares"] == 0 and out["amount"] == 0
    assert out["line"] == "Buy 0 shares: one share costs more than your limit of ₹375 (2.5% of your ₹15,000)"


def test_a_limit_is_turned_into_whole_shares():
    size = {"pct": 0.08, "amount": 1200, "reasons": [], "line": "Put in up to ₹1,200 (8% of your ₹15,000)"}
    out = allocation.in_shares(size, 464.0)
    assert out["shares"] == 2 and out["amount"] == 928
    assert out["line"] == "Buy up to 2 shares · your limit is ₹1,200 (8% of your ₹15,000)"
    one = allocation.in_shares({**size, "amount": 1200}, 779.0)
    assert one["line"] == "Buy up to 1 share · your limit is ₹1,200 (8% of your ₹15,000)"


def test_one_share_just_over_the_limit_is_allowed_and_said_so():
    size = {"pct": 0.025, "amount": 90, "reasons": [], "line": "Put in up to ₹90 (2.5% of your ₹3,600 for shares)"}
    out = allocation.in_shares(size, 92.0)
    assert out["shares"] == 1 and out["amount"] == 92
    assert out["line"] == "Buy 1 share · a little over your limit of ₹90 (2.5% of your ₹3,600 for shares)"
    assert allocation.in_shares({**size, "amount": None, "line": "x"}, 464.0)["line"] == "x"      # no money set: unchanged


def test_each_type_takes_only_from_its_own_pot(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    allocation.save_profile(100_000, 30.0)
    prof = allocation.profile()
    assert sum(prof["split"].values()) == pytest.approx(1.0) and prof["split"]["share"] == 0.35       # defaults until you change them
    allocation.save_split({"share": 40, "fund": 30, "bond": 20, "etf": 5, "reit": 5, "scheme": 0})
    prof = allocation.profile()
    assert allocation.pot(prof, "share") == 40_000 and allocation.pot(prof, "scheme") == 0
    out = allocation.size_share("ABC", "Tech", "Invest", "Invest", prof, holdings_fn=lambda: [])
    assert out["amount"] == 3_200 and out["line"] == "Put in up to ₹3,200 (8% of your ₹40,000 for shares)"
    bond = allocation.size_bond("Some Finance", "Buy", "AAA", prof, holdings_fn=lambda: [])
    assert bond["amount"] == 4_000                                   # 20% of the ₹20,000 bond pot, not of all ₹1 lakh


def test_a_split_must_add_up_to_100():
    with pytest.raises(ValueError, match="add up to 100"):
        allocation.save_split({"share": 50, "fund": 30, "bond": 10, "etf": 5, "reit": 0, "scheme": 0})


def test_money_is_entered_in_rupees_for_each_type(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    allocation.save_amounts({"share": 6000, "fund": 5000, "bond": 0, "etf": 4000, "reit": 0, "scheme": 0}, slab=20.0)
    prof = allocation.profile()
    assert prof["investable"] == 15_000 and prof["slab"] == 20.0
    assert allocation.pot(prof, "share") == 6000 and allocation.pot(prof, "etf") == 4000 and allocation.pot(prof, "bond") == 0
    with pytest.raises(ValueError, match="at least one"):
        allocation.save_amounts({t: 0 for t in allocation.TYPES}, slab=20.0)


def test_a_type_set_to_zero_says_you_chose_to_put_nothing_there(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    allocation.save_amounts({"share": 10000, "fund": 5000, "bond": 0, "etf": 0, "reit": 0, "scheme": 0}, slab=20.0)
    prof = allocation.profile()
    out = allocation.size_bond("Some Finance", "Buy", "AAA", prof, holdings_fn=lambda: [])
    assert out["amount"] == 0 and out["line"] == "Put in nothing: you set ₹0 for bonds under My money"
    etf = allocation.size_etf("NIFTYBEES", {"call": "Invest", "type": "broad"}, prof, holdings_fn=lambda: [])
    assert etf["line"] == "Put in nothing: you set ₹0 for ETFs under My money"
    assert allocation.size_share("ABC", "Tech", "Invest", "Invest", prof, holdings_fn=lambda: [])["amount"] == 800


def test_you_can_set_your_own_share_limits(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    assert allocation.profile()["share_pct"] == allocation.SHARE_PCT                     # 8 / 5 / 2.5 until you change them
    allocation.save_amounts({"share": 10000, "fund": 0, "bond": 0, "etf": 0, "reit": 0, "scheme": 0}, slab=20.0)
    allocation.save_share_limits({"both": 20, "one": 15, "small": 10})
    prof = allocation.profile()
    out = allocation.size_share("ABC", "Tech", "Wait", "Invest small", prof, holdings_fn=lambda: [])
    assert out["amount"] == 1000 and out["line"] == "Put in up to ₹1,000 (10% of your ₹10,000 for shares)"
    with pytest.raises(ValueError, match="between 1 and 100"):
        allocation.save_share_limits({"both": 0, "one": 15, "small": 10})
