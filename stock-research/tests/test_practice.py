"""The daily practice plan: picks, the practice book, scoreboard and month review."""

import json
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from stock_research import intraday as it, practice


def _daily(seed, price=500.0, rng_pct=0.025, turnover=1.0, n=40, end="2026-12-30", close_near_high=False):
    idx = pd.bdate_range(end=end, periods=n)
    r = np.random.default_rng(seed)
    c = price + r.normal(0, 1, n).cumsum()
    half = price * rng_pct / 2                                                         # the same range every day: no accidental NR7
    df = pd.DataFrame({"open": c, "high": c + half, "low": c - half, "close": c, "volume": 1e6 * turnover}, index=idx)
    if close_near_high:
        df.iloc[-1, df.columns.get_loc("close")] = df["high"].iloc[-1] - 0.01
    return df


def test_intraday_picks_liquid_mid_range_shares_one_per_sector():
    frames = {"BIG1": _daily(1, turnover=9), "BIG2": _daily(2, turnover=8), "BIG3": _daily(3, turnover=7),
              "WILD": _daily(4, turnover=10, rng_pct=0.08), "CALM": _daily(5, turnover=10, rng_pct=0.005), "SMALL": _daily(6, turnover=1)}
    sectors = {"BIG1": "Banks", "BIG2": "Banks", "BIG3": "IT", "WILD": "Power", "CALM": "FMCG", "SMALL": "Auto"}
    picks = it.pick(frames, sectors, n=3, now=datetime(2026, 12, 31, 9, 0))
    assert picks == ["BIG1", "BIG3", "SMALL"]                                         # too wild and too calm left out; one bank


def test_a_setup_forming_comes_first():
    frames = {"A": _daily(1, turnover=9), "B": _daily(2, turnover=5, close_near_high=True)}
    assert it.pick(frames, {"A": "x", "B": "y"}, n=1, now=datetime(2026, 12, 31, 9, 0)) == ["B"]


def test_picks_use_the_last_finished_session():
    frames = {"OLD": _daily(1, turnover=9, end="2026-12-24"), "NEW": _daily(2, turnover=5)}
    assert "OLD" not in it.pick(frames, {"OLD": "x", "NEW": "y"}, n=3, now=datetime(2026, 12, 31, 9, 0))


# ---- Task 3: the practice book

from datetime import date
from tests.test_intraday import _bars, _flat_open, _plan
from tests.test_swing_setups import _frame

DAY = date(2026, 12, 31)


def _rsi2_frame(scale=1.0, after=(197, 210)):
    """A long rise and a sharp three-day fall to 30 Dec (RSI(2) fires at 195), then the closes after it."""
    from tests.test_tested import RISE, _prices
    return _prices([x * scale for x in RISE + [206, 203, 195] + list(after)], end=pd.bdate_range("2026-12-30", periods=len(after) + 1)[-1])


def _book(capital=1_000_000, swing_scale=1.0):
    daily = {s: _frame(seed=i) for i, s in enumerate(["I1", "I2", "I3"])}
    for d in daily.values():
        d.index = pd.bdate_range(end="2026-12-30", periods=len(d))
    daily |= {s: _rsi2_frame(swing_scale) for s in ("S1", "S2", "S3")}
    return practice.plan_day(DAY, ["I1", "I2", "I3"], ["S1", "S2", "S3"], daily_fn=lambda s: daily[s], capital=capital,
                             now=datetime(2026, 12, 31, 9, 0)), daily


def test_plan_a_trade_saves_every_intraday_strategy_and_one_rsi2_trade_per_swing_share():
    _book()
    plans = practice.plans(DAY)
    intra = {(p["symbol"], p["strategy"]) for p in plans if p["kind"] == "intraday"}
    swing = {(p["symbol"], p["strategy"]) for p in plans if p["kind"] == "swing"}
    assert intra == {(s, k) for s in ("I1", "I2", "I3") for k in it.STRATEGIES}
    assert swing == {(s, "rsi2") for s in ("S1", "S2", "S3")}


def test_plans_are_locked():
    _book()
    with pytest.raises(ValueError):
        _book()


def test_planning_after_the_open_needs_a_yes():
    with pytest.raises(ValueError):
        practice.plan_day(DAY, ["I1"], [], daily_fn=lambda s: _frame(), capital=1e6, now=datetime(2026, 12, 31, 10, 0))


