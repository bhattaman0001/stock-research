"""Door 3, "Grow long-term": today's momentum picks for your money (Plan 22). Frames come from test_tested._trend; the
record copies momentum_backtest's real keys."""

import math

import numpy as np
import pandas as pd
import pytest

from stock_research import door_grow as dg, tested
from tests.test_tested import _trend


def _frames(n=40, end="2027-01-01"):
    out = {}
    for i in range(n):
        f = _trend(0.0004 + i * 0.00005, 0.01, seed=i, end=end)
        out[f"S{i:02d}"] = f / f["close"].iat[-1] * (100 + i * 100)  # today's prices from ₹100 to ₹4,000, whatever the trend
    return out


@pytest.fixture(autouse=True)
def fresh():
    tested._RANKS.clear()


def test_today_scores_is_shared_with_momentum_rank(monkeypatch):
    calls = []
    real = tested.momentum_scores
    monkeypatch.setattr(tested, "momentum_scores", lambda f, a: calls.append(1) or real(f, a))
    frames = _frames(10)
    tested.today_scores(frames)
    tested.momentum_rank("S01", frames=frames)
    assert len(calls) == 1


def test_top_n_is_the_largest_count_the_money_can_buy():
    frames = _frames()
    out = dg.picks(100_000.0, frames)
    n = out["n"]
    assert 0 < n <= 30 and all(r["price"] <= 100_000.0 / n for r in out["rows"])
    if n < 30:
        scores, _ = tested.today_scores(frames)
        top = [float(frames[s]["close"].iat[-1]) for s in list(scores.index)[: n + 1]]
        assert max(top) > 100_000.0 / (n + 1)


def test_each_pick_has_rank_returns_price_qty_amount():
    frames = _frames()
    out = dg.picks(500_000.0, frames)
    r = out["rows"][0]
    c = frames[r["symbol"]]["close"]
    assert r["rank"] == 1 and r["qty"] == math.floor(out["per_share"] / r["price"])
    assert r["ret6"] == pytest.approx(c.iat[-1] / c.iat[-1 - 126] - 1) and r["ret12"] == pytest.approx(c.iat[-1] / c.iat[-1 - 252] - 1)
    assert r["amount"] == pytest.approx(r["qty"] * r["price"])


def test_too_little_money_gives_no_picks_and_says_so():
    frames = _frames()
    scores, _ = tested.today_scores(frames)
    cheapest = min(float(frames[s]["close"].iat[-1]) for s in scores.index[:30])
    out = dg.picks(cheapest * 0.5, frames)                        # not even one share of the cheapest of the 30
    assert out["n"] == 0 and out["rows"] == [] and "costs more than" in out["note"]


def test_fewer_than_10_shares_warns_about_spread():
    frames = _frames()
    out = dg.picks(30_000.0, frames)
    if 0 < out["n"] < 10:
        assert "less spread out than the tested 30" in out["note"]


def test_next_swap_and_cutoff():
    assert dg.next_swap(pd.Timestamp("2027-01-01")) == (pd.Timestamp("2027-06-30"), pd.Timestamp("2027-06-01"))
    assert dg.next_swap(pd.Timestamp("2027-06-30")) == (pd.Timestamp("2027-12-31"), pd.Timestamp("2027-12-01"))


def _period(cagr, nifty, unreliable):
    return {"ret": 0.5, "nifty": 0.4, "cagr": cagr, "nifty_cagr": nifty, "worst": -0.3, "unreliable": unreliable}


REC = {"momentum_pit": {"periods": {"2016–2022": _period(0.215, 0.124, True), "2023–today": _period(0.093, 0.087, False)},
                        "passed": True, "holdings": 30, "value": 2_000_000.0, "coverage": []},
       "momentum": {"periods": {"2016–2022": _period(0.321, 0.124, False), "2023–today": _period(0.203, 0.087, False)},
                    "passed": True, "holdings": 30, "value": 3_000_000.0, "coverage": []}}


def test_verdict_line_prefers_members_of_each_date_and_flags_uncertain():
    line = dg.verdict_line(REC)
    assert "21.5% a year vs the Nifty's 12.4%" in line and "uncertain" in line and "9.3% a year vs the Nifty's 8.7%" in line
    assert "32.1%" not in line                                        # the biased run is not used when the fair one exists


