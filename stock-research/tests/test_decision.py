import numpy as np
import pandas as pd

from stock_research import portfolio


def prices(n=260, start=100.0, drift=0.0):
    rng = np.random.default_rng(1)
    close = start * np.cumprod(1 + drift + rng.normal(0, 0.01, n))
    idx = pd.bdate_range("2025-11-01", periods=n)
    return pd.DataFrame({"open": close * 0.995, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e5}, index=idx)


def card(trend="uptrend", rsi=55, price=100.0, sup=97.0, res=112.0, score=75, flags=(), strength="moderate", bias="bullish", pos=0.5):
    snap = {"as_of": "2026-12-22", "close": price, "trend": trend, "strength": strength, "momentum_bias": bias, "rsi14": rsi, "atr14": 2.0,
            "levels": {"support": [{"level": sup, "touches": 4}], "resistance": [{"level": res, "touches": 3}]}}
    return {"symbol": "ABC", "snap": snap, "facts": {"pos52": pos, "low52": 80.0, "high52": 120.0}, "quality": {"score": score}, "flags": list(flags)}


def test_a_healthy_uptrend_at_support_is_a_buy_with_a_sized_quantity():
    s = portfolio.share_setup(card(price=98.0, sup=97.0), capital=500000, tolerance="moderate", df=prices())
    m = s["horizons"]["medium"]
    assert m["level"] >= 1 and m["qty"] > 0 and m["stop"] < 98 and m["target"] > 98
    assert m["worst_loss"] <= 500000 * 0.10 + 1 and m["qty"] * m["entry"] <= 500000   # medium: at most 10% of this money lost, never more than it buys
    assert s["zones"]["buy_low"] == 97.0 and any("floor" in x for x in s["no_sell"])


def test_an_overheated_downtrend_under_resistance_says_avoid_and_sells_half_of_a_holding():
    s = portfolio.share_setup(card(trend="downtrend", rsi=78, price=110.5, sup=90.0, res=111.5, score=40, flags=("a", "b"), bias="bearish"),
                              capital=500000, held=100, df=prices())
    short = s["horizons"]["short"]
    assert short["level"] == -2 and short["decision"] == "Don't buy now" and short["qty"] == 0 and short["planned_qty"] >= 0
    assert short["sell_qty"] == 50 and short["hold_decision"] == "Sell some"
    assert len(s["no_buy"]) >= 4 and not s["no_sell"]


def test_little_room_to_the_ceiling_downgrades_the_short_term_only():
    s = portfolio.share_setup(card(price=100.0, sup=97.5, res=101.0), df=prices())
    assert any("little room" in w for w in s["horizons"]["short"]["why"]) and not any("little room" in w for w in s["horizons"]["long"]["why"])


def test_the_long_term_leans_on_the_business_more_than_the_chart():
    weak_business = portfolio.share_setup(card(score=30, flags=("a", "b", "c")), df=prices())
    assert weak_business["horizons"]["long"]["score"] < weak_business["horizons"]["short"]["score"]


def test_candle_patterns_are_found_explained_and_fed_to_the_model():
    df = prices()
    df.iloc[-3, df.columns.get_loc("open")], df.iloc[-3, df.columns.get_loc("close")] = 101.0, 99.0      # a falling day...
    df.iloc[-2, df.columns.get_loc("open")], df.iloc[-2, df.columns.get_loc("close")] = 98.5, 101.5      # ...swallowed by a rising one
    s = portfolio.share_setup(card(), held=10, df=df)
    assert any(p["name"] == "bullish engulfing" and p["dir"] == 1 for p in s["patterns"])
    lines = portfolio.setup_lines(s)
    assert lines[0].startswith("Decision rules (Python, fixed") and any(l.startswith("About 3 months:") for l in lines)
    assert any("for your 10 shares" in l for l in lines) and any(l.startswith("Candle pattern on") for l in lines)


def test_no_snapshot_means_no_panel():
    assert portfolio.share_setup({"symbol": "X", "snap": {}}) is None