def _bars_fn(symbol, day):
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 103, 100.7, 102.9)])
    return b


def test_settle_twice_is_identical():
    _, daily = _book()
    kw = dict(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    practice.settle(**kw)
    first = practice.plans(DAY)
    practice.settle(**kw)
    assert practice.plans(DAY) == first


def test_a_day_settled_late_matches_one_settled_live():
    _, daily = _book()
    kw = dict(bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    for minute in ("10:00", "12:00", "15:40"):                                          # checked through the day
        practice.settle(now=datetime.fromisoformat(f"2026-12-31 {minute}"), **kw)
    live = {(p["symbol"], p["strategy"]): (p["status"], (p["result"] or {}).get("pnl")) for p in practice.plans(DAY) if p["kind"] == "intraday"}
    import sqlite3
    from contextlib import closing
    with closing(practice._connect()) as conn, conn:
        conn.execute("UPDATE practice_plans SET status = 'waiting', result = NULL WHERE kind = 'intraday' AND status != 'no_setup'")
    practice.settle(now=datetime(2027, 1, 2, 9, 0), **kw)                               # app closed all day, opened later
    late = {(p["symbol"], p["strategy"]): (p["status"], (p["result"] or {}).get("pnl")) for p in practice.plans(DAY) if p["kind"] == "intraday"}
    assert live == late


def test_scoreboard_counts_every_plan_including_not_triggered():
    _, daily = _book()
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    rows = {(r["kind"], r["strategy"]): r for r in practice.scoreboard()}
    orb = rows[("intraday", "orb")]
    assert orb["plans"] == 3 and orb["trades"] == 3 and orb["avg_r"] is not None
    assert sum(r["plans"] for r in rows.values() if r["kind"] == "intraday") == 18
    assert all(r["judge"] == "too few trades to judge" for r in rows.values())


def test_month_verdicts():
    rows = [{"kind": "intraday", "strategy": "orb", "trades": 20, "avg_r": 0.3, "worst_r": -1.05, "kept_pct": 1.0},
            {"kind": "intraday", "strategy": "pdh", "trades": 8, "avg_r": 0.5, "worst_r": -1.0, "kept_pct": 1.0},
            {"kind": "intraday", "strategy": "vwap", "trades": 25, "avg_r": -0.2, "worst_r": -1.0, "kept_pct": 1.0},
            {"kind": "swing", "strategy": "nr7", "trades": 30, "avg_r": 0.4, "worst_r": -2.5, "kept_pct": 0.9}]
    v = {r["strategy"]: practice.verdict(r, replay_avg_r=0.1) for r in rows}
    v["nr7"] = practice.verdict(rows[3] | {"kept_pct": 0.8}, replay_avg_r=0.1)
    assert v == {"orb": "Worked sensibly", "pdh": "Promising, keep testing", "vwap": "Did not work", "nr7": "Did not work"}
    assert practice.verdict(rows[0], replay_avg_r=-0.1) == "Promising, keep testing"


# ---- Task 4: background checker and the 60-day test

_REAL_ENSURE = practice.ensure_checker                                                 # saved before conftest turns it off


def test_checker_starts_once():
    started = []
    practice._checker["started"] = False
    _REAL_ENSURE(spawn=lambda fn: started.append(fn))
    _REAL_ENSURE(spawn=lambda fn: started.append(fn))
    assert len(started) == 1


def test_checker_waits_10_seconds_in_market_hours_else_10_minutes():
    assert practice.wait_seconds(datetime(2026, 12, 31, 11, 0)) == 10
    assert practice.wait_seconds(datetime(2026, 12, 31, 18, 0)) == 600
    assert practice.wait_seconds(datetime(2027, 1, 2, 11, 0)) == 600                    # Saturday


def test_checker_settles_open_days():
    _, daily = _book()
    out = practice.checker_tick(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    assert out["checked"] > 0
    assert all(p["status"] != "waiting" for p in practice.plans(DAY) if p["kind"] == "intraday")


def test_replay_test_saves_a_record_per_strategy():
    days = pd.bdate_range(end="2026-12-30", periods=5)
    five = pd.concat([_bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 103, 100.7, 102.9)])
                      .set_axis(pd.date_range(f"{d.date()} 09:15", f"{d.date()} 15:29", freq="1min")) for d in days])
    daily = _frame(seed=1)
    daily.index = pd.bdate_range(end="2026-12-30", periods=len(daily))
    out = practice.replay_test(["ABC"], bars_fn=lambda s: five, daily_fn=lambda s: daily)
    assert set(out) == set(it.STRATEGIES)
    assert out["orb"]["trades"] == 5 and out["orb"]["avg_r"] > 0
    assert practice.replay_record() == out


