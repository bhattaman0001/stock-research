"""Intraday strategies: plans fixed before the open, replayed on the day's 1-minute bars."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import intraday as it

DAY = date(2026, 12, 31)


def _daily(n=30, close=100.0, high=101.0, low=99.0, last=None):
    idx = pd.bdate_range(end="2026-12-30", periods=n)
    df = pd.DataFrame({"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 1e6}, index=idx)
    if last:
        for k, v in last.items():
            df.iloc[-1, df.columns.get_loc(k)] = v
    return df


def _bars(path):
    """1-minute bars from 9:15 from a list of (open, high, low, close); the rest of the day flat at the last close."""
    idx = pd.date_range(f"{DAY} 09:15", f"{DAY} 15:29", freq="1min")
    rows = list(path) + [(path[-1][3],) * 4] * (len(idx) - len(path))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx).assign(volume=1000.0)


def _flat_open(n=15, price=100.0):
    return [(price, price + 0.5, price - 0.5, price)] * n                              # 9:15-9:29 range 99.5-100.5


def _plan(key, daily=None, capital=1_000_000):
    return next(p for p in it.plans("ABC", daily if daily is not None else _daily(), capital) if p["strategy"] == key)


def test_every_strategy_gets_a_plan():
    assert {p["strategy"] for p in it.plans("ABC", _daily(), 1_000_000)} == set(it.STRATEGIES)


def test_orb_enters_above_the_first_15_minutes_and_never_before_930():
    path = _flat_open() + [(100.4, 100.9, 100.3, 100.8)]                               # 9:30 breaks 100.5
    r = it.replay(_plan("orb"), _bars(path), prev_close=100.0)
    assert r["entry_time"] == "09:30" and r["entry"] == pytest.approx(100.5 * (1 + it.SLIPPAGE))
    early = [(100, 101, 99.9, 100.9)] + _flat_open(14)                                 # 9:15 spikes above, inside the range window
    assert it.replay(_plan("orb"), _bars(early), prev_close=100.0)["status"] == "not_triggered"


def test_pdh_buys_above_yesterdays_high():
    p = _plan("pdh", _daily(last={"high": 103.0}))
    assert p["level"] == 103.0
    r = it.replay(p, _bars(_flat_open() + [(102.8, 103.3, 102.7, 103.2)]), prev_close=100.0)
    assert r["status"] != "not_triggered" and r["entry"] == pytest.approx(103.0 * (1 + it.SLIPPAGE))


def test_gap_and_go_needs_a_gap_that_holds():
    gap = [(101.0, 101.6, 100.8, 101.2)] * 15 + [(101.4, 101.9, 101.3, 101.8)]
    assert it.replay(_plan("gap"), _bars(gap), prev_close=100.0)["status"] != "not_triggered"
    small = [(100.2, 100.6, 100.1, 100.3)] * 15 + [(100.5, 101.0, 100.4, 100.9)]
    assert it.replay(_plan("gap"), _bars(small), prev_close=100.0)["status"] == "not_triggered"


def test_vwap_pullback_only_after_10():
    up = [(100 + i * 0.05, 100.2 + i * 0.05, 99.9 + i * 0.05, 100.1 + i * 0.05) for i in range(45)]   # rising to 10:00
    vw = it.vwap(_bars(up)).iloc[44]
    dip = up + [(vw + 0.2, vw + 0.3, vw - 0.05, vw + 0.1)]                             # 10:00 dips to VWAP, closes above
    r = it.replay(_plan("vwap"), _bars(dip), prev_close=100.0)
    assert r["entry_time"] == "10:00"


def test_nr7_only_after_a_narrow_day():
    wide = _daily()
    assert _plan("nr7", wide)["no_setup"]
    narrow = _daily(last={"high": 100.5, "low": 99.8})
    p = _plan("nr7", narrow)
    assert not p.get("no_setup") and p["level"] == 100.5


def test_pivot_bounce_at_s1():
    p = _plan("pivot")
    s1 = p["level"]
    path = _flat_open() + [(s1 + 0.3, s1 + 0.4, s1 - 0.02, s1 + 0.2)]
    r = it.replay(p, _bars(path), prev_close=100.0)
    assert r["status"] != "not_triggered" and r["entry"] == pytest.approx((s1 + 0.2) * (1 + it.SLIPPAGE))


def test_stop_and_target_in_one_bar_is_stop():
    p = _plan("pdh", _daily(last={"high": 100.6}))
    path = _flat_open() + [(100.5, 100.7, 100.5, 100.65), (100.6, 200, 1, 100)]       # next minute touches both
    assert it.replay(p, _bars(path), prev_close=100.0)["status"] == "stop"


def test_exit_at_1515():
    p = _plan("pdh", _daily(last={"high": 100.6}))
    path = _flat_open() + [(100.5, 100.7, 100.5, 100.65)]
    r = it.replay(p, _bars(path), prev_close=100.0)
    assert r["status"] == "time" and r["exit_time"] == "15:15"


def test_not_triggered_has_no_cost():
    r = it.replay(_plan("pdh", _daily(last={"high": 150.0})), _bars(_flat_open()), prev_close=100.0)
    assert r["status"] == "not_triggered" and r["costs"] == 0 and r["pnl"] == 0


def test_r_and_kept_plan():
    p = _plan("pdh", _daily(last={"high": 100.6}))
    path = _flat_open() + [(100.5, 100.7, 100.5, 100.65), (100.6, 100.6, 90, 95)]   # falls through the stop in one bar
    r = it.replay(p, _bars(path), prev_close=100.0)
    assert r["status"] == "stop" and r["r"] < -0.9 and r["kept_plan"] is True


def test_replay_twice_is_identical():
    p = _plan("orb")
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 103, 100.7, 102.9)])
    assert it.replay(p, b, prev_close=100.0) == it.replay(p, b, prev_close=100.0)


def test_missing_bars_wait():
    assert it.replay(_plan("orb"), pd.DataFrame(), prev_close=100.0)["status"] == "no_data"


def test_bars_are_saved_and_fall_back_to_5_minute():
    asked = []
    def get(symbol, day, interval):
        asked.append(interval)
        return pd.DataFrame() if interval == "1m" else _bars(_flat_open()).resample("5min").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    b = it.bars("ABC", DAY, get=get)
    assert asked == ["1m", "5m"] and b.attrs["interval"] == "5m"
    again = it.bars("ABC", DAY, get=lambda *a: pytest.fail("should come from the saved copy"))
    assert len(again) == len(b) and again.attrs["interval"] == "5m"


def test_intraday_costs_are_lighter_than_delivery():
    from stock_research import technicals
    assert 0 < it.costs(100_000, 101_000) < technicals.charges_rupees(100_000, 101_000)


def test_stop_is_at_least_half_a_percent_below_entry():
    up = [(100 + i * 0.05, 100.2 + i * 0.05, 99.9 + i * 0.05, 100.1 + i * 0.05) for i in range(45)]
    vw = it.vwap(_bars(up)).iloc[44]
    r = it.replay(_plan("vwap"), _bars(up + [(vw + 0.2, vw + 0.3, vw - 0.05, vw + 0.1)]), prev_close=100.0)
    assert r["stop"] <= r["entry"] / (1 + it.SLIPPAGE) * (1 - it.MIN_STOP) + 1e-9


def test_kept_plan_is_judged_on_price_not_charges():
    p = _plan("pdh", _daily(last={"high": 100.6}))
    clean = it.replay(p, _bars(_flat_open() + [(100.5, 100.7, 100.5, 100.65), (100.6, 100.6, 90, 95)]), prev_close=100.0)
    assert clean["kept_plan"] is True                                               # sold at its stop: costs are not a broken plan
    gap = it.replay(p, _bars(_flat_open() + [(100.5, 100.7, 100.5, 100.65), (90, 91, 89, 90)]), prev_close=100.0)
    assert gap["status"] == "stop" and gap["kept_plan"] is False                    # opened far below the stop


# ---- review fixes

def test_no_entry_at_or_after_315():
    p = _plan("pdh", _daily(last={"high": 103.0}))
    idx = pd.date_range(f"{DAY} 09:15", f"{DAY} 15:29", freq="1min")
    path = [(100, 100.5, 99.5, 100)] * len(idx)
    path[idx.get_loc(pd.Timestamp(f"{DAY} 15:20"))] = (102.9, 103.5, 102.8, 103.4)
    b = pd.DataFrame(path, columns=["open", "high", "low", "close"], index=idx).assign(volume=1000.0)
    assert it.replay(p, b, prev_close=100.0)["status"] == "not_triggered"
    assert it.replay(p, b[b.index <= f"{DAY} 15:15"], prev_close=100.0)["status"] == "not_triggered"


def test_not_yet_triggered_is_waiting_not_bought():
    assert it.replay(_plan("orb"), _bars(_flat_open())[:20], prev_close=100.0)["status"] == "waiting"


def test_stop_inside_the_entry_minute_counts():
    p = _plan("pdh", _daily(last={"high": 100.6}))
    r = it.replay(p, _bars(_flat_open() + [(100.5, 100.7, 98.0, 98.2)]), prev_close=100.0)   # breaks out, then falls through the stop
    assert r["status"] == "stop" and r["exit_time"] == "09:30"


def test_a_trade_may_use_the_whole_account_but_not_more():
    assert it._qty(100.0, 0.5, 100_000) == 1000                                 # ₹500 risk / ₹0.50 = 1,000 shares = ₹1 lakh, no 20% cap
    assert it._qty(100.0, 0.1, 100_000) == 1000                                 # would be 5,000 shares: limited to what ₹1 lakh buys


# ---- shorts (Plan 14)

def _splan(key, daily=None, capital=1_000_000):
    return next(p for p in it.plans("ABC", daily if daily is not None else _daily(), capital, shorts=True) if p["strategy"] == key)


def test_long_plans_unchanged_without_shorts():
    ps = it.plans("ABC", _daily(), 1_000_000)
    assert [p["strategy"] for p in ps] == list(it.STRATEGIES) and all(p["side"] == "long" for p in ps)
    assert [p["strategy"] for p in it.plans("ABC", _daily(), 1_000_000, shorts=True)] == list(it.STRATEGIES) + list(it.SHORTS)


def test_short_orb_sells_below_the_opening_range_low():
    r = it.replay(_splan("orb_s"), _bars(_flat_open() + [(99.6, 99.7, 99.1, 99.2)]), prev_close=100.0)
    assert r["entry_time"] == "09:30" and r["entry"] == pytest.approx(99.5 * (1 - it.SLIPPAGE)) and r["stop"] > r["entry"]


def test_short_target_is_two_r_below_and_pays_when_price_falls():
    path = _flat_open() + [(99.6, 99.7, 99.1, 99.2), (99.0, 99.0, 95.0, 95.5)]
    r = it.replay(_splan("orb_s"), _bars(path), prev_close=100.0)
    assert r["status"] == "target" and r["pnl"] > 0 and r["r"] > 1.5


def test_short_stop_first_when_a_bar_touches_both():
    path = _flat_open() + [(99.6, 99.7, 99.1, 99.2), (99.2, 200, 1, 99)]
    assert it.replay(_splan("orb_s"), _bars(path), prev_close=100.0)["status"] == "stop"


def test_short_costs_put_stt_on_the_entry_sale():
    r = it.replay(_splan("orb_s"), _bars(_flat_open() + [(99.6, 99.7, 99.1, 99.2)]), prev_close=100.0)
    assert r["status"] == "time" and r["costs"] == pytest.approx(it.costs(r["qty"] * r["exit"], r["qty"] * r["entry"]))
    assert r["pnl"] == pytest.approx(r["qty"] * (r["entry"] - r["exit"]) - r["costs"])


def test_short_below_yesterdays_low():
    p = _splan("pdl_s", _daily(last={"low": 97.0}))
    assert p["level"] == 97.0 and p["stop"] > 97.0 and p["target"] < 97.0
    r = it.replay(p, _bars(_flat_open() + [(97.2, 97.3, 96.7, 96.8)]), prev_close=100.0)
    assert r["entry"] == pytest.approx(97.0 * (1 - it.SLIPPAGE))


def test_short_gap_down_needs_a_gap_that_holds():
    gap = [(99.0, 99.2, 98.4, 98.8)] * 15 + [(98.6, 98.7, 98.1, 98.2)]
    assert it.replay(_splan("gap_s"), _bars(gap), prev_close=100.0)["status"] != "not_triggered"
    small = [(99.8, 99.9, 99.4, 99.7)] * 15 + [(99.5, 99.6, 99.0, 99.1)]
    assert it.replay(_splan("gap_s"), _bars(small), prev_close=100.0)["status"] == "not_triggered"


def test_short_nr7_only_after_a_narrow_day():
    assert _splan("nr7_s")["no_setup"]
    p = _splan("nr7_s", _daily(last={"high": 100.5, "low": 99.8}))
    assert not p["no_setup"] and p["level"] == 99.8


def test_short_pivot_rejection_at_r1():
    p = _splan("pivot_s")
    r1 = p["level"]
    r = it.replay(p, _bars(_flat_open() + [(r1 - 0.3, r1 + 0.02, r1 - 0.4, r1 - 0.2)]), prev_close=100.0)
    assert r["status"] != "not_triggered" and r["entry"] == pytest.approx((r1 - 0.2) * (1 - it.SLIPPAGE))


def test_short_vwap_rejection_only_after_10_while_vwap_falls():
    down = [(100 - i * 0.05, 100.1 - i * 0.05, 99.8 - i * 0.05, 99.9 - i * 0.05) for i in range(45)]
    vw = it.vwap(_bars(down)).iloc[44]
    r = it.replay(_splan("vwap_s"), _bars(down + [(vw - 0.2, vw + 0.05, vw - 0.3, vw - 0.1)]), prev_close=100.0)
    assert r["entry_time"] == "10:00" and r["stop"] > r["entry"]


# ---- the course's filters (Plan 14)

def test_volume_filter_waits_for_a_bar_above_its_20_bar_average():
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 101.0, 100.7, 100.9)])
    b.iloc[16, b.columns.get_loc("volume")] = 5000.0                                    # 9:31 is the first heavy bar
    r = it.replay(_plan("orb"), b, prev_close=100.0, vol_ok=it.volume_ok(b))
    assert r["entry_time"] == "09:31"


def test_volume_average_starts_from_the_day_before():
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8)])
    b.iloc[15, b.columns.get_loc("volume")] = 5000.0
    prev = b.copy().set_axis(b.index - pd.Timedelta(days=1)).assign(volume=100.0)
    assert it.volume_ok(b, prev)[0]                                                       # 9:15 judged on yesterday's bars
    assert not it.volume_ok(b)[0]                                                         # no earlier bars: under 5, no entry


def test_no_volume_means_no_entry_and_no_crash():
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8)]).assign(volume=0.0)
    assert it.replay(_plan("orb"), b, prev_close=100.0, vol_ok=it.volume_ok(b))["status"] == "not_triggered"


def test_trend_needs_the_share_and_the_nifty_on_the_same_side():
    up, down = _daily(n=80), _daily(n=80)
    up.iloc[-1, up.columns.get_loc("close")] = 120.0
    down.iloc[-1, down.columns.get_loc("close")] = 80.0
    assert it.trend(up, up["close"]) == "up" and it.trend(down, down["close"]) == "down"
    assert it.trend(up, down["close"]) == "mixed" and it.trend(up, pd.Series(dtype=float)) == "mixed"


def test_levels_are_yesterdays_range_and_pivots():
    lv = it.levels(_daily())                                                              # high 102, low 98, close 100
    assert sorted(round(x, 2) for x in lv) == [96.0, 98.0, 98.0, 100.0, 102.0, 102.0, 104.0]


def test_skip_when_a_level_is_closer_than_one_r():
    assert it.level_skip(100.0, 1.0, "long", [100.5, 103.0])
    assert not it.level_skip(100.0, 1.0, "long", [101.5, 99.0])
    assert it.level_skip(100.0, 1.0, "short", [99.4]) and not it.level_skip(100.0, 1.0, "short", [100.5])


def test_a_skipped_trade_is_no_trade():
    r = it.replay(_plan("orb"), _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8)]), prev_close=100.0, skip_levels=[100.9])
    assert r["status"] == "skipped_level" and r["pnl"] == 0 and r["r"] is None


def test_replay_called_the_old_way_is_unchanged():
    p, b = _plan("orb"), _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8), (100.8, 103, 100.7, 102.9)])
    assert it.replay(p, b, prev_close=100.0) == it.replay(p, b, prev_close=100.0, vol_ok=None, skip_levels=None)


def test_volume_filter_enters_at_the_close_of_the_confirming_bar_no_peeking():
    """A bar's volume is known only when it closes: with the filter on, a breakout buys at that bar's close, and only if the
    close is still above the level."""
    b = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.8)])
    b.iloc[15, b.columns.get_loc("volume")] = 5000.0
    r = it.replay(_plan("orb"), b, prev_close=100.0, vol_ok=it.volume_ok(b))
    assert r["entry_time"] == "09:30" and r["entry"] == pytest.approx(100.8 * (1 + it.SLIPPAGE))
    fade = _bars(_flat_open() + [(100.4, 100.9, 100.3, 100.4)])                          # broke out but closed back inside
    fade.iloc[15, fade.columns.get_loc("volume")] = 5000.0
    assert it.replay(_plan("orb"), fade, prev_close=100.0, vol_ok=it.volume_ok(fade))["status"] != "time"


# ---- our own 5-minute history (saved every day, so tests can go past Yahoo's 60 days)

def _five(days, end="2026-12-30", last="15:25"):
    parts = []
    for d in pd.bdate_range(end=end, periods=days):
        idx = pd.date_range(f"{d.date()} 09:15", f"{d.date()} {last}", freq="5min")
        parts.append(pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0}, index=idx))
    return pd.concat(parts)


def test_complete_5_minute_days_are_saved_once():
    assert it.save_5m("ABC", get=lambda s: _five(3)) == 3
    assert it.save_5m("ABC", get=lambda s: _five(4)) == 1                          # only the new day
    assert len(set(it.load_5m("ABC").index.date)) == 4


def test_a_day_still_trading_is_not_saved():
    full = _five(2)
    part = _five(1, end="2026-12-31", last="11:00")
    assert it.save_5m("ABC", get=lambda s: pd.concat([full, part])) == 2
    assert max(it.load_5m("ABC").index.date).isoformat() == "2026-12-30"


def test_history_grows_past_yahoos_window():
    it.save_5m("ABC", get=lambda s: _five(5, end="2026-11-30"))                      # saved weeks ago
    h = it.history_5m("ABC", get=lambda s: _five(3))                                 # Yahoo now has only recent days
    assert len(set(h.index.date)) == 8 and h.index.is_monotonic_increasing


def test_a_failed_download_still_returns_the_saved_history():
    it.save_5m("ABC", get=lambda s: _five(2))
    def boom(s):
        raise ConnectionError("no")
    assert len(set(it.history_5m("ABC", get=boom).index.date)) == 2


def test_yahoo_5m_asks_for_the_index_without_ns(monkeypatch):
    import yfinance as yf
    asked = []
    class T:
        def __init__(self, t): asked.append(t)
        def history(self, **k): return pd.DataFrame()
    monkeypatch.setattr(yf, "Ticker", T)
    it.yahoo_5m("^NSEI"); it.yahoo_5m("RELIANCE")
    assert asked == ["^NSEI", "RELIANCE.NS"]


# ---- Rule tweaks for the rules search (Plan 18)

BREAK = _flat_open() + [(100.4, 100.9, 100.3, 100.8)]          # 9:30 breaks the 100.5 range high


def test_rr3_moves_the_target_to_3r():
    two = it.replay(_plan("orb"), _bars(BREAK), prev_close=100.0)
    three = it.replay(_plan("orb"), _bars(BREAK), prev_close=100.0, tweak={"rr": 3.0})
    risk = two["entry"] - two["stop"]
    assert two["target"] == pytest.approx(two["entry"] + 2 * risk)
    assert three["target"] == pytest.approx(three["entry"] + 3 * risk)


def test_no_entry_after_last_entry():
    late = _flat_open() + [(100.0, 100.4, 99.6, 100.0)] * 105 + [(100.4, 100.9, 100.3, 100.8)]   # break at 11:15
    assert it.replay(_plan("orb"), _bars(late), prev_close=100.0)["entry_time"] == "11:15"
    assert it.replay(_plan("orb"), _bars(late), prev_close=100.0, tweak={"last_entry": "11:00"})["status"] == "not_triggered"


def test_breakeven_moves_the_stop_from_the_next_bar():
    path = BREAK + [(100.8, 101.7, 100.8, 101.6), (101.5, 101.5, 99.4, 99.6)]   # +1R reached, then a fall through the old stop
    plain = it.replay(_plan("orb"), _bars(path), prev_close=100.0)
    be = it.replay(_plan("orb"), _bars(path), prev_close=100.0, tweak={"breakeven": True})
    assert plain["status"] == "stop" and plain["r"] < -0.9
    assert be["status"] == "stop" and be["exit"] == pytest.approx(be["entry"] * (1 - it.SLIPPAGE)) and be["r"] > -0.2


def test_breakeven_same_bar_touching_both_counts_the_old_stop():
    path = BREAK + [(100.8, 101.7, 99.4, 99.6)]                                 # one bar reaches +1R and the old stop
    be = it.replay(_plan("orb"), _bars(path), prev_close=100.0, tweak={"breakeven": True})
    assert be["status"] == "stop" and be["r"] < -0.9


def test_ok_mask_blocks_entries():
    ok = np.zeros(len(_bars(BREAK)), dtype=bool)
    assert it.replay(_plan("orb"), _bars(BREAK), prev_close=100.0, tweak={"ok": ok})["status"] == "not_triggered"


def test_r_gross_adds_back_charges():
    r = it.replay(_plan("orb"), _bars(BREAK + [(101, 103, 101, 102.9)]), prev_close=100.0)
    assert r["r_gross"] - r["r"] == pytest.approx(r["costs"] / (r["qty"] * (r["entry"] - r["stop"])))


def test_short_tweaks_are_mirrored():
    path = _flat_open() + [(99.6, 99.7, 99.1, 99.2), (99.2, 99.2, 98.3, 98.4), (98.5, 100.6, 98.5, 100.5)]
    plain = it.replay(_splan("orb_s"), _bars(path), prev_close=100.0)
    be = it.replay(_splan("orb_s"), _bars(path), prev_close=100.0, tweak={"breakeven": True, "rr": 3.0})
    assert plain["r"] < -0.9 and be["r"] > -0.2 and "r_gross" in be


def test_orb30_uses_the_first_30_minutes_as_the_range():
    path = _flat_open() + [(100.4, 101.0, 100.3, 100.9)] + [(100.9, 100.95, 100.5, 100.9)] * 14 + [(100.9, 101.3, 100.8, 101.2)]
    p = _plan("orb") | {"not_before": "09:45"}
    r = it.replay(p, _bars(path), prev_close=100.0)
    assert r["entry_time"] == "09:45" and r["entry"] == pytest.approx(101.0 * (1 + it.SLIPPAGE))   # above 9:15-9:44's high


# ---- Door 2: 3R practice plans (Plan 21)

def test_plans_rr_sets_the_target():
    d = _daily(last={"high": 103.0})
    p3 = next(p for p in it.plans("ABC", d, 1_000_000, rr=3.0) if p["strategy"] == "pdh")
    assert p3["rr"] == 3.0 and p3["target"] == round(p3["level"] + 3 * (p3["level"] - p3["stop"]), 2)
    p2 = _plan("pdh", d)
    assert p2["rr"] == 2.0 and p2["target"] == round(p2["level"] + 2 * (p2["level"] - p2["stop"]), 2)
