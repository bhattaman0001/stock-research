"""Tested strategies: RSI(2) pullback (Connors) and Nifty200 Momentum 30 rules, copied exactly and tested once."""

import numpy as np
import pandas as pd
import pytest

from stock_research import paper, tested

RISE = [100 + i * 0.5 for i in range(220)]                     # a long rise: the close stays above its 200-day average


def _prices(closes, end="2026-12-30"):
    idx = pd.bdate_range(end=end, periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6}, index=idx)


# ---- RSI(2)

def test_rsi2_fires_only_above_the_200_day_average_after_a_sharp_fall():
    assert tested.rsi2_signals(_prices(RISE + [206, 203, 195])).iloc[-1]            # RSI(2) 1.2, above the average
    assert not tested.rsi2_signals(_prices(RISE + [206, 203])).iloc[-1]             # RSI(2) exactly 5: not below 5
    down = _prices([300 - i * 0.5 for i in range(220)] + [186, 183, 175])          # same fall, below the 200-day average
    assert not tested.rsi2_signals(down).iloc[-1]


def test_rsi2_needs_200_days():
    assert not tested.rsi2_signals(_prices([100, 99, 98] * 30)).any()


def test_rsi2_buys_at_the_signal_close_and_sells_at_the_first_close_above_the_5_day_average():
    [t] = tested.rsi2_trades(_prices(RISE + [206, 203, 195, 197, 210]))
    assert t["entry"] == pytest.approx(195 * (1 + paper.SLIPPAGE))
    assert t["exit"] == pytest.approx(210 * (1 - paper.SLIPPAGE)) and t["days"] == 2      # 197 is still below its average
    assert t["worst"] == pytest.approx(195 / t["entry"] - 1) and t["worst"] <= 0
    assert t["ret"] < 210 / 195 - 1                                                 # costs and slippage taken off


def test_rsi2_trade_still_open_is_left_out():
    assert tested.rsi2_trades(_prices(RISE + [206, 203, 195, 190])) == []


def test_rsi2_one_trade_at_a_time_per_share():
    [t] = tested.rsi2_trades(_prices(RISE + [206, 203, 195, 190, 185, 230]))        # 190 and 185 fire again while held
    assert t["entry"] == pytest.approx(195 * (1 + paper.SLIPPAGE)) and t["worst"] < -0.05


def test_rsi2_share_dearer_than_a_tenth_of_the_account_is_skipped():
    assert tested.rsi2_trades(_prices([x * 200 for x in RISE + [206, 203, 195, 197, 210]]), capital=100_000) == []


# ---- momentum

def _trend(drift, vol, seed=0, start="2018-01-01", end="2026-12-30"):
    idx = pd.bdate_range(start, end)
    r = np.random.default_rng(seed).normal(drift, vol, len(idx))
    c = pd.Series(100 * np.exp(np.cumsum(r)), index=idx)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6}, index=idx)


def test_momentum_prefers_a_steady_riser_over_a_wild_one_with_the_same_drift():
    steady, wild = _trend(0.001, vol=0.002), _trend(0.001, vol=0.03, seed=1)
    s = tested.momentum_scores({"STEADY": steady, "WILD": wild, "FLAT": _trend(0.0, vol=0.01, seed=2)}, steady.index[-1])
    assert s.index[0] == "STEADY" and list(s.index) == list(s.sort_values(ascending=False).index)


def test_momentum_z_scores_are_capped_at_3():
    frames = {f"S{i}": _trend(0.0, vol=0.01, seed=i) for i in range(40)} | {"ROCKET": _trend(0.02, vol=0.01)}
    s = tested.momentum_scores(frames, frames["ROCKET"].index[-1])
    assert s.index[0] == "ROCKET" and s.max() <= tested.MOM_Z_CAP


def test_momentum_uses_only_prices_before_the_day():
    a, b = _trend(0.001, vol=0.01, seed=3), _trend(0.001, vol=0.01, seed=4)
    day = a.index[-1]
    jumped = b.copy()
    jumped.loc[day, "close"] *= 10                                                # the day's own close must not count
    assert tested.momentum_scores({"A": a, "B": b}, day).equals(tested.momentum_scores({"A": a, "B": jumped}, day))


def test_momentum_leaves_out_shares_with_under_a_year_of_prices():
    young = _trend(0.002, vol=0.01).iloc[-100:]
    s = tested.momentum_scores({"OLD": _trend(0.001, vol=0.01), "OLD2": _trend(0.0, vol=0.01, seed=5), "YOUNG": young},
                               young.index[-1])
    assert "YOUNG" not in s.index and len(s) == 2


def test_rebalance_on_the_last_trading_day_of_june_and_december_as_nse_does():
    days = tested.rebalance_days(pd.bdate_range("2019-01-01", "2020-12-31"))
    assert [d.date().isoformat() for d in days] == ["2019-06-28", "2019-12-31", "2020-06-30", "2020-12-31"]