# ---- Task 5: which day a click plans, and the latest price

def test_plan_a_trade_targets_the_next_session():
    assert practice.next_session(datetime(2026, 12, 31, 9, 0)) == DAY                   # before the open: today
    assert practice.next_session(datetime(2026, 12, 31, 18, 0)) == date(2027, 1, 1)     # evening: the next weekday
    assert practice.next_session(datetime(2027, 1, 2, 11, 0)) == date(2027, 1, 4)      # Saturday: Monday


def test_replay_carries_the_latest_price_and_time():
    r = it.replay(_plan("orb"), _bars(_flat_open()), prev_close=100.0)
    assert r["last"] == 100.0 and r["last_time"] == "15:29"


# ---- review fixes

def test_live_settle_ignores_the_minute_still_forming():
    _, daily = _book()
    full = _bars_fn("I1", DAY)
    calls = []
    def bars_fn(s, d):
        calls.append(1)
        return full[full.index <= "2026-12-31 09:31"]                                   # Yahoo includes 9:31, still forming at 9:31:20
    practice.settle(now=datetime(2026, 12, 31, 9, 31, 20), bars_fn=bars_fn, daily_fn=lambda s: daily[s])
    orb = next(p for p in practice.plans(DAY) if p["strategy"] == "orb")
    assert orb["status"] not in practice.FINAL and orb["result"]["last_time"] == "09:30"


def test_a_day_with_no_prices_ends_after_two_days():
    _, daily = _book()
    empty = lambda s, d: pd.DataFrame()
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=empty, daily_fn=lambda s: daily[s])
    assert all(p["status"] == "no_data" for p in practice.plans(DAY) if p["kind"] == "intraday" and p["status"] != "no_setup")
    practice.settle(now=datetime(2027, 1, 4, 9, 0), bars_fn=empty, daily_fn=lambda s: daily[s])
    assert all(p["status"] in practice.FINAL for p in practice.plans(DAY) if p["kind"] == "intraday")


def test_a_clean_stop_with_charges_is_not_did_not_work():
    row = {"kind": "intraday", "strategy": "orb", "trades": 20, "avg_r": 0.2, "worst_r": -1.6, "kept_pct": 1.0}
    assert practice.verdict(row, replay_avg_r=0.1) == "Worked sensibly"
    assert practice.verdict(row | {"kept_pct": 0.8}, replay_avg_r=0.1) == "Did not work"


def test_replay_uses_the_practice_account_size(monkeypatch):
    from stock_research import paper
    seen = []
    monkeypatch.setattr(it, "plans", lambda sym, d, capital: seen.append(capital) or [])
    daily = _frame(seed=1); daily.index = pd.bdate_range(end="2026-12-30", periods=len(daily))
    practice.replay_test(["A"], bars_fn=lambda s: _bars_fn("A", DAY), daily_fn=lambda s: daily)
    assert seen and set(seen) == {paper.account()["start"]}


def test_planning_after_the_open_targets_today():
    assert practice.next_session(datetime(2026, 12, 31, 11, 0)) == DAY