def test_verdict_line_falls_back_and_handles_no_record():
    assert "32.1% a year" in dg.verdict_line({"momentum": REC["momentum"]})
    assert dg.verdict_line({}) == "Not tested yet."


def test_verdict_line_with_no_numbers_says_not_tested():
    empty = {"periods": {"2016–2022": _period(None, None, False), "2023–today": _period(None, None, False)}, "passed": False}
    assert dg.verdict_line({"momentum_pit": empty}) == "Not tested yet."


def test_next_swap_steps_back_over_a_holiday(monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "MARKET_HOLIDAYS", set(config.MARKET_HOLIDAYS) | {"2027-06-30"})
    assert dg.next_swap(pd.Timestamp("2027-01-01"))[0] == pd.Timestamp("2027-06-29")


# ---- affordable version for small amounts (user's choice)

def test_small_money_skips_unaffordable_picks_and_says_so():
    frames = _frames()
    scores, _ = tested.today_scores(frames)
    price = {s: float(frames[s]["close"].iat[-1]) for s in scores.index}
    capital = 50_000.0                                                  # above the planner: the equal-slice rule, skipping
    out = dg.picks(capital, frames)
    assert out["n"] > 0 and out["affordable"] and out["skipped"]
    per = capital / out["n"]
    assert all(r["price"] <= per for r in out["rows"]) and scores.index[0] in out["skipped"]
    assert [r["symbol"] for r in out["rows"]] == [s for s in scores.index if s not in out["skipped"]][: out["n"]]
    assert "Not the tested portfolio" in out["note"] and scores.index[0] in out["note"]


def test_when_the_tested_portfolio_fits_nothing_is_skipped():
    out = dg.picks(10_000_000.0, _frames())
    assert out["n"] == 30 and not out["affordable"] and out["skipped"] == []


# ---- the small-amount planner (Plan 24): prices copy today's real ones

REAL = [("DIVISLAB", 13085.0, 1), ("LAURUSLABS", 2708.0, 2), ("GLENMARK", 3368.9, 3), ("LENSKART", 728.0, 4),
        ("MCX", 4025.0, 5), ("ETERNAL", 417.0, 6), ("AUROPHARMA", 1905.9, 7), ("NYKAA", 387.4, 8), ("KALYANKJIL", 697.0, 9),
        ("MOTILALOFS", 1389.0, 10), ("BOSCHLTD", 2880.0, 11), ("COFORGE", 2277.0, 12), ("MEESHO", 288.4, 13),
        ("KOTAKBANK", 518.05, 14), ("ZYDUSLIFE", 1303.9, 15), ("APOLLOHOSP", 7100.0, 16), ("INDHOTEL", 909.25, 17),
        ("TECHM", 917.2, 18), ("TORNTPHARM", 3500.0, 19), ("PNB", 141.31, 20), ("GROWW", 248.4, 21), ("EICHERMOT", 7000.0, 22),
        ("ICICIBANK", 1628.9, 23), ("MARICO", 948.0, 24), ("SOLARINDS", 14000.0, 25), ("SUNPHARMA", 2142.9, 26),
        ("PAYTM", 1707.2, 27), ("PHOENIXLTD", 2396.9, 28), ("BEL", 420.0, 29), ("HAL", 4300.0, 30)]


def test_nothing_fits_below_the_cheapest_price():
    for cash in (10.0, 141.0):
        out = dg.plan_small(cash, REAL)
        assert out["rows"] == [] and "PNB at ₹141.31" in out["note"]


def test_exact_price_buys_one_with_nothing_left():
    out = dg.plan_small(141.31, REAL)
    assert [(r["symbol"], r["qty"]) for r in out["rows"]] == [("PNB", 1)] and out["left"] == pytest.approx(0.0)


def test_more_different_shares_beat_more_of_one():
    top = [("LENSKART", 728.0, 4), ("ETERNAL", 417.0, 6), ("NYKAA", 387.4, 8), ("PNB", 141.31, 20)]
    out = dg.plan_small(1000.0, top)
    assert len(out["rows"]) == 3 and all(r["qty"] >= 1 for r in out["rows"])


def test_even_enough_then_higher_ranks():
    top = [("A", 300.0, 1), ("B", 300.0, 2), ("C", 300.0, 3), ("D", 300.0, 4)]
    out = dg.plan_small(900.0, top)
    assert [r["symbol"] for r in out["rows"]] == ["A", "B", "C"] and out["even_enough"]


