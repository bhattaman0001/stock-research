from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from stock_research import market_data, portfolio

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


def test_a_breakout_above_the_opening_range_and_vwap_is_good_for_intraday_with_a_quantity():
    i = portfolio.intraday_setup(quote([100, 100.5, 100.2] + list(np.linspace(101, 103, 30))), daily_atr=3.0, trend="uptrend", capital=100000)
    assert i["level"] == 2 and i["decision"] == "Good day to trade" and i["qty"] > 0 and i["stop"] < i["entry"] < i["target"]
    assert i["worst_loss"] <= 100000 * 0.05 + 1 and i["qty"] * i["entry"] <= 100000          # low (the default): at most 5% of the money


def test_a_fall_below_the_opening_range_is_not_good_for_intraday_buying():
    i = portfolio.intraday_setup(quote([100, 100.5, 100.2] + list(np.linspace(99.5, 97, 30))), daily_atr=3.0, trend="downtrend", capital=100000)
    assert i["level"] == -2 and i["qty"] == 0 and "broke below the first 15 minutes' low" in " ".join(i["why"])


@pytest.mark.parametrize("bars, time_, note", [([100, 100.4], "09:24", "first 15 minutes are not over"),
                                               ([100, 100.5, 100.2] + [102] * 60, "14:50", "after 14:45")])
def test_too_early_or_too_late_is_never_a_buy(bars, time_, note):
    i = portfolio.intraday_setup(quote(bars, time_=time_), daily_atr=3.0, trend="uptrend", capital=100000)
    assert i["level"] <= 0 and i["qty"] == 0 and any(note in n for n in i["notes"])


def test_after_the_close_it_is_a_reading_of_the_last_session_not_a_trade():
    i = portfolio.intraday_setup(quote([100, 100.5, 100.2] + list(np.linspace(101, 103, 30)), session="last"), daily_atr=3.0, trend="uptrend", capital=100000)
    assert i["qty"] == 0 and any("market is closed" in n for n in i["notes"])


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
    at.chat_input(key="chat_input").set_value("ABC").run()
    assert not at.exception and "Live · 12:00 IST" in " ".join(m.value for m in at.markdown)
    q["session"] = "last"
    app._quote.clear()
    at.run()
    assert "Market closed · last session Tue 22 Dec" in " ".join(m.value for m in at.markdown)


def test_the_intraday_chart_shows_plain_named_levels_and_the_time_rules(monkeypatch):
    from stock_research import app
    idx = pd.date_range("2026-12-22 09:15", periods=60, freq="5min")
    b = pd.DataFrame({"open": np.linspace(100, 104, 60), "high": np.linspace(100.5, 104.5, 60), "low": np.linspace(99.5, 103.5, 60),
                      "close": np.linspace(100.2, 104.2, 60), "volume": 1e4}, index=idx)
    fake = lambda s: {"bars": b}
    fake.clear = lambda: None                                  # stands in for st.cache_data's clear(), used by a shared fixture
    monkeypatch.setattr(app, "_quote", fake)
    fig, key = app.intraday_chart("X", {"vwap": 102, "or_low": 99.5, "or_high": 100.8, "stop": 102.5, "entry": 104.2, "target": 106.7})
    assert [k["What"] for k in key] == ["Today's average price", "First 15 minutes", "Too late for a new trade", "Buy near",
                                        "Exit if it trades below", "Take profit at"]
    _, quiet = app.intraday_chart("X", {"vwap": 102, "or_low": 99.5, "or_high": 100.8, "stop": None, "entry": 104.2, "target": None})
    assert len(quiet) == 3                                     # no trade today: only the day's reference points, no buy/exit circles


@pytest.mark.parametrize("hm, expect", [((9, 20), "Wait till 09:30"), ((12, 15), "2h 30m"), ((15, 0), "Too late today")])
def test_time_left_for_a_new_intraday_trade(monkeypatch, hm, expect):
    from stock_research import app, market_data
    now = datetime(2026, 12, 22, *hm, tzinfo=market_data.IST)
    monkeypatch.setattr(market_data, "status", lambda now_=None: {"state": "open", "now": now, "text": "Market open."})
    assert app._time_left()[0] == expect


def test_the_intraday_call_never_contradicts_itself():
    from stock_research import app
    base = {"level": 2, "decision": "Good day to trade", "qty": 0, "entry": 1041.1, "notes": [], "session": "last"}
    head, line, badge = app.intraday_call(base)
    assert head == "Market closed: no trade now" and "looked good" in line and badge.startswith("Last session:")
    head, line, _ = app.intraday_call(base | {"session": "live", "qty": 4})
    assert head == "Buy 4 shares now" and "15:15" in line
    head, line, _ = app.intraday_call(base | {"session": "live", "notes": ["Not even 1 share fits: ... You would need about ₹7,100 for 1 share, or a higher risk level."]})
    assert head == "Good day, but not enough money" and "₹7,100" in line
    assert app.intraday_call(base | {"session": "live", "level": -1})[0] == "Skip intraday today"