def test_swing_plans_show_the_latest_price_during_the_day():
    _, daily = _book()
    practice.settle(now=datetime(2026, 12, 31, 11, 0, 30), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    sw = [p for p in practice.plans(DAY) if p["kind"] == "swing" and p["status"] == "open"]
    assert sw and all(p["result"]["last_time"] == "10:59" and p["result"]["last"] for p in sw)


# ---- RSI(2) pullback in practice

def test_rsi2_practice_buys_at_the_signal_close_and_sells_above_the_5_day_average():
    from stock_research import paper
    _, daily = _book(capital=100_000)
    s1 = next(p for p in practice.plans(DAY) if p["symbol"] == "S1")
    assert s1["status"] == "open" and s1["plan"]["quantity"] == int(10_000 // (195 * (1 + paper.SLIPPAGE)))
    kw = dict(bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    practice.settle(now=datetime(2026, 12, 31, 18, 0), **kw)                           # 197: still below its 5-day average
    assert next(p for p in practice.plans(DAY) if p["symbol"] == "S1")["status"] == "open"
    practice.settle(now=datetime(2027, 1, 1, 18, 0), **kw)                             # 210: above it, sold at the close
    res = next(p for p in practice.plans(DAY) if p["symbol"] == "S1")
    r = res["result"]
    assert res["status"] == "rule_exit" and r["entry"] == pytest.approx(195 * (1 + paper.SLIPPAGE))
    assert r["exit"] == pytest.approx(210 * (1 - paper.SLIPPAGE)) and r["r"] == pytest.approx(r["pnl"] / 1_000)
    assert r["worst"] <= 0 and r["kept_plan"] is True


def test_rsi2_practice_skips_a_share_dearer_than_a_tenth_of_the_account():
    _book(capital=100_000, swing_scale=100)                                            # ₹19,500 a share
    assert {p["status"] for p in practice.plans(DAY) if p["kind"] == "swing"} == {"too_dear"}
    assert "too_dear" in practice.FINAL and "rule_exit" in practice.FINAL


def test_a_share_already_held_in_rsi2_practice_is_not_bought_again():
    _, daily = _book()
    practice.plan_day(date(2027, 1, 1), [], ["S1", "NEW"], daily_fn=lambda s: daily.get(s, daily["S2"]), capital=100_000,
                      now=datetime(2026, 12, 31, 18, 0))
    assert [p["symbol"] for p in practice.plans(date(2027, 1, 1))] == ["NEW"]


def test_rsi2_pick_lists_every_share_that_fired_on_the_last_close():
    from tests.test_tested import RISE, _prices
    frames = {"A": _prices(RISE + [206, 203, 195]), "B": _prices(RISE + [206, 203]), "C": _prices(RISE)}
    assert practice.rsi2_pick(frames) == ["A"]


def test_old_swing_strategies_keep_their_names():
    assert practice.strategy_name("swing", "high52") == "52-week-high breakout"
    assert practice.strategy_name("swing", "rsi2") == "RSI(2) pullback"
    assert practice.strategy_name("intraday", "orb") == it.NAMES["orb"]


def test_scoreboard_shows_rsi2_and_hides_old_swing_strategies_without_plans():
    _book()
    keys = {(r["kind"], r["strategy"]) for r in practice.scoreboard()}
    assert ("swing", "rsi2") in keys and ("swing", "high52") not in keys


def test_rsi2_settle_refreshes_held_prices_after_the_close_only():
    _, daily = _book()
    seen = []
    kw = dict(bars_fn=_bars_fn, daily_fn=lambda s: daily[s], refresh_fn=seen.append)
    practice.settle(now=datetime(2026, 12, 31, 15, 0), **kw)
    assert seen == []
    practice.settle(now=datetime(2026, 12, 31, 18, 0), **kw)
    assert sorted(seen) == ["S1", "S2", "S3"]


# ---- the course-ideas test (Plan 14)

def _course_inputs(days=6):
    idx = pd.bdate_range(end="2026-12-30", periods=days)
    def bars_fn(sym):
        parts = []
        for d in idx:
            b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 103, 100.7, 102.9)])
            parts.append(b.set_axis(b.index - pd.Timestamp(DAY) + pd.Timestamp(d.date())))
        return pd.concat(parts)
    daily = _frame(seed=1); daily.index = pd.bdate_range(end="2026-12-30", periods=len(daily))
    nifty = daily["close"]
    return bars_fn, (lambda s: daily.copy()), nifty


def test_course_test_runs_every_configuration_split_in_two_halves():
    bars_fn, daily_fn, nifty = _course_inputs()
    out = practice.course_test(["A"], bars_fn=bars_fn, daily_fn=daily_fn, nifty=nifty, capital=100_000)
    assert set(practice.RUNS) <= set(out["runs"]) and out["split_day"] and out["days"] == 6
    orb = out["runs"]["baseline"]["orb"]
    assert orb["trades"] == orb["first"]["trades"] + orb["second"]["trades"] and orb["trades"] > 0
    assert practice.course_record()["runs"]["baseline"]["orb"]["trades"] == orb["trades"]