def test_no_share_holds_most_of_the_money():
    out = dg.plan_small(5000.0, REAL)                              # more shares first: 10 different shares at ₹5,000
    assert len(out["rows"]) >= 8 and "LAURUSLABS" not in {r["symbol"] for r in out["rows"]}
    assert max(r["amount"] for r in out["rows"]) < 0.5 * out["used"]


def test_never_spends_more_than_capital():
    for cash in range(10, 20_001, 500):
        out = dg.plan_small(float(cash), REAL)
        assert out["used"] <= cash + 1e-6 and out["used"] == pytest.approx(sum(r["amount"] for r in out["rows"]))


def test_sell_cost_includes_the_dp_fee_per_name():
    from stock_research import config
    out = dg.plan_small(1000.0, REAL)
    n = len(out["rows"])
    assert out["sell_cost"] >= n * config.DP_FEE and out["sell_cost_pct"] == pytest.approx(out["sell_cost"] / out["used"])


def test_fast_enough():
    import time
    worst = 0.0
    for cash in range(500, 20_001, 500):
        t = time.time()
        dg.plan_small(float(cash), REAL)
        worst = max(worst, time.time() - t)
    assert worst < 1.0


def test_above_planner_max_is_unchanged():
    frames = _frames()
    out = dg.picks(20_001.0, frames)
    assert out["planner"] is False
    out2 = dg.picks(1_000.0, frames)
    assert out2["planner"] is True


def _brute(capital, top):
    """Every combination of distinct names with 1-3 shares each: the planner's ordering, exhaustively (small amounts only)."""
    import itertools
    best = None
    names = [t for t in top if t[1] <= capital]
    for k in range(len(names), 0, -1):
        for combo in itertools.combinations(names, k):
            for qty in itertools.product((1, 2, 3), repeat=k):
                amounts = [q * p for q, (_, p, _) in zip(qty, combo)]
                used = sum(amounts)
                if used > capital:
                    continue
                avg = used / k
                even = all(0.5 * avg <= a <= 1.5 * avg for a in amounts)
                key = (-k, not even, sum(r for _, _, r in combo), capital - used, max(amounts) / min(amounts))
                if best is None or key < best[0]:
                    best = (key, {s for s, _, _ in combo})
        if best:
            return best
    return best


@pytest.mark.parametrize("cash", [150, 300, 450, 700, 1000, 1300, 1700, 2100, 2500])
def test_the_search_matches_brute_force_on_small_amounts(cash):
    small = [t for t in REAL if t[1] < 800]                        # 9 names: the brute force stays quick and exact
    key, names = _brute(float(cash), small)
    out = dg.plan_small(float(cash), small)
    got = {r["symbol"] for r in out["rows"]}
    assert len(got) == -key[0] and out["even_enough"] == (not key[1])
    assert sum(r["rank"] for r in out["rows"]) == key[2]


# ---- review fixes (Plan 24)

@pytest.mark.parametrize("prices, capital", [((80.2, 350.3, 907.9, 813.7), 2921.0), ((945.5, 377.1, 393.5), 2480.0)])
def test_fit_finds_an_even_split_when_one_exists(prices, capital):
    names = [(f"S{i}", p, i + 1) for i, p in enumerate(prices)]
    qty = dg._fit(names, capital)
    amounts = [q * p for q, p in zip(qty, prices)]
    assert sum(amounts) <= capital and dg._even(amounts)


def test_fit_never_misses_an_even_split_on_random_small_sets():
    import itertools
    import random
    rng = random.Random(7)
    for _ in range(400):
        k = rng.randint(2, 4)
        prices = [round(rng.uniform(50, 1000), 1) for _ in range(k)]
        capital = round(rng.uniform(sum(prices), sum(prices) * 4), 0)
        names = [(f"S{i}", p, i + 1) for i, p in enumerate(prices)]
        exists = any(sum(q * p for q, p in zip(qs, prices)) <= capital and dg._even([q * p for q, p in zip(qs, prices)])
                     for qs in itertools.product(range(1, 13), repeat=k))
        qty = dg._fit(names, capital)
        if exists:
            assert qty and dg._even([q * p for q, p in zip(qty, prices)]), (prices, capital)
