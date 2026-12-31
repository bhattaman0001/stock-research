from datetime import date

import pandas as pd

from stock_research import market_data


def _bars(closes, end="2026-12-30"):
    idx = pd.bdate_range(end=end, periods=len(closes))
    return pd.DataFrame({"open": closes, "high": closes, "low": closes, "close": closes, "volume": 1e6}, index=idx, dtype=float)


def test_update_refetches_the_last_two_weeks(monkeypatch):
    """A day stored during market hours is only part of the day, and Yahoo may have revised the days before it: the update
    fetches the last stored day again, with two weeks before it to compare."""
    asked = []
    monkeypatch.setattr(market_data, "last_date", lambda s: pd.Timestamp("2026-12-29"))
    monkeypatch.setattr(market_data, "_download", lambda s, start: asked.append(start) or pd.DataFrame())
    monkeypatch.setattr(market_data, "upsert_prices", lambda s, df: 0)
    market_data.update_prices("ITC")
    assert asked == [date(2026, 12, 15)]


def test_unchanged_history_is_only_extended(monkeypatch):
    market_data.upsert_prices("TEST", _bars([100.0] * 30, end="2026-12-29"))
    asked = []
    monkeypatch.setattr(market_data, "_download", lambda s, start: asked.append(start) or _bars([100.0] * 12, end="2026-12-30"))
    market_data.update_prices("TEST")
    assert len(asked) == 1 and len(market_data.load_prices("TEST")) == 31


def test_a_bonus_yahoo_adjusted_afterwards_reloads_the_whole_history(monkeypatch):
    """A 3:1 bonus: Yahoo now shows every old price divided by 4, the saved ones are still the old level."""
    market_data.upsert_prices("TEST", _bars([1200.0] * 300, end="2026-12-29"))
    full = _bars([300.0] * 301, end="2026-12-30")
    asked = []
    def download(s, start):
        asked.append(start)
        return full[full.index >= pd.Timestamp(start)]
    monkeypatch.setattr(market_data, "_download", download)
    market_data.update_prices("TEST")
    c = market_data.load_prices("TEST")["close"]
    assert len(asked) == 2 and asked[1] < asked[0]                                   # the full history fetched again
    assert c.max() == 300.0 and len(c) == 301                                       # no old unadjusted price left


def test_a_failed_reload_keeps_the_saved_history(monkeypatch):
    market_data.upsert_prices("TEST", _bars([1200.0] * 300, end="2026-12-29"))
    calls = []
    def download(s, start):
        calls.append(start)
        return _bars([300.0] * 12, end="2026-12-30") if len(calls) == 1 else pd.DataFrame(columns=market_data.COLS)
    monkeypatch.setattr(market_data, "_download", download)
    market_data.update_prices("TEST")
    c = market_data.load_prices("TEST")["close"]
    assert len(c) == 300 and c.min() == 1200.0                                     # nothing lost, nothing mixed in
