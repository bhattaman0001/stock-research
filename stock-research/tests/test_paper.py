"""Paper trading: every pick saved once, settled with real daily prices after the close, never edited."""

from datetime import datetime

import pandas as pd
import pytest

from stock_research import paper, technicals

DAY = "2026-12-28"                      # the signal day (Monday); fills from Tuesday


def _px(rows, start="2026-12-28"):
    """Daily OHLC from a list of (open, high, low, close); the first row is the signal day."""
    idx = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


def _pick(symbol="AAA", strategy="nr7", entry=100.0, stop=95.0, target=110.0, qty=100, hold=3):
    return {"symbol": symbol, "day": DAY, "strategy": strategy, "entry_ref": entry, "stop": stop, "target": target, "quantity": qty,
            "hold": hold}


def _settle(prices, now=datetime(2027, 1, 8, 18, 0)):
    return paper.settle(prices_fn=lambda s: prices[s], now=now)


def _trade(symbol="AAA"):
    return next(t for t in paper.trades() if t["symbol"] == symbol)


@pytest.fixture(autouse=True)
def account():
    paper.start(100_000.0)


def test_every_pick_is_recorded_once():
    assert paper.record([_pick(), _pick(strategy="vcp")]) == 2
    assert paper.record([_pick()]) == 0                                               # same share, strategy and day
    assert paper.record([_pick() | {"day": "2026-12-29"}]) == 0                       # still waiting in that strategy


def test_fill_at_next_open_with_slippage():
    paper.record([_pick()])
    _settle({"AAA": _px([(99, 101, 99, 100), (100, 103, 99, 102), (102, 104, 101, 103)])})
    t = _trade()
    assert t["status"] == "open" and t["fill_day"] == "2026-12-29" and t["fill_price"] == pytest.approx(100 * 1.0005)


@pytest.mark.parametrize("open_", [94.0, 111.0])
def test_gap_past_stop_or_target_is_skipped_without_cost(open_):
    paper.record([_pick()])
    _settle({"AAA": _px([(99, 101, 99, 100), (open_, open_ + 1, open_ - 1, open_)])})
    t = _trade()
    assert t["status"] == "skipped" and t["reason"] == "GAP_SKIP" and t["costs"] == 0 and t["pnl"] == 0


def test_stop_then_target_and_both_same_day_is_stop():
    paper.record([_pick(symbol="S"), _pick(symbol="T"), _pick(symbol="B")])
    _settle({"S": _px([(99, 101, 99, 100), (100, 101, 94, 96)]),
             "T": _px([(99, 101, 99, 100), (100, 111, 99, 110)]),
             "B": _px([(99, 101, 99, 100), (100, 111, 94, 100)])})
    assert (_trade("S")["reason"], _trade("S")["exit_price"]) == ("STOP", pytest.approx(95 * (1 - paper.SLIPPAGE)))
    assert (_trade("T")["reason"], _trade("T")["exit_price"]) == ("TARGET", 110.0)
    assert _trade("B")["reason"] == "STOP"


def test_gap_down_through_stop_fills_at_open():
    paper.record([_pick()])
    _settle({"AAA": _px([(99, 101, 99, 100), (100, 102, 99, 101), (90, 91, 88, 89)])})
    assert _trade()["reason"] == "STOP" and _trade()["exit_price"] == pytest.approx(90 * (1 - paper.SLIPPAGE))


def test_time_exit_at_close_of_last_day():
    paper.record([_pick(hold=2)])
    _settle({"AAA": _px([(99, 101, 99, 100), (100, 102, 99, 101), (101, 103, 100, 102), (102, 104, 101, 103)])})
    t = _trade()
    assert t["reason"] == "TIME" and t["exit_day"] == "2026-12-30" and t["exit_price"] == pytest.approx(102 * (1 - paper.SLIPPAGE))


def test_costs_come_off_pnl():
    paper.record([_pick()])
    _settle({"AAA": _px([(99, 101, 99, 100), (100, 111, 99, 110)])})
    t = _trade()
    fill = 100 * 1.0005
    want_costs = technicals.charges_rupees(100 * fill, 100 * 110.0)
    assert t["costs"] == pytest.approx(want_costs) and t["pnl"] == pytest.approx(100 * (110 - fill) - want_costs)


