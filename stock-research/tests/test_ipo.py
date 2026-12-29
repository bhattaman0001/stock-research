from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import ipo


def test_the_issue_size_sentence_gives_fresh_money_and_owners_selling():
    s = ipo.split("Initial Public offer comprising of Fresh issue aggregating up to Rs. 3,000.00 million and Offer for Sale of up to "
                  "12,736,000 Equity shares", 106.0)
    assert s["fresh"] == 3e9 and s["ofs"] == pytest.approx(12_736_000 * 106) and s["ofs_share"] == pytest.approx(0.3103, abs=1e-3)
    assert ipo.split("Fresh issue aggregating up to Rs. 500 million", 108)["ofs_share"] == 0.0            # all fresh money
    assert ipo.split("no figures here", 108)["ofs_share"] is None


def test_subscription_by_investor_type():
    bids = [{"srNo": "1", "noOfTime": "2.04"}, {"srNo": "1(a)", "noOfTime": ""}, {"srNo": "2", "noOfTime": "13.7"},
            {"srNo": "3", "noOfTime": "3.5"}, {"srNo": None, "noOfTime": "5.3"}]
    assert ipo.subscription(bids) == {"qib": 2.04, "nii": 13.7, "retail": 3.5, "total": 5.3}


def test_returns_after_listing_against_nifty():
    idx = pd.bdate_range("2025-01-01", periods=300)
    px = pd.DataFrame({"open": 120.0, "close": np.linspace(110, 160, 300)}, index=idx)
    nifty = pd.Series(np.linspace(100, 110, 300), index=idx)
    r = ipo.returns_after("ABC", "2025-01-01", 100.0, prices_fn=lambda s: px, nifty=nifty)
    assert r["list_open"] == pytest.approx(0.20) and r["list_close"] == pytest.approx(0.10)
    assert r["r_1y"] == pytest.approx(px["close"].iloc[252] / 110 - 1) and r["n_1y"] == pytest.approx(nifty.iloc[252] / 100 - 1)
    zero = px.copy(); zero.iloc[0, 0] = 0.0
    assert ipo.returns_after("ABC", "2025-01-01", 100.0, prices_fn=lambda s: zero)["list_open"] is None   # Yahoo's 0 open is ignored