def test_course_baseline_matches_the_existing_60_day_test():
    bars_fn, daily_fn, nifty = _course_inputs()
    out = practice.course_test(["A"], bars_fn=bars_fn, daily_fn=daily_fn, nifty=nifty, capital=100_000)
    old = practice.replay_test(["A"], bars_fn=bars_fn, daily_fn=daily_fn, capital=100_000)
    assert all(out["runs"]["baseline"][k]["trades"] == old[k]["trades"] for k in it.STRATEGIES)


def test_a_filter_passes_only_if_it_beats_the_baseline_in_both_halves_with_30_trades():
    base = {"trades": 60, "first": {"trades": 30, "avg_r": -0.2}, "second": {"trades": 30, "avg_r": -0.1}}
    better = {"trades": 40, "first": {"trades": 20, "avg_r": 0.1}, "second": {"trades": 20, "avg_r": 0.05}}
    assert practice._judge(better, base) == "passed"
    assert practice._judge(better | {"second": {"trades": 20, "avg_r": -0.3}}, base) == "did not help"
    assert practice._judge(better | {"trades": 29}, base) == "too few to judge"
    assert practice._judge(better | {"first": {"trades": 20, "avg_r": None}}, base) == "did not help"


def test_shorts_are_judged_on_their_own_result():
    good = {"trades": 40, "first": {"trades": 20, "avg_r": 0.1}, "second": {"trades": 20, "avg_r": 0.2}}
    assert practice._judge(good, None) == "passed"
    assert practice._judge(good | {"first": {"trades": 20, "avg_r": -0.1}}, None) == "did not help"


def test_one_share_failing_to_download_does_not_stop_the_course_test():
    bars_fn, daily_fn, nifty = _course_inputs()
    def flaky(sym):
        if sym == "BAD":
            raise ConnectionError("Yahoo said no")
        return bars_fn(sym)
    out = practice.course_test(["BAD", "A"], bars_fn=flaky, daily_fn=daily_fn, nifty=nifty, capital=100_000)
    assert out["runs"]["baseline"]["orb"]["trades"] > 0 and out["failed"] == ["BAD"]


def test_better_but_still_losing_is_not_called_passed():
    base = {"trades": 60, "first": {"trades": 30, "avg_r": -0.3}, "second": {"trades": 30, "avg_r": -0.3}}
    less_bad = {"trades": 40, "avg_r": -0.05, "first": {"trades": 20, "avg_r": -0.02}, "second": {"trades": 20, "avg_r": -0.08}}
    assert practice._judge(less_bad, base) == "better than today's rules, still losing"
    half = less_bad | {"first": {"trades": 20, "avg_r": 0.05}}                          # positive in one half only
    assert practice._judge(half, base) == "better than today's rules, still losing"


# ---- the daily 5-minute collector

def test_collector_runs_once_after_the_close_for_every_member():
    seen = []
    kw = dict(members_fn=lambda: ["A", "B"], save_fn=lambda s: seen.append(s) or 1)
    assert practice.collect_5m(datetime(2026, 12, 31, 15, 0), **kw)["day"] == "2026-12-30"  # still open: yesterday's day
    assert practice.collect_5m(datetime(2026, 12, 31, 15, 10), **kw) is None
    assert practice.collect_5m(datetime(2026, 12, 31, 16, 0), **kw) == {"day": "2026-12-31", "saved": 3, "failed": []}
    assert practice.collect_5m(datetime(2026, 12, 31, 18, 0), **kw) is None              # already done today
    assert sorted(seen) == sorted(["A", "B", "^NSEI"] * 2)                              # downloads run in parallel: any order


def test_collector_catches_up_the_next_morning_and_at_the_weekend():
    seen = []
    kw = dict(members_fn=lambda: ["A"], save_fn=lambda s: seen.append(s) or 1)
    assert practice.collect_5m(datetime(2027, 1, 2, 10, 0), **kw)["day"] == "2027-01-01"  # Saturday: Friday's bars
    assert practice.collect_5m(datetime(2027, 1, 3, 10, 0), **kw) is None


def test_one_share_failing_does_not_stop_the_collector():
    def save(s):
        if s == "BAD":
            raise ConnectionError("no")
        return 1
    out = practice.collect_5m(datetime(2026, 12, 31, 16, 0), members_fn=lambda: ["BAD", "A"], save_fn=save)
    assert out["saved"] == 2 and out["failed"] == ["BAD"]


