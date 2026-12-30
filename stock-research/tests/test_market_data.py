

def test_update_refetches_the_last_stored_day(monkeypatch):
    """A day stored during market hours is only part of the day: the next update fetches it again, so the full day replaces it."""
    import pandas as pd
    from datetime import date
    from stock_research import market_data
    asked = []
    monkeypatch.setattr(market_data, "last_date", lambda s: pd.Timestamp("2026-12-29"))
    monkeypatch.setattr(market_data, "_download", lambda s, start: asked.append(start) or pd.DataFrame())
    monkeypatch.setattr(market_data, "upsert_prices", lambda s, df: 0)
    market_data.update_prices("ITC")
    assert asked == [date(2026, 12, 29)]