def history(n=60, seed=0):
    """Fake past IPOs: the more institutions subscribe, the better the listing; all trail Nifty a little in the year after."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        qib = float(rng.choice([0.5, 3, 10, 40, 120]))
        gain = {0.5: -0.05, 3: 0.02, 10: 0.08, 40: 0.20, 120: 0.45}[qib] + rng.normal(0, 0.04)
        rows.append({"symbol": f"S{i}", "qib": qib, "total": qib, "list_open": gain, "list_close": gain,
                     "r_1m": 0.0, "n_1m": 0.01, "r_6m": -0.02, "n_6m": 0.04, "r_1y": -0.05, "n_1y": 0.08})
    return rows


def test_the_evidence_groups_past_ipos_by_institutional_demand():
    ev = ipo.evidence(history())
    t = ev["tiers"]
    assert t["75x or more"]["listing"]["median"] > t["20-75x"]["listing"]["median"] > t["under 1x"]["listing"]["median"]
    assert ev["rank_corr"] > 0.8 and t["75x or more"]["1y_vs_nifty"]["median"] == pytest.approx(-0.13)


def detail(qib, start="2026-12-22", end="2026-12-24", ofs=0.3):
    return {"symbol": "NEW", "company": "New Ltd", "start": start, "end": end, "low": 100, "high": 106, "lot": 141,
            "sub": {"qib": qib, "nii": None, "retail": None, "total": qib}, "ofs_share": ofs, "listing_date": None}


def test_the_call_follows_the_evidence_and_the_red_flags():
    ev = ipo.evidence(history(200))
    hot = ipo.verdict(detail(150), ev, today=date(2026, 12, 24))
    assert hot["call"] == "Apply (for the listing)" and hot["final"] and hot["tier"] == "75x or more"
    assert hot["plan"][0].startswith("Sell on the listing day")                      # these IPOs trailed Nifty the year after
    assert [x["date"] for x in hot["dates"]][:2] == ["2027-01-27", "2027-03-28"]      # 30 and 90 days from allotment (Mon 28 Dec)
    cold = ipo.verdict(detail(0.5), ev, today=date(2026, 12, 24))
    assert cold["call"] == "Skip"
    sold_out = ipo.verdict(detail(150, ofs=0.9), ev, today=date(2026, 12, 24))
    assert sold_out["call"].startswith("Optional") and any("owners selling" in f for f in sold_out["flags"])
    early = ipo.verdict(detail(150), ev, today=date(2026, 12, 22))
    assert early["call"] == "Too early to call" and "leans 'apply'" in early["why"] and "2026-12-24" in early["why"]
    not_open = ipo.verdict(detail(0.0, start="2026-12-28", end="2026-12-30"), ev, today=date(2026, 12, 23))
    assert not_open["call"] == "Wait for the subscription figures"                   # 0x before opening is not 'no demand'


def test_the_history_build_saves_each_ipo_and_skips_those_it_has(monkeypatch):
    past = [{"symbol": "AAA", "company": "A", "listing_date": "2025-01-01", "issue_price": 100.0, "issue_type": "Fresh Issue"},
            {"symbol": "BBB", "company": "B", "listing_date": "2025-02-03", "issue_price": 50.0, "issue_type": "Offer for Sale"}]
    monkeypatch.setattr(ipo, "past_list", lambda get=None: past)
    monkeypatch.setattr(ipo, "detail", lambda s, series="EQ", get=None: {"sub": {"qib": 10.0, "nii": 5.0, "retail": 2.0, "total": 6.0},
                                                                         "ofs_share": 0.5, "industry": "x"})
    idx = pd.bdate_range("2025-01-01", periods=300)
    px = pd.DataFrame({"open": 110.0, "close": 105.0}, index=idx)
    assert ipo.build_history(prices_fn=lambda s: px, workers=1) == 2
    rows = {r["symbol"]: r for r in ipo.history_rows()}
    assert rows["AAA"]["qib"] == 10.0 and rows["AAA"]["list_close"] == pytest.approx(0.05)
    assert ipo.build_history(prices_fn=lambda s: px, workers=1, refresh_days=10_000) == 0           # already there


def test_closed_issues_are_found_with_their_t_plus_3_dates_and_a_listing_plan():
    past = [{"symbol": "AAA", "company": "A Ltd", "securityType": "Equity", "listingDate": "-", "ipoStartDate": "18-DEC-2026",
             "ipoEndDate": "22-DEC-2026", "priceRange": "Rs.512 to Rs.539", "issueType": "Fresh Issue"},
            {"symbol": "OLD", "company": "Old Ltd", "securityType": "Equity", "listingDate": "-", "ipoEndDate": "21-SEP-2026", "priceRange": "Rs.1 to Rs.2"},
            {"symbol": "LST", "company": "Listed Ltd", "securityType": "Equity", "listingDate": "20-DEC-2026", "ipoEndDate": "15-DEC-2026", "priceRange": "x"}]
    rows = ipo.closed(get=lambda url: __import__("json").dumps(past).encode(), today=date(2026, 12, 23))
    assert [r["symbol"] for r in rows] == ["AAA"]                                     # not the stale one, not the listed one
    assert (rows[0]["allotment"], rows[0]["credit"], rows[0]["listing"]) == ("2026-12-23", "2026-12-24", "2026-12-28")   # 25 Dec holiday + weekend
    ev = ipo.evidence(history(200))
    d = detail(150, start="2026-12-18", end="2026-12-22")
    v = ipo.verdict(d, ev, today=date(2026, 12, 23))
    assert v["call"] == "Apply (for the listing)" and v["listing_plan"][0].startswith("Expected open: past IPOs like this opened a median")
    assert v["dates"][0]["date"] == "2027-01-22"                                       # 30 days after allotment (Wed 23 Dec)


def test_t_plus_dates_skip_weekends_both_ways():
    from stock_research import ipo
    assert ipo.key_dates("2026-12-04") == {"allotment": "2026-12-07", "credit": "2026-12-08", "listing": "2026-12-09"}
    assert ipo.allotment_date({"listing_date": "2026-12-07"}) == "2026-12-03"