def test_collector_saves_the_nifty_index_too(monkeypatch):
    from stock_research import scanner
    monkeypatch.setattr(scanner, "members", lambda key: [{"symbol": "A"}])
    seen = []
    practice.collect_5m(datetime(2026, 12, 31, 16, 0), save_fn=lambda s: seen.append(s) or 1)
    assert sorted(seen) == ["A", "^NSEI"]


def test_checker_also_follows_option_trades(monkeypatch):
    seen = []
    monkeypatch.setattr(practice, "_options_tick", lambda now: seen.append(now))
    practice.checker_tick(now=datetime(2026, 12, 31, 11, 0), bars_fn=_bars_fn, daily_fn=lambda s: _frame())
    assert seen == [datetime(2026, 12, 31, 11, 0)]


def test_planning_the_day_also_plans_options(monkeypatch):
    from stock_research import options
    seen = []
    monkeypatch.setattr(options, "plan_day", lambda day, now: seen.append(day) or {"off": "x"})
    monkeypatch.setattr(practice, "plan_day", lambda *a, **k: {"day": "2027-01-01", "plans": 0})
    monkeypatch.setattr(practice, "_plan_inputs", lambda now: ([], [], lambda s: None))
    practice.plan_today(datetime(2026, 12, 31, 18, 0))
    assert seen == [date(2027, 1, 1)]


# ---- experiments in daily practice (tested, still losing): kept apart from the main plans

def test_experiments_are_planned_separately_and_main_plans_are_unchanged():
    _book()
    ps = practice.plans(DAY)
    main = [p for p in ps if p["kind"] == "intraday"]
    exp = [p for p in ps if p["kind"] == "experiment"]
    assert {p["strategy"] for p in main} == set(it.STRATEGIES) and len(main) == 18
    assert {p["strategy"] for p in exp} == set(practice.EXPERIMENTS) and len(exp) == 3 * len(practice.EXPERIMENTS)
    assert len(practice.EXPERIMENTS) == 24


def test_trend_experiments_and_shorts_wait_for_the_right_trend():
    _book()                                                                             # no Nifty data in this book: trend is mixed
    exp = {p["strategy"]: p for p in practice.plans(DAY) if p["kind"] == "experiment" and p["symbol"] == "I1"}
    assert exp["orb+trend"]["status"] == "no_setup" and exp["orb_s"]["status"] == "no_setup"
    assert exp["orb+vol"]["status"] == "waiting" and exp["orb+skip"]["status"] == "waiting"


def test_experiments_settle_with_their_filter_and_score_apart():
    _, daily = _book()
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    rows = {(r["kind"], r["strategy"]): r for r in practice.scoreboard()}
    assert ("intraday", "orb") in rows and ("experiment", "orb+skip") in rows
    assert rows[("intraday", "orb")]["plans"] == 3                                      # the main row counts only main plans
    exp = [p for p in practice.plans(DAY) if p["kind"] == "experiment" and p["strategy"] == "orb+skip"]
    assert all(p["status"] in practice.FINAL for p in exp)


def test_experiment_names():
    assert practice.strategy_name("experiment", "orb+vol") == "Opening range breakout · volume filter"
    assert practice.strategy_name("experiment", "pdh+skip") == "Yesterday's high breakout · skip under 1:1"
    assert practice.strategy_name("experiment", "orb_s") == "Opening range breakdown (short)"


def test_one_price_fetch_per_share_per_pass_and_main_plans_first():
    _, daily = _book()
    calls = []
    def bars_fn(s, d):
        calls.append((s, d))
        return _bars_fn(s, d)
    practice.settle(now=datetime(2026, 12, 31, 11, 0), bars_fn=bars_fn, daily_fn=lambda s: daily[s])
    today = [c for c in calls if c[1] == DAY]
    assert len(today) == len(set(today)) == 6                          # 3 intraday + 3 swing shares, once each (was 90+ calls)


def test_a_broken_experiment_never_stops_the_main_plans(monkeypatch):
    monkeypatch.setattr(practice, "_experiments", lambda *a: 1 / 0)
    _book()
    assert len([p for p in practice.plans(DAY) if p["kind"] == "intraday"]) == 18


NOW9 = datetime(2026, 12, 31, 9, 0)