def test_the_screen_shows_the_decision_panel_and_quantities_follow_your_capital(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from stock_research import assistant, market_data, products, research
    df = prices()
    base = card(price=98.0, sup=97.0)
    full = base | {"name": "Abc Ltd", "kind": "stock", "sector": "IT", "note": "", "steps": [], "gauges": [], "headlines": [], "buy": [], "sell": [],
                   "stats": [], "holding": {"range": "about 1 year", "why": []}, "made": "2026-12-22",
                   "facts": base["facts"] | {"as_of": "22 Dec 2026", "open": 97.5, "close": 98.0, "prev_close": 97.0, "change_pct": 1.0, "return1y": 0.1, "max_drawdown1y": -0.1}}
    monkeypatch.setattr(market_data, "load_prices", lambda symbol, *a, **k: df)
    monkeypatch.setattr(research, "analyse_listed", lambda sym, name, kind, info=None, progress=None: full | {"setup": portfolio.share_setup(full, df=df)})
    monkeypatch.setattr(market_data, "search_listed", lambda q: [{"symbol": "ABC", "name": "Abc Ltd", "kind": "stock", "exchange": "NSE", "quote_type": "EQUITY"}])
    monkeypatch.setattr(products, "search_funds", lambda q: [])
    monkeypatch.setattr(assistant, "chat_models", lambda: ["gemma4:12b"])
    at = AppTest.from_string("from stock_research import app\napp.page_home()", default_timeout=30).run()
    at.chat_input(key="chat_input").set_value("ABC").run()
    text = " ".join(m.value for m in at.markdown)
    assert not at.exception and any("Should you buy, and how many?" in e.label for e in at.expander) and "When not to sell" not in text
    assert any("Planned for" in c.value for c in at.caption) and at.segmented_control(key="hz_0").value == "medium"
    plan = lambda: [m.value for m in at.markdown if m.value.startswith(("**Your plan", "**If you buy"))]
    first = plan()
    assert at.number_input(key="budget_inv_0").value == 50000                                 # ₹50,000 by default
    at.number_input(key="budget_inv_0").set_value(2000000)
    assert plan() == first                                                             # nothing changes until Analyse
    at.get("form_submit_button")[0].click().run()
    assert not at.exception and plan() != first                                       # a bigger budget, a bigger plan
    at.segmented_control(key="hz_0").set_value("long").run()
    assert not at.exception and plan()                                                # another time frame, its own plan


def test_a_new_listing_gets_an_intraday_reading_and_an_explanation_instead_of_a_blank_panel():
    import numpy as np
    from stock_research import portfolio
    idx = pd.date_range("2026-12-22 09:15", periods=40, freq="5min")
    bars = pd.DataFrame({"open": np.linspace(170, 178, 40), "high": np.linspace(171, 179, 40), "low": np.linspace(169, 177, 40),
                         "close": np.linspace(170.5, 178.5, 40), "volume": 1e5}, index=idx)
    quote = {"symbol": "NEW", "session": "last", "date": pd.Timestamp("2026-12-22").date(), "time": "15:29", "price": 178.5, "open": 170.0,
             "high": 179.0, "low": 169.0, "volume": 4e6, "prev_close": 169.0, "change_pct": 5.6, "bars": bars}
    daily = pd.DataFrame({"open": [178.6, 171.0], "high": [185.0, 184.3], "low": [168.4, 166.5], "close": [171.3, 168.4], "volume": [4e7, 5e7]},
                         index=pd.to_datetime(["2026-12-21", "2026-12-22"]))
    setup = portfolio.share_setup({"symbol": "NEW", "snap": {}, "facts": {}}, df=daily, quote=quote)
    assert setup and setup["intraday"] and setup["horizons"] == {} and "Only 2 trading days" in setup["young"]
    assert any("New listing" in n for n in setup["intraday"]["notes"]) and any("Only 2 trading days" in l for l in portfolio.setup_lines(setup))


def test_a_candle_pattern_line_can_be_shown_up_close(monkeypatch):
    from stock_research import app, market_data
    df = prices()
    monkeypatch.setattr(market_data, "load_prices", lambda symbol, *a, **k: df)
    day = str(df.index[-3].date())
    setup = {"as_of": str(df.index[-1].date()), "patterns": [
        {"date": str(df.index[-40].date()), "name": "bearish engulfing", "dir": -1, "meaning": "old", "high": 1.0, "low": 1.0},
        {"date": day, "name": "bearish engulfing", "dir": -1, "meaning": "sellers took control", "high": float(df.high.iloc[-3]), "low": float(df.low.iloc[-3])},
        {"date": day, "name": "hammer", "dir": 1, "meaning": "rising", "high": 1.0, "low": 1.0}]}
    recent = app._recent_patterns(setup, -1)
    assert [p["date"] for p in recent] == [day]                                   # only the falling one from the last two weeks
    fig = app.pattern_chart("ABC", recent[0])
    assert len(fig.data) == 1 and len(fig.layout.shapes) == 1 and "2 candles" in fig.layout.annotations[0].text
    assert "bigger red one" in app.PATTERN_LOOK["bearish engulfing"]


def test_the_rules_reasons_read_as_plain_good_and_bad_points():
    from stock_research import app
    good, bad = app.plain_reasons(["uptrend", "falling candle pattern", "under resistance ₹1,109", "healthy business (98/100)",
                                   "little room to the next ceiling (reward/risk 1.3)"])
    assert good == ["the price has been going up for months", "the company itself is strong (98 out of 100)"]
    assert bad == ["the last few days' candles hint at sellers taking over", "it is just under ₹1,109, a price it turned down from before",
                   "not much room to rise before the price usually turns down"]
