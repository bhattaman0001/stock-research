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
    capital = price[scores.index[0]] * 0.5                           # can't buy even one share of the top pick
    out = dg.picks(capital, frames)
    assert out["n"] > 0 and out["affordable"] and out["skipped"]
    per = capital / out["n"]
    assert all(r["price"] <= per for r in out["rows"]) and scores.index[0] in out["skipped"]
    assert [r["symbol"] for r in out["rows"]] == [s for s in scores.index if s not in out["skipped"]][: out["n"]]
    assert "Not the tested portfolio" in out["note"] and scores.index[0] in out["note"]


def test_when_the_tested_portfolio_fits_nothing_is_skipped():
    out = dg.picks(10_000_000.0, _frames())
    assert out["n"] == 30 and not out["affordable"] and out["skipped"] == []