def test_scores_use_prices_up_to_the_end_of_may_or_november():
    assert tested.score_cutoff(pd.Timestamp("2020-06-30")) == pd.Timestamp("2020-06-01")
    assert tested.score_cutoff(pd.Timestamp("2020-12-31")) == pd.Timestamp("2020-12-01")
    fr = {f"S{i}": _trend(0.0, vol=0.01, seed=i, start="2016-12-26") for i in range(40)}
    late = _trend(0.0, vol=0.01, seed=88, start="2016-12-26")
    late.loc["2020-06-02":"2020-06-29", "close"] *= 3                                     # jumps only in June
    plain = {k: v.loc[:"2020-07-15"] for k, v in (fr | {"LATE": _trend(0.0, vol=0.01, seed=88, start="2016-12-26")}).items()}
    jumped = {k: v.loc[:"2020-07-15"] for k, v in (fr | {"LATE": late}).items()}      # up to just after the June rebalance
    a, b = tested.momentum_backtest(plain, plain["S1"]["close"]), tested.momentum_backtest(jumped, jumped["S1"]["close"])
    assert a["held_ever"] == b["held_ever"]                                             # the June jump is after the cut-off


def test_momentum_backtest_holds_30_and_compares_with_the_nifty():
    frames = {f"S{i}": _trend(0.0005 * (i % 7), vol=0.01, seed=i, start="2016-12-26") for i in range(45)}
    nifty = _trend(0.0003, vol=0.008, start="2016-12-26", seed=99)["close"]
    r = tested.momentum_backtest(frames, nifty)
    assert set(r["periods"]) == {"2016–2022", "2023–today"}
    assert r["value"].iloc[0] == pytest.approx(100_000, rel=0.01) and r["holdings"] == tested.MOM_TOP
    assert r["passed"] == all(p["ret"] > p["nifty"] for p in r["periods"].values())
    assert all(p["worst"] <= 0 for p in r["periods"].values())


def test_rebalance_keeps_stayers_and_spends_leavers_money_on_entrants():
    book, cash = tested.rebalance({"A": 10, "B": 10}, 0.0, {"A": 100.0, "B": 100.0, "C": 50.0}, ["A", "C"])
    assert book["A"] == 10 and "B" not in book and 19 <= book["C"] <= 20 and cash >= 0


# ---- the one 10-year run

def test_run_test_saves_both_records_and_reads_them_back():
    frames = {f"S{i}": _trend(0.0005 * (i % 7), vol=0.01, seed=i, start="2016-12-26") for i in range(35)}
    assert tested.record() == {}
    tested.run_test(frames, _trend(0.0003, vol=0.008, start="2016-12-26", seed=99)["close"], pit_frames=frames,
                    members_fn=lambda d: set(frames), official={})
    rec = tested.record()
    assert {"rsi2", "momentum", "momentum_pit"} <= set(rec) and "passed" in rec["rsi2"] and "passed" in rec["momentum"]
    assert set(rec["rsi2"]["periods"]) == {"2016–2022", "2023–today"} and "at" in rec["rsi2"]
    assert rec["momentum"]["value"] and "worst" in rec["rsi2"]


def test_the_old_swing_backtest_does_not_wipe_the_tested_record():
    from stock_research import swing_jobs
    one = {"S0": _trend(0.001, vol=0.01, start="2016-12-26")}
    tested.run_test(one, _trend(0.0003, vol=0.008, start="2016-12-26")["close"], pit_frames=one, members_fn=lambda d: {"S0"},
                    official={})
    with swing_jobs._connect() as conn:
        conn.execute("DELETE FROM swing_stats")
    assert {"rsi2", "momentum", "momentum_pit"} <= set(tested.record())


def test_rsi2_passes_only_with_a_positive_average_trade_beating_the_nifty_in_both_periods():
    good = {"2016–2022": {"mean": 0.004, "nifty_mean": 0.001}, "2023–today": {"mean": 0.003, "nifty_mean": 0.001}}
    assert tested._rsi2_passed({"periods": good})
    assert not tested._rsi2_passed({"periods": good | {"2023–today": {"mean": -0.001, "nifty_mean": -0.002}}})
    assert not tested._rsi2_passed({"periods": good | {"2023–today": {"mean": 0.001, "nifty_mean": 0.002}}})
    assert not tested._rsi2_passed({"periods": good | {"2023–today": {"mean": None, "nifty_mean": None}}})


# ---- the momentum paper portfolio

from datetime import datetime


def _universe(end="2026-12-31"):
    return {f"S{i}": _trend(0.0004 * (i % 9), vol=0.01, seed=i, start="2024-01-01", end=end) for i in range(40)}


