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
