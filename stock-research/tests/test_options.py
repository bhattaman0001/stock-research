"""Buying Nifty options: settings, maths, the estimated test, live prices and paper practice."""

from datetime import date, datetime

import pandas as pd
import pytest

from stock_research import options as op


# ---- settings and maths

def test_strike_is_the_nearest_50():
    assert op.atm_strike(24013) == 24000 and op.atm_strike(24026) == 24050


def test_expiry_skips_a_week_with_under_two_trading_days_left():
    tue = date(2027, 1, 12)                                                            # a Tuesday expiry
    assert op.expiry_for(date(2027, 1, 7)) == tue                                      # Thu: Fri, Mon, Tue after today
    assert op.expiry_for(date(2027, 1, 11)) == date(2027, 1, 19)                       # Mon: only Tue after today
    assert op.expiry_for(date(2027, 1, 12)) == date(2027, 1, 19)                       # expiry day itself: next week


def test_black_scholes_matches_the_textbook_and_parity():
    c = op.bs_price(100, 100, 1.0, 0.2, "call", rate=0.05)
    p = op.bs_price(100, 100, 1.0, 0.2, "put", rate=0.05)
    assert c == pytest.approx(10.45, abs=0.01) and p == pytest.approx(5.57, abs=0.01)
    assert c - p == pytest.approx(100 - 100 * 2.718281828 ** -0.05, abs=1e-3)


def test_prices_move_the_right_way_and_decay():
    assert op.bs_price(101, 100, 0.02, 0.15, "call") > op.bs_price(100, 100, 0.02, 0.15, "call")
    assert op.bs_price(99, 100, 0.02, 0.15, "put") > op.bs_price(100, 100, 0.02, 0.15, "put")
    assert op.bs_price(100, 100, 0.01, 0.15, "call") < op.bs_price(100, 100, 0.02, 0.15, "call")


def test_charges_put_stt_on_the_sale_only():
    only_buy, only_sell = op.charges(10_000, 0), op.charges(0, 10_000)
    assert only_sell - only_buy == pytest.approx(10_000 * op.SETTINGS["STT_SELL"] - 10_000 * op.SETTINGS["STAMP_BUY"], abs=0.5)
    assert only_buy > 20


# ---- the estimated test

def test_no_move_loses_only_to_decay_and_costs():
    t = op.estimate_trade("call", date(2027, 1, 7), 14.0, 24000, 24000, "09:30", "15:15")
    assert t["pnl"] < 0 and -1 < t["r"] < 0


def test_a_good_move_pays_and_a_bad_one_loses_less_than_the_premium():
    up = op.estimate_trade("call", date(2027, 1, 7), 14.0, 24000, 24300, "09:30", "11:00")
    down = op.estimate_trade("call", date(2027, 1, 7), 14.0, 24000, 23700, "09:30", "11:00")
    put = op.estimate_trade("put", date(2027, 1, 7), 14.0, 24000, 23700, "09:30", "11:00")
    assert up["r"] > 0 and put["r"] > 0 and -1 < down["r"] < 0
    assert up["strike"] == 24000 and up["expiry"] == "2027-01-12" and up["lots"] == 1


def test_a_premium_over_the_cap_is_skipped():
    t = op.estimate_trade("call", date(2027, 1, 7), 80.0, 24000, 24000, "09:30", "15:15")   # panic-level VIX: dear options
    assert "skipped" in t


def _idx_daily(trend="up", n=90, end="2027-01-06"):
    idx = pd.bdate_range(end=end, periods=n)
    c = pd.Series([24000 + (i if trend == "up" else -i) * 20.0 for i in range(n)], index=idx)
    return pd.DataFrame({"open": c, "high": c + 100, "low": c - 100, "close": c, "volume": 1e6}, index=idx)


def _idx_bars(day, path):
    idx = pd.date_range(f"{day} 09:15", f"{day} 15:25", freq="5min")
    rows = list(path) + [path[-1]] * (len(idx) - len(path))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx).assign(volume=0.0)


