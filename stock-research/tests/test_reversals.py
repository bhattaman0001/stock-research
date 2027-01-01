"""Reversal strategies (Bollinger, RSI, candlesticks) and pair trades, on 5-minute bars, for the rules search (Plan 18)."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import intraday as it, reversals as rv

DAY, PREV = date(2026, 12, 31), date(2026, 12, 30)
CAP = 1_000_000.0


def _five(rows, day=DAY, vol=1000.0):
    """5-minute bars from 9:15 from (open, high, low, close[, volume]); the rest of the day flat at the last close."""
    idx = pd.date_range(f"{day} 09:15", f"{day} 15:25", freq="5min")
    rows = [r if len(r) == 5 else (*r, vol) for r in rows]
    last = rows[-1][3]
    rows = rows + [(last, last, last, last, vol)] * (len(idx) - len(rows))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx)


def _wiggle(n, day=PREV, base=100.0, amp=0.1):
    return _five([(base, base + amp, base - amp, base + (amp if k % 2 else -amp)) for k in range(n)], day)


# ---- the shared trade simulator

def test_simulate_charges_match_replay_for_the_same_trade():
    b = _five([(100, 100.2, 99.8, 100)] * 6 + [(100, 102.5, 100, 102.4)])
    t = rv.simulate(b, "long", 6, 100.0, 99.0, CAP, target=102.0)
    assert t["status"] == "target" and t["entry"] == pytest.approx(100 * (1 + it.SLIPPAGE))
    assert t["costs"] == pytest.approx(it.costs(t["qty"] * t["entry"], t["qty"] * t["exit"]))
    assert t["r_gross"] - t["r"] == pytest.approx(t["costs"] / (t["qty"] * (t["entry"] - 99.0)))


def test_simulate_exits_at_1515_open():
    b = _five([(100, 100.2, 99.8, 100)] * 6)
    t = rv.simulate(b, "long", 6, 100.0, 95.0, CAP)
    assert t["status"] == "time" and t["exit_time"] == "15:15"


def test_simulate_exit_signal_fills_at_that_close():
    b = _five([(100, 100.2, 99.8, 100)] * 6 + [(100, 100.6, 100, 100.5)])
    sig = np.zeros(len(b), dtype=bool)
    sig[6] = True
    t = rv.simulate(b, "long", 6, 100.0, 99.0, CAP, exit_at=sig)
    assert t["status"] == "rule_exit" and t["exit"] == pytest.approx(100.5 * (1 - it.SLIPPAGE))


def test_simulate_short_pays_when_price_falls():
    b = _five([(100, 100.2, 99.8, 100)] * 6 + [(100, 100, 97.5, 97.6)])
    t = rv.simulate(b, "short", 6, 100.0, 101.0, CAP, target=98.0)
    assert t["status"] == "target" and t["r"] > 1.5


# ---- Bollinger

def test_bollinger_buys_back_inside_the_lower_band_and_exits_at_the_middle():
    prev = _wiggle(75)
    today = _five([(100, 100.1, 99.9, 100.0)] * 8 + [(100, 100, 98.8, 98.9), (98.9, 99.9, 98.9, 99.8),
                                                    (99.8, 99.9, 99.7, 99.85), (99.9, 100.3, 99.9, 100.2)])
    trades = rv.boll(today, prev, CAP)
    long = next(t for t in trades if t["side"] == "long")
    assert long["entry_time"] == "10:05" and long["entry"] == pytest.approx(99.8 * (1 + it.SLIPPAGE))
    assert long["stop"] == pytest.approx(98.8) and long["status"] == "rule_exit"


def test_bollinger_no_entry_before_945():
    prev = _wiggle(75)
    today = _five([(100, 100, 98.8, 98.9), (98.9, 99.9, 98.9, 99.8), (99.8, 100.3, 99.8, 100.2)])
    assert [t for t in rv.boll(today, prev, CAP) if t["side"] == "long"] == []


def test_first_day_without_history_has_no_early_signals():
    today = _five([(100, 100, 98.8, 98.9), (98.9, 99.9, 98.9, 99.8)] + [(100, 100.1, 99.9, 100.0)] * 6)
    assert rv.boll(today, None, CAP) == [] and rv.rsi(today, None, CAP) == []


# ---- RSI

def test_rsi_buys_when_it_climbs_back_above_30():
    prev = _wiggle(75)
    fall = [(100 - k * 0.3, 100 - k * 0.3, 100 - (k + 1) * 0.3, 100 - (k + 1) * 0.3) for k in range(8)]
    today = _five(fall + [(97.6, 98.4, 97.6, 98.3), (98.3, 98.5, 98.2, 98.4)])
    long = next(t for t in rv.rsi(today, prev, CAP) if t["side"] == "long")
    assert long["entry_time"] == "10:00"                          # the cross happens on the 9:55 bar
    assert long["stop"] == pytest.approx(min(r[2] for r in (fall + [(97.6, 98.4, 97.6, 98.3)])[-5:]))
    risk = long["entry"] - long["stop"]
    assert long["target"] == pytest.approx(long["entry"] + 2 * risk)


# ---- candlesticks

def _hammer_day(vol):
    fall = [(100 - k * 0.2, 100 - k * 0.2, 100 - (k + 1) * 0.2, 100 - (k + 1) * 0.2) for k in range(7)]
    hammer = (98.6, 98.66, 97.6, 98.65, vol)                         # body 0.05, lower wick 1.0, upper 0.01
    return _five(fall + [hammer, (98.6, 98.9, 98.5, 98.85)])


def test_a_hammer_with_volume_then_a_break_of_its_high_buys():
    long = next(t for t in rv.candle(_hammer_day(5000.0), _wiggle(75), CAP) if t["side"] == "long")
    assert long["entry_time"] == "09:55" and long["entry"] == pytest.approx(98.66 * (1 + it.SLIPPAGE))
    assert long["stop"] == pytest.approx(97.6)


def test_a_hammer_without_volume_does_not_trade():
    assert [t for t in rv.candle(_hammer_day(1000.0), _wiggle(75), CAP) if t["side"] == "long"] == []


def test_a_shooting_star_sells():
    rise = [(100 + k * 0.2, 100 + (k + 1) * 0.2, 100 + k * 0.2, 100 + (k + 1) * 0.2) for k in range(7)]
    star = (101.4, 102.4, 101.34, 101.35, 5000.0)                  # upper wick 1.0, lower 0.01
    short = next(t for t in rv.candle(_five(rise + [star, (101.4, 101.5, 101.1, 101.15)]), _wiggle(75), CAP)
                 if t["side"] == "short")
    assert short["entry"] == pytest.approx(101.34 * (1 - it.SLIPPAGE)) and short["stop"] == pytest.approx(102.4)
    assert short["target"] == pytest.approx(short["entry"] - 2 * (short["stop"] - short["entry"]))   # below the entry


# ---- pair trades

def _flat(day, price=100.0):
    return _five([(price, price, price, price)], day)


def _history(n_days=20):
    days = pd.bdate_range(end="2026-12-30", periods=n_days).date
    a = pd.concat([_wiggle(75, d, amp=2.0) for d in days])                 # a ratio swing of about 2%: slippage stays small in R
    b = pd.concat([_flat(d) for d in days])
    return a, b


def _path(closes):
    return _five([(c, c, c, c) for c in closes])


def test_a_pair_drift_that_comes_back_is_a_win_after_charges():
    a_prev, b_prev = _history()
    sd = float(np.log(a_prev["close"] / b_prev["close"]).std(ddof=0))
    dear = 100 * np.exp(2.5 * sd)
    t = rv.pair(_path([100.0] * 3 + [dear, dear, 99.8]), _flat(DAY), a_prev, b_prev, CAP)   # back past the mean
    assert t["status"] == "rule_exit" and t["r"] > 0 and t["costs"] > 0
    assert t["entry_time"] == "09:35"                                   # the bar after z passed 2


def test_a_pair_drift_to_z3_is_about_minus_1r_before_charges():
    a_prev, b_prev = _history()
    sd = float(np.log(a_prev["close"] / b_prev["close"]).std(ddof=0))
    at = lambda z: 100 * np.exp(z * sd)
    t = rv.pair(_path([100.0] * 3 + [at(2.5), at(2.5), at(3.0)]), _flat(DAY), a_prev, b_prev, CAP)
    assert t["status"] == "stop" and -1.3 < t["r_gross"] < -1.0 and t["r"] < t["r_gross"]   # -1 R plus four legs' slippage


def test_a_pair_without_enough_history_or_a_missing_share_gives_none():
    a_prev, b_prev = _history(10)
    assert rv.pair(_path([100.0] * 5), _flat(DAY), a_prev, b_prev, CAP) is None
    a_prev, b_prev = _history()
    assert rv.pair(pd.DataFrame(), _flat(DAY), a_prev, b_prev, CAP) is None


def test_a_pair_uses_only_common_timestamps():
    a_prev, b_prev = _history()
    sd = float(np.log(a_prev["close"] / b_prev["close"]).std(ddof=0))
    dear = 100 * np.exp(2.5 * sd)
    a = _path([100.0] * 3 + [dear, dear, 100.0])
    b = _flat(DAY).iloc[::2]                                             # b misses every other bar
    t = rv.pair(a, b, a_prev, b_prev, CAP)
    assert t is None or t["entry_time"] in set(b.index.strftime("%H:%M"))


def test_simulate_keeps_the_stop_at_least_half_a_percent_away_like_replay():
    b = _five([(100, 100.2, 99.9, 100)] * 6 + [(100, 100.1, 99.5, 99.6)])
    long = rv.simulate(b, "long", 6, 100.0, 99.9, CAP)                           # 0.1% stop is widened to 0.5%
    assert long["stop"] == pytest.approx(100.0 * (1 - it.MIN_STOP))
    short = rv.simulate(b, "short", 6, 100.0, 100.1, CAP)
    assert short["stop"] == pytest.approx(100.0 * (1 + it.MIN_STOP))


def test_rsi_has_no_signal_during_its_warm_up():
    rows = [(100 + k * 0.1, 100 + k * 0.1, 100 + k * 0.1 - 0.05, 100 + k * 0.1) for k in range(14)]
    rows += [(101.4, 101.4, 99.4, 99.5)]                                            # first real RSI about 40, well below 70
    assert [t for t in rv.rsi(_five(rows), None, CAP) if t["side"] == "short"] == []