def test_momentum_start_buys_the_top_30_equally_and_keeps_the_rest_as_cash():
    frames = _universe()
    tested.momentum_start(frames, datetime(2026, 12, 31, 18, 0))
    st = tested.momentum_status(frames, _trend(0.0003, vol=0.008, start="2024-01-01")["close"])
    assert len(st["holdings"]) == 30 and st["cash"] >= 0             # whole shares only: some cash is left over
    top = set(tested.momentum_scores(frames, pd.Timestamp("2027-01-01")).index[:30])
    assert {h["symbol"] for h in st["holdings"]} == top
    assert st["value"] == pytest.approx(tested.MOM_CAPITAL, rel=0.01) and st["next_rebalance"] == "2027-06-30"
    with pytest.raises(ValueError):
        tested.momentum_start(frames, datetime(2027, 1, 1, 18, 0))


def test_momentum_check_waits_for_june_then_rebalances():
    frames = _universe()
    tested.momentum_start(frames, datetime(2026, 12, 31, 18, 0))
    before = {h["symbol"]: h["qty"] for h in tested.momentum_status(frames, frames["S0"]["close"])["holdings"]}
    later = _universe(end="2027-07-05")
    later["S0"] = _trend(0.0, vol=0.01, seed=0, start="2024-01-01", end="2027-07-05")
    later["S0"].loc["2026-12-31":, "close"] *= np.exp(np.arange(len(later["S0"].loc["2026-12-31":])) * 0.006)   # S0 flies after the start
    assert tested.momentum_check(later, datetime(2027, 6, 29, 18, 0)) == {"rebalanced": None}
    out = tested.momentum_check(later, datetime(2027, 7, 2, 18, 0))
    assert out["rebalanced"] == "2027-06-30"
    after = {h["symbol"]: h["qty"] for h in tested.momentum_status(later, later["S0"]["close"])["holdings"]}
    assert "S0" in after and all(after[s] == q for s, q in before.items() if s in after)       # stayers keep their quantity
    assert tested.momentum_check(later, datetime(2027, 7, 2, 19, 0)) == {"rebalanced": None}  # once per half-year


def test_momentum_status_before_start_is_empty():
    assert tested.momentum_status(_universe(), _trend(0.0003, vol=0.008)["close"]) == {}


def test_rebalance_sells_a_held_share_that_left_the_index_at_its_own_saved_price(monkeypatch):
    from stock_research import market_data
    frames = _universe()
    tested.momentum_start(frames, datetime(2026, 12, 31, 18, 0))
    gone = tested.momentum_status(frames, frames["S0"]["close"])["holdings"][0]["symbol"]
    later = {s: df for s, df in _universe(end="2027-07-05").items() if s != gone}          # it left the Nifty 200
    saved = _universe(end="2027-07-05")[gone]
    monkeypatch.setattr(market_data, "load_prices", lambda s: saved if s == gone else pd.DataFrame())
    assert tested.momentum_check(later, datetime(2027, 7, 2, 18, 0))["rebalanced"] == "2027-06-30"
    st = tested.momentum_status(later, later["S1"]["close"])
    assert gone not in {h["symbol"] for h in st["holdings"]}


def test_momentum_paper_portfolio_starts_with_10_lakh():
    frames = _universe()
    tested.momentum_start(frames, datetime(2026, 12, 30, 18, 0))
    st = tested.momentum_status(frames, frames["S1"]["close"])
    assert tested.MOM_CAPITAL == 1_000_000 and st["value"] == pytest.approx(1_000_000, rel=0.01)


# ---- momentum with the members of each date (Plan 15)

def _pit_frames():
    fr = {f"S{i}": _trend(0.0004 * (i % 9), vol=0.01, seed=i, start="2016-12-26") for i in range(40)}
    fr["STAR"] = _trend(0.004, vol=0.01, seed=77, start="2016-12-26")                   # ranks first every time
    return fr


def test_only_that_dates_members_can_be_bought():
    fr = _pit_frames()
    everyone = set(fr)
    r = tested.momentum_backtest(fr, fr["S1"]["close"], members_on=lambda d: everyone - {"STAR"})
    assert "STAR" not in r["held_ever"]
    assert "STAR" in tested.momentum_backtest(fr, fr["S1"]["close"])["held_ever"]


def test_a_share_that_stops_trading_is_sold_at_its_last_price():
    fr = _pit_frames()
    fr["STAR"] = fr["STAR"].loc[:"2020-03-31"]                                          # delisted at the end of March 2020
    r = tested.momentum_backtest(fr, fr["S1"]["close"])
    sale = next(s for s in r["forced_sales"] if s["symbol"] == "STAR")
    assert sale["day"] > "2020-03-31" and sale["price"] == pytest.approx(float(fr["STAR"]["close"].iat[-1]))