def _breakout_day(day, base):
    first = [(base, base + 20, base - 20, base)] * 3                                    # 9:15-9:29 range
    return _idx_bars(day, first + [(base + 10, base + 300, base + 5, base + 290)])      # breaks up, runs 300 points


def test_estimated_test_buys_calls_on_up_days_and_is_judged():
    daily = _idx_daily("up")
    base = float(daily["close"].iat[-1])
    bars = pd.concat([_breakout_day(d.date(), base) for d in pd.bdate_range("2027-01-07", periods=6)])
    vix = pd.Series(14.0, index=daily.index)
    out = op.estimated_test(bars=bars, daily=daily, vix=vix)
    assert out["trades"] > 0 and out["days"] == 6 and out["verdict"] in ("passed", "did not help", "too few to judge")
    assert all(t["kind"] == "call" for t in out["sample"]) and max(out["per_day"].values()) <= op.SETTINGS["MAX_TRADES"]
    assert op.estimated_record()["trades"] == out["trades"]


def test_no_calls_on_a_down_trend_day():
    daily = _idx_daily("down")
    base = float(daily["close"].iat[-1])
    bars = pd.concat([_breakout_day(d.date(), base) for d in pd.bdate_range("2027-01-07", periods=3)])
    out = op.estimated_test(bars=bars, daily=daily, vix=pd.Series(14.0, index=daily.index))
    assert all(t["kind"] == "put" for t in out["sample"])


# ---- live NSE option prices

CHAIN = {"records": {"timestamp": "07-Jan-2027 10:15:00", "underlyingValue": 24012.5, "data": [
    {"strikePrice": 24000, "expiryDate": "12-Jan-2027", "CE": {"lastPrice": 152.3}, "PE": {"lastPrice": 131.0}},
    {"strikePrice": 24050, "expiryDate": "12-Jan-2027", "CE": {"lastPrice": 125.0}}]}}


def test_live_price_reads_the_chain_and_saves_it():
    assert op.live_price(date(2027, 1, 12), 24000, "call", get=lambda exp: CHAIN) == 152.3
    assert op.live_price(date(2027, 1, 12), 24000, "put", get=lambda exp: CHAIN) == 131.0
    assert len(op.saved_prices()) == 2


def test_a_missing_strike_or_a_failed_read_gives_none_never_a_guess():
    assert op.live_price(date(2027, 1, 12), 24050, "put", get=lambda exp: CHAIN) is None
    def boom(exp):
        raise ConnectionError("NSE blocked")
    assert op.live_price(date(2027, 1, 12), 24000, "call", get=boom) is None


# ---- live paper practice

def _pass_estimate(verdict="passed"):
    import json
    from contextlib import closing
    from stock_research import storage
    with closing(storage.connect(op._SCHEMA)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO options_stats VALUES ('estimated', '2027-01-06T18:00', ?)",
                     (json.dumps({"verdict": verdict, "trades": 40}),))


DAY = date(2027, 1, 7)


def _live(path, prices):
    daily = _idx_daily("up")
    base = float(daily["close"].iat[-1])
    bars = _breakout_day(DAY, base) if path == "up" else path
    asked = []
    def price_fn(expiry, strike, kind):
        asked.append((expiry, strike, kind))
        return prices.pop(0) if prices else None
    return daily, bars, price_fn, asked


def test_live_practice_is_off_until_the_estimate_passes():
    _pass_estimate("did not help")
    assert "off" in op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: _idx_daily("up"))


def test_an_up_signal_buys_a_call_at_the_live_price_and_sells_at_the_live_price():
    _pass_estimate()
    daily, bars, price_fn, asked = _live("up", [150.0, 150.0, 240.0, 240.0])          # two signals fire at 9:30
    op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: daily)
    op.tick(datetime(2027, 1, 7, 9, 36), bars_fn=lambda: bars[bars.index <= "2027-01-07 09:30"], price_fn=price_fn)
    op.tick(datetime(2027, 1, 7, 16, 0), bars_fn=lambda: bars, price_fn=price_fn)
    t = op.trades(DAY)[0]
    assert asked[0][2] == "call" and t["premium_in"] == 150.0 and t["premium_out"] == 240.0 and t["status"] == "closed"
    assert t["r"] == pytest.approx(t["pnl"] / (150.0 * op.SETTINGS["LOT"]))


