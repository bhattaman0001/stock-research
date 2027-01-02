"""Years of intraday history in a separate bars.db (Plan 19)."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import config, history, intraday


def _day(d, price=100.0, n=75):
    idx = pd.date_range(f"{d} 09:15", periods=n, freq="5min")
    c = price + np.arange(n) * 0.05
    return pd.DataFrame({"open": c, "high": c + 0.1, "low": c - 0.1, "close": c + 0.02, "volume": 1000.0}, index=idx)


def test_save_and_load_round_trip_exactly():
    b = _day("2021-03-01", 1263.3)
    history.save("INFY", date(2021, 3, 1), "aeron7", b)
    got = history.load("INFY")
    pd.testing.assert_frame_equal(got, b, check_freq=False)


def test_tests_never_touch_the_real_bars_db():
    assert config.BARS_DB != config.DATA_DIR / "bars.db" or "tmp" in str(config.BARS_DB)


def test_load_5m_joins_history_and_saved_days_in_order():
    history.save("INFY", date(2021, 3, 1), "aeron7", _day("2021-03-01", 1263.0))
    intraday.save_5m("INFY", get=lambda s: _day("2026-12-30", 1600.0))
    df = intraday.load_5m("INFY")
    assert sorted(set(df.index.date)) == [date(2021, 3, 1), date(2026, 12, 30)] and df.index.is_monotonic_increasing


def test_on_a_shared_day_the_apps_own_bars_win():
    history.save("INFY", date(2026, 12, 30), "aeron7", _day("2026-12-30", 1.0))
    intraday.save_5m("INFY", get=lambda s: _day("2026-12-30", 1600.0))
    df = intraday.load_5m("INFY")
    assert len(df) == 75 and df["open"].iloc[0] == 1600.0


def test_load_5m_unchanged_without_history():
    intraday.save_5m("INFY", get=lambda s: _day("2026-12-30", 1600.0))
    pd.testing.assert_frame_equal(intraday.load_5m("INFY"), _day("2026-12-30", 1600.0), check_freq=False)
