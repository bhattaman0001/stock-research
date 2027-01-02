from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from tests.test_home import full
from stock_research import market_data

IST = market_data.IST


def minute_bars(day="2026-12-22", n=180, start=100.0, step=0.01):
    idx = pd.date_range(f"{day} 09:15", periods=n, freq="1min", tz=IST)
    close = start + np.arange(n) * step
    return pd.DataFrame({"Open": close - 0.02, "High": close + 0.05, "Low": close - 0.05, "Close": close, "Volume": 1000.0}, index=idx)


def fake_history(minutes, prev_close=99.0, day="2026-12-22"):
    def get(symbol, period, interval):
        if interval == "1m":
            return minutes
        idx = pd.DatetimeIndex([pd.Timestamp("2026-12-19"), pd.Timestamp(day)])
        return pd.DataFrame({"Close": [prev_close, float(minutes["Close"].iloc[-1])]}, index=idx)
    return get


def test_a_live_quote_reads_the_latest_minute_and_the_previous_close():
    q = market_data.live_quote("ABC", history=fake_history(minute_bars()), now=datetime(2026, 12, 22, 12, 15, tzinfo=IST))
    assert q["session"] == "live" and q["time"] == "12:14" and q["open"] == pytest.approx(99.98) and q["prev_close"] == 99.0
    assert q["change_pct"] == pytest.approx((q["price"] / 99 - 1) * 100) and len(q["bars"]) == 36          # 180 minutes -> 36 five-minute bars


def test_when_closed_the_quote_is_the_last_session_with_its_date():
    q = market_data.live_quote("ABC", history=fake_history(minute_bars(day="2026-12-19"), day="2026-12-19"),
                               now=datetime(2026, 12, 20, 11, 0, tzinfo=IST))           # a Sunday
    assert q["session"] == "last" and str(q["date"]) == "2026-12-19"


def quote(prices, session="live", time_="12:00"):
    idx = pd.date_range("2026-12-22 09:15", periods=len(prices), freq="5min", tz=IST)
    p = np.array(prices, dtype=float)
    bars = pd.DataFrame({"open": p, "high": p + 0.2, "low": p - 0.2, "close": p, "volume": 1000.0}, index=idx)
    return {"bars": bars, "price": p[-1], "high": bars["high"].max(), "low": bars["low"].min(), "session": session, "time": time_,
            "date": pd.Timestamp("2026-12-22").date(), "volume": bars["volume"].sum()}


def test_the_screen_says_live_or_last_session_clearly(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from stock_research import app, assistant, products, research
    from tests.test_home import card
    q = quote([100, 100.5, 100.2] + list(np.linspace(101, 103, 30)))
    q.update(symbol="ABC", open=100.0, prev_close=99.0, change_pct=4.0)
    monkeypatch.setattr(market_data, "live_quote", lambda symbol, *a, **k: q)
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: card(kind) | {"symbol": sym, "name": name})
    monkeypatch.setattr(market_data, "search_listed", lambda q_: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(products, "search_funds", lambda q_: [])
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    at = AppTest.from_string("from stock_research import app\napp.page_home()", default_timeout=30).run()
    at.selectbox(key="inv_type").set_value("share"); at.chat_input(key="chat_input").set_value("ABC").run(); full(at)
    assert not at.exception and "Live · 12:00 IST" in " ".join(m.value for m in at.markdown)
    q["session"] = "last"
    app._quote.clear()
    at.run()
    assert "Market closed · last session Tue 22 Dec" in " ".join(m.value for m in at.markdown)