def test_no_live_price_waits_and_never_fills():
    _pass_estimate()
    daily, bars, price_fn, _ = _live("up", [])
    op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: daily)
    op.tick(datetime(2027, 1, 7, 9, 36), bars_fn=lambda: bars[bars.index <= "2027-01-07 09:30"], price_fn=price_fn)
    assert op.trades(DAY) == [] and "no live price" in op.status(DAY)


def test_a_premium_over_the_cap_is_skipped_live():
    _pass_estimate()
    daily, bars, price_fn, _ = _live("up", [400.0])                                   # 400 x 65 = ₹26,000
    op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: daily)
    op.tick(datetime(2027, 1, 7, 9, 36), bars_fn=lambda: bars[bars.index <= "2027-01-07 09:30"], price_fn=price_fn)
    assert op.trades(DAY) == [] and "over ₹15,000" in op.status(DAY)


def test_at_most_two_trades_a_day():
    _pass_estimate()
    daily, bars, price_fn, _ = _live("up", [100.0, 150.0] * 5)
    op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: daily)
    for hhmm in ("09:31", "09:36", "09:41"):
        h, m = map(int, hhmm.split(":"))
        op.tick(datetime(2027, 1, 7, h, m), bars_fn=lambda: bars[bars.index <= f"2027-01-07 {hhmm}"], price_fn=price_fn)
    assert len(op.trades(DAY)) <= op.SETTINGS["MAX_TRADES"]


# ---- review fixes

def test_a_late_tick_never_buys_a_signal_that_already_came_and_went():
    _pass_estimate()
    daily, bars, price_fn, asked = _live("up", [150.0, 240.0])
    op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: daily)
    op.tick(datetime(2027, 1, 7, 14, 30), bars_fn=lambda: bars, price_fn=price_fn)      # app opened hours after the 9:30 signal
    assert op.trades(DAY) == [] and asked == [] and "missed" in op.status(DAY)


def test_a_fresh_signal_is_bought_within_its_window():
    _pass_estimate()
    daily, bars, price_fn, _ = _live("up", [150.0])
    op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: daily)
    op.tick(datetime(2027, 1, 7, 9, 36), bars_fn=lambda: bars[bars.index <= "2027-01-07 09:30"], price_fn=price_fn)
    assert op.trades(DAY)[0]["status"] == "open"


def test_an_open_trade_from_an_earlier_day_is_closed_next_time():
    _pass_estimate()
    daily, bars, price_fn, _ = _live("up", [150.0])
    op.plan_day(DAY, datetime(2027, 1, 7, 8, 0), daily_fn=lambda: daily)
    op.tick(datetime(2027, 1, 7, 9, 36), bars_fn=lambda: bars[bars.index <= "2027-01-07 09:30"], price_fn=price_fn)
    op.tick(datetime(2027, 1, 8, 10, 0), bars_fn=lambda: pd.DataFrame(), price_fn=lambda e, k, kind: 90.0)
    t = op.trades(DAY)[0]
    assert t["status"] == "closed" and t["premium_out"] == 90.0 and op.account()["open"] == 0


def test_v3_rows_with_expiry_dates_plural_are_read():
    v3 = {"records": {"data": [{"strikePrice": 24000, "expiryDates": "12-Jan-2027", "CE": {"lastPrice": 99.5}}]}}
    assert op.live_price(date(2027, 1, 12), 24000, "call", get=lambda e: v3) == 99.5


def test_nse_date_text_does_not_depend_on_the_computer_language():
    assert op.nse_date(date(2027, 1, 12)) == "12-Jan-2027"