def test_coverage_marks_a_period_unreliable_above_5_percent_missing():
    fr = _pit_frames()
    ghosts = {f"GONE{i}" for i in range(4)}                                             # members Yahoo has no prices for
    r = tested.momentum_backtest(fr, fr["S1"]["close"], members_on=lambda d: set(fr) | ghosts)
    c = r["coverage"][0]
    assert c["members"] == len(fr) + 4 and c["priced"] == len(fr) and r["periods"]["2016–2022"]["unreliable"]
    assert not tested.momentum_backtest(fr, fr["S1"]["close"], members_on=lambda d: set(fr))["periods"]["2016–2022"]["unreliable"]


def test_run_test_saves_the_biased_and_the_corrected_momentum():
    fr = _pit_frames()
    nifty = _trend(0.0003, vol=0.008, start="2016-12-26", seed=99)["close"]
    tested.run_test(fr, nifty, pit_frames=fr, members_fn=lambda d: set(fr) - {"STAR"}, official={2020: 0.1, 2021: 0.2})
    rec = tested.record()
    assert {"momentum", "momentum_pit", "momentum_official"} <= set(rec)
    assert "STAR" in rec["momentum"]["held_ever"] and "STAR" not in rec["momentum_pit"]["held_ever"]
    assert {r["year"] for r in rec["momentum_official"]["years"]} == {2020, 2021}


def test_official_comparison_flags_a_gap_over_10_points():
    idx = pd.to_datetime(["2020-01-01", "2020-12-31", "2021-12-31"])
    value = pd.Series([100.0, 130.0, 143.0], index=idx)                                  # +30% in 2020, +10% in 2021
    rows = {r["year"]: r for r in tested.official_compare(value, {2020: 0.19, 2021: 0.01})}
    assert rows[2020]["flag"] and rows[2020]["gap"] == pytest.approx(0.11)
    assert not rows[2021]["flag"]


def test_an_old_member_yahoo_cannot_serve_is_skipped_not_fatal():
    def load(sym):
        if sym == "GONE":
            raise ConnectionError("no")
        return _trend(0.0, vol=0.01, start="2016-12-26")
    fr, missing = tested._pit_universe({"A", "GONE"}, load=load)
    assert set(fr) == {"A"} and missing == ["GONE"]


def test_a_current_member_without_prices_still_counts_as_a_member(monkeypatch):
    from stock_research import members, scanner
    fr = _pit_frames()
    monkeypatch.setattr(members, "changes", lambda: pd.DataFrame(columns=["date", "symbol", "action"]))
    monkeypatch.setattr(members, "renames", lambda: {})
    monkeypatch.setattr(scanner, "members", lambda key: [{"symbol": s} for s in list(fr) + ["NOPRICE"]])
    out = tested.run_test(fr, fr["S1"]["close"], pit_frames=fr, official={})
    assert all(c["members"] == c["priced"] + 1 for c in out["momentum_pit"]["coverage"])


# ---- Door 1: today's momentum rank of one share (Plan 20)

def _rank_frames():
    return {"UP": _trend(0.002, 0.01, seed=1), "FLAT": _trend(0.0, 0.01, seed=2), "DOWN": _trend(-0.001, 0.01, seed=3),
            "NEW": _trend(0.001, 0.01, seed=4).iloc[-100:]}


def test_momentum_rank_places_the_strongest_share_first():
    tested._RANKS.clear()
    r = tested.momentum_rank("UP", frames=_rank_frames())
    assert r["status"] == "ranked" and r["rank"] == 1 and r["of"] == 3 and r["in_top"]


def test_momentum_rank_for_a_share_not_in_the_frames_is_not_listed():
    tested._RANKS.clear()
    r = tested.momentum_rank("ZZZ", frames=_rank_frames())
    assert r["status"] == "not_listed" and r["rank"] is None


def test_momentum_rank_short_history():
    tested._RANKS.clear()
    assert tested.momentum_rank("NEW", frames=_rank_frames())["status"] == "short_history"


def test_momentum_rank_scores_once_per_date(monkeypatch):
    tested._RANKS.clear()
    calls = []
    real = tested.momentum_scores
    monkeypatch.setattr(tested, "momentum_scores", lambda f, a: calls.append(1) or real(f, a))
    frames = _rank_frames()
    tested.momentum_rank("UP", frames=frames)
    tested.momentum_rank("DOWN", frames=frames)
    assert len(calls) == 1


def test_momentum_rank_with_nothing_scorable_says_not_scored():
    tested._RANKS.clear()
    r = tested.momentum_rank("NEW", frames={"NEW": _trend(0.001, 0.01, seed=4).iloc[-100:]})
    assert r["status"] == "not_scored"