def test_settling_twice_changes_nothing():
    paper.record([_pick(), _pick(symbol="BBB")])
    px = {"AAA": _px([(99, 101, 99, 100), (100, 111, 99, 110)]), "BBB": _px([(99, 101, 99, 100), (100, 102, 99, 101)])}
    _settle(px)
    first = paper.trades()
    _settle(px)
    assert paper.trades() == first


def test_holiday_or_suspended_day_waits():
    paper.record([_pick()])
    _settle({"AAA": _px([(99, 101, 99, 100)])})                                        # no day after the signal yet
    assert _trade()["status"] == "pending"


def test_todays_bar_is_used_only_after_the_close():
    paper.record([_pick()])
    px = {"AAA": _px([(99, 101, 99, 100), (100, 102, 99, 101)])}
    _settle(px, now=datetime(2026, 12, 29, 11, 0))                                     # market still open on the fill day
    assert _trade()["status"] == "pending"
    _settle(px, now=datetime(2026, 12, 29, 16, 0))
    assert _trade()["status"] == "open"


def test_every_pick_fills_whatever_the_account_holds():
    paper.start(5_000.0)
    paper.record([_pick(qty=100), _pick(symbol="BBB", qty=100)])                     # ₹10,000 each, more than the account
    _settle({"AAA": _px([(99, 101, 99, 100), (100, 102, 99, 101)]), "BBB": _px([(99, 101, 99, 100), (100, 102, 99, 101)])})
    assert {t["status"] for t in paper.trades()} == {"open"}


def test_a_split_does_not_trigger_the_stop():
    paper.record([_pick()])
    split = _px([(49.5, 50.5, 49.5, 50), (50, 51, 49.5, 50.5)])                       # prices now adjusted for a 1:2 split
    _settle({"AAA": split})
    t = _trade()
    assert t["status"] == "open" and t["qty"] == 200 and t["stop"] == pytest.approx(47.5)


def test_account_value_adds_every_trades_profit():
    paper.record([_pick(), _pick(symbol="BBB")])
    _settle({"AAA": _px([(99, 101, 99, 100), (100, 111, 99, 110)]), "BBB": _px([(99, 101, 99, 100), (100, 102, 99, 101)])})
    a = paper.account()
    won = _trade("AAA")["pnl"]
    open_gain = 100 * (101 - 100 * 1.0005)                                             # BBB: bought at 100.05, last close 101
    assert a["start"] == 100_000 and a["realised"] == pytest.approx(won) and a["open_gain"] == pytest.approx(open_gain)
    assert a["total"] == pytest.approx(100_000 + won + open_gain) and a["in_trades"] == pytest.approx(100 * 100 * 1.0005)


# ---- review fixes

def test_a_pick_from_an_older_session_is_not_recorded():
    assert paper.record([_pick()], now=datetime(2026, 12, 29, 18, 0)) == 0           # 28th's pick after the 29th closed: too late
    assert paper.record([_pick()], now=datetime(2026, 12, 29, 9, 0)) == 1            # before the 29th opens: still on time


def test_a_split_after_the_fill_rescales_the_buy_price():
    paper.record([_pick()])
    _settle({"AAA": _px([(99, 101, 99, 100), (100, 103, 99, 102)])})
    _settle({"AAA": _px([(49.5, 50.5, 49.5, 50), (50, 51.5, 49.5, 51), (51, 52, 50.5, 51.5)])})   # later re-adjusted for a 1:2 split
    t = _trade()
    assert t["status"] == "open" and t["qty"] == 200 and t["fill_price"] == pytest.approx(50 * 1.0005)


def test_a_split_in_unadjusted_prices_is_refetched_not_a_stop():
    paper.record([_pick()])
    raw = _px([(99, 101, 99, 100), (100, 103, 99, 102), (51, 52, 50.5, 51.5)])          # day 3: the split, prices halve
    fixed = _px([(49.5, 50.5, 49.5, 50), (50, 51.5, 49.5, 51), (51, 52, 50.5, 51.5)])
    got = {"px": raw}
    paper.settle(prices_fn=lambda s: got["px"], refresh_fn=lambda s: got.update(px=fixed), now=datetime(2027, 1, 8, 18, 0))
    t = _trade()
    assert t["status"] == "open" and t["qty"] == 200


def test_starting_money_is_fixed_once_trades_exist():
    paper.record([_pick()])
    with pytest.raises(ValueError):
        paper.start(50_000.0)