def test_pick_off_range_keeps_a_wild_share():
    frames = {"WILD": _daily(4, turnover=10, rng_pct=0.08), "OK": _daily(1, turnover=1)}
    assert it.pick(frames, {"WILD": "x", "OK": "y"}, n=1, now=NOW9) == ["OK"]
    assert it.pick(frames, {"WILD": "x", "OK": "y"}, n=1, now=NOW9, off="range") == ["WILD"]


def test_pick_off_sector_allows_two_banks():
    frames = {"B1": _daily(1, turnover=9), "B2": _daily(2, turnover=8), "IT": _daily(3, turnover=1)}
    sectors = {"B1": "Banks", "B2": "Banks", "IT": "IT"}
    assert it.pick(frames, sectors, n=2, now=NOW9) == ["B1", "IT"]
    assert it.pick(frames, sectors, n=2, now=NOW9, off="sector") == ["B1", "B2"]


def test_pick_off_setup_ranks_by_turnover_only():
    frames = {"A": _daily(1, turnover=9), "B": _daily(2, turnover=5, close_near_high=True)}
    assert it.pick(frames, {"A": "x", "B": "y"}, n=1, now=NOW9, off="setup") == ["A"]


def test_pick_off_turnover_breaks_ties_by_symbol():
    frames = {"Z": _daily(1, turnover=9), "A": _daily(2, turnover=1)}
    assert it.pick(frames, {"Z": "x", "A": "y"}, n=1, now=NOW9) == ["Z"]
    assert it.pick(frames, {"Z": "x", "A": "y"}, n=1, now=NOW9, off="turnover") == ["A"]


def test_pick_rejects_an_unknown_off():
    with pytest.raises(ValueError):
        it.pick({"A": _daily(1)}, {"A": "x"}, now=NOW9, off="colour")


# ---- Door 2: 3R on new intraday practice plans, the Scoreboard split by R:R (Plan 21)

def test_plan_day_gives_intraday_plans_3r_and_experiments_2r():
    from stock_research import config
    _book()
    ps = practice.plans(DAY)
    assert all(p["plan"]["rr"] == config.PRACTICE_RR for p in ps if p["kind"] == "intraday")
    assert all(p["plan"].get("rr", 2.0) == 2.0 for p in ps if p["kind"] == "experiment")


def test_settle_uses_the_plans_rr(monkeypatch):
    _, daily = _book()
    seen = []
    real = it.replay
    monkeypatch.setattr(it, "replay", lambda plan, b, pc, **k: seen.append((plan.get("rr"), (k.get("tweak") or {}).get("rr"))) or real(plan, b, pc, **k))
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    assert (3.0, 3.0) in seen and all((t or it.RR) == (p or it.RR) for p, t in seen)   # no rr given means 2R


def test_an_old_plan_without_rr_settles_at_2r(monkeypatch):
    _, daily = _book()
    from contextlib import closing
    with closing(practice._connect()) as conn, conn:           # make one saved plan look like an old one
        pid, plan = next((r[0], json.loads(r[1])) for r in conn.execute("SELECT id, plan FROM practice_plans WHERE kind='intraday'"))
        plan.pop("rr")
        conn.execute("UPDATE practice_plans SET plan = ? WHERE id = ?", (json.dumps(plan), pid))
    seen = []
    real = it.replay

    def spy(plan, b, pc, **k):
        seen.append((plan.get("rr"), (k.get("tweak") or {}).get("rr")))
        return real(plan, b, pc, **k)
    monkeypatch.setattr(it, "replay", spy)
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    assert (None, it.RR) in seen


def test_scoreboard_keeps_2r_and_3r_apart():
    _, daily = _book()
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    from contextlib import closing
    with closing(practice._connect()) as conn, conn:            # one orb plan becomes an old 2R plan
        pid, plan = next((r[0], json.loads(r[1])) for r in conn.execute("SELECT id, plan FROM practice_plans WHERE kind='intraday' AND strategy='orb'"))
        plan.pop("rr")
        conn.execute("UPDATE practice_plans SET plan = ? WHERE id = ?", (json.dumps(plan), pid))
    rows = [r for r in practice.scoreboard() if r["kind"] == "intraday" and r["strategy"] == "orb"]
    assert sorted(r["rr"] for r in rows) == [2.0, 3.0] and sum(r["plans"] for r in rows) == 3
