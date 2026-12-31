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


def test_a_corporate_action_yahoo_never_adjusted_is_adjusted_on_load(monkeypatch):
    """A 3:1 bonus Yahoo left unadjusted: prices before the ex-date are scaled to the new level, volume the other way."""
    monkeypatch.setitem(market_data.ADJUSTMENTS, "TEST", [("2026-12-30", 0.25)])
    market_data.upsert_prices("TEST", _bars([1200.0, 1200.0, 300.0, 300.0], end="2026-12-31"))
    p = market_data.load_prices("TEST")
    assert p["close"].tolist() == [300.0, 300.0, 300.0, 300.0] and p["volume"].iat[0] == 4e6
    assert p["close"].pct_change().min() > -0.01                                    # no fake 75% fall


def test_the_known_yahoo_gaps_are_listed():
    assert dict(market_data.ADJUSTMENTS["MOTILALOFS"]) == {"2024-01-01": 0.25}
    assert set(market_data.ADJUSTMENTS) >= {"MOTILALOFS", "VEDL", "TMPV"}


def test_a_glitch_bar_that_snaps_back_is_dropped():
    """Yahoo sometimes stores a day or two at a hundredth of the price (GOLDBEES Dec 2019): those rows are left out."""
    market_data.upsert_prices("TEST", _bars([33.6] * 10 + [0.34, 0.34] + [33.65] * 10))
    c = market_data.load_prices("TEST")["close"]
    assert len(c) == 20 and c.min() > 33


def test_a_real_lasting_fall_is_kept():
    market_data.upsert_prices("TEST", _bars([36.8] * 10 + [16.15] * 10))           # YESBANK, March 2020: real
    assert market_data.load_prices("TEST")["close"].min() == 16.15


def test_a_crash_that_partly_recovers_and_the_newest_day_are_kept():
    market_data.upsert_prices("TEST", _bars([36.8] * 10 + [16.15, 21.25, 25.0] + [27.0] * 7))   # YESBANK March 2020
    assert 16.15 in market_data.load_prices("TEST")["close"].tolist()
    market_data.upsert_prices("CUP", _bars([300.0] * 10 + [198.0]))                       # a big move on the last day
    assert market_data.load_prices("CUP")["close"].iat[-1] == 198.0

