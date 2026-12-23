import threading
import time

import numpy as np
import pandas as pd
import pytest

from stock_research import research


def series(n=900, drift=0.0006, seed=1):
    rng = np.random.default_rng(seed)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(drift, 0.01, n))), index=pd.bdate_range("2021-01-01", periods=n))


def ohlc(close: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"open": close * 0.999, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1000.0})


def test_holding_stats_look_backwards_over_every_start_day():
    stats = research.holding_stats(pd.Series(np.linspace(100, 200, 800)))        # always rising
    assert [s["horizon"] for s in stats] == ["1 month", "3 months", "6 months", "1 year"]       # 3 years needs more history than exists
    assert all(s["positive"] == 1.0 and s["median"] > 0 for s in stats)
    assert research.holding_stats(pd.Series(range(100))) == []


def test_the_holding_range_names_the_horizons_that_paid_off_often_enough():
    stats = [{"horizon": "1 month", "days": 21, "positive": 0.5, "median": 0.0, "bad_case": -0.1, "windows": 9},
             {"horizon": "6 months", "days": 126, "positive": 0.7, "median": 0.04, "bad_case": -0.1, "windows": 9},
             {"horizon": "1 year", "days": 252, "positive": 0.8, "median": 0.09, "bad_case": -0.1, "windows": 9}]
    h = research.choose_holding(stats, 70, 0, "uptrend")
    assert h["range"] == "about 6 months to 1 year" and any("strong" in w for w in h["why"])
    weak = research.choose_holding(stats, 30, 3, "downtrend")
    assert any("weak" in w for w in weak["why"]) and any("3 warnings" in w for w in weak["why"]) and any("falling trend" in w for w in weak["why"])


def test_when_no_horizon_pays_off_often_it_says_so_instead_of_picking_one():
    stats = [{"horizon": "1 year", "days": 252, "positive": 0.4, "median": -0.02, "bad_case": -0.3, "windows": 9}]
    assert research.choose_holding(stats, None, 0, None)["range"] == "no period stands out"
    assert research.choose_holding([], None, 0, None)["range"] == "not enough history"


def test_price_facts_include_the_open_close_and_where_the_year_range_sits():
    f = research.price_facts(ohlc(series()))
    assert f["open"] < f["close"] * 1.01 and 0 <= f["pos52"] <= 1 and f["max_drawdown1y"] <= 0 and "return1y" in f
    assert research.price_facts(ohlc(series(1))) == {}


def snap(**kw):
    return {"trend": "uptrend", "rsi14": 55.0, "volatility_pct": 2.0, **kw}


def by_q(view):
    return {q["q"]: q for q in view}


FACTS = {"pos52": 0.95, "low52": 80.0, "high52": 130.0, "return1y": 0.3, "max_drawdown1y": -0.4}


def test_the_buyer_and_the_seller_are_asked_different_questions():
    args = (FACTS, snap(), "stock", {"score": 72.0}, [], {"roe": 0.25}, [{"tone": "positive"}])
    buy, sell = research.buy_view(*args), research.sell_view(*args, stats=[])
    assert set(by_q(buy)).isdisjoint(by_q(sell))
    assert {"Is it a good business?", "Is the price fair?", "Which way is the price heading?", "What could go wrong?"} == set(by_q(buy))
    assert {"Has it already gone up a lot?", "What would you give up by selling?", "What does selling cost?"} <= set(by_q(sell))


def test_the_same_facts_read_differently_on_each_path():
    """A strong, high-priced, rising stock: a buyer is told to be careful about the price; a seller is told it has run up but the trend and business are still good."""
    args = (FACTS, snap(), "stock", {"score": 72.0}, [], {"roe": 0.25, "debt_equity": 0.1}, [])
    buy, sell = by_q(research.buy_view(*args)), by_q(research.sell_view(*args, stats=[]))
    assert buy["Is it a good business?"]["light"] == "pro" and "owes very little" in buy["Is it a good business?"]["answer"]
    assert buy["Is the price fair?"]["light"] == "con" and "95%" in buy["Is the price fair?"]["answer"]
    assert sell["Has it already gone up a lot?"]["light"] == "pro" and "up 30%" in sell["Has it already gone up a lot?"]["answer"]
    assert sell["Is the price turning against it?"]["light"] == "con"                    # still climbing: a reason to stay
    assert sell["Is something wrong with the business?"]["light"] == "con"
    assert sell["What would you give up by selling?"]["light"] == "con"


def test_a_weak_falling_stock_points_the_other_way():
    args = ({"pos52": 0.1, "low52": 80.0, "high52": 130.0, "return1y": -0.3, "max_drawdown1y": -0.4}, snap(trend="downtrend", rsi14=22.0, volatility_pct=5.0), "stock",
            {"score": 30.0}, ["debt/equity above 1.0"], {}, [{"tone": "negative"}, {"tone": "negative"}])
    buy, sell = by_q(research.buy_view(*args)), by_q(research.sell_view(*args, stats=[]))
    assert buy["Is it a good business?"]["light"] == "con" and "borrowed more money than the owners put in" in buy["Is it a good business?"]["answer"]
    assert buy["Which way is the price heading?"]["light"] == "con" and "fell very quickly" in buy["Which way is the price heading?"]["answer"]
    assert buy["What could go wrong?"]["light"] == "con" and "jumps around" in buy["What could go wrong?"]["answer"]
    assert sell["Is the price turning against it?"]["light"] == "pro" and sell["Is something wrong with the business?"]["light"] == "pro"
    assert sell["Has it already gone up a lot?"]["light"] == "neutral" and "lock in a loss" in sell["Has it already gone up a lot?"]["answer"]


def test_selling_costs_are_worked_out_in_rupees_and_a_bad_stretch_is_described():
    stats = [{"horizon": "3 months", "days": 63, "windows": 9, "positive": 0.6, "median": 0.02, "bad_case": -0.15}]
    sell = by_q(research.sell_view(FACTS, snap(), "etf", {}, [], {}, [], stats))
    assert "₹50,000" in sell["What does selling cost?"]["answer"] and "₹" in sell["What does selling cost?"]["answer"].split("about ")[1]
    assert "15% lower or worse" in sell["What does a bad stretch look like?"]["answer"]
    assert "Is something wrong with the business?" not in sell                          # a fund has no business statements


def test_every_question_has_a_valid_tag_and_plain_answer():
    args = (FACTS, snap(), "stock", {"score": 50.0}, ["occupancy below 90%"], {}, [])
    for q in research.buy_view(*args) + research.sell_view(*args, stats=[]):
        assert q["light"] in ("pro", "con", "neutral") and len(q["answer"]) > 20
    assert "RSI" not in " ".join(q["answer"] for q in research.buy_view(*args))


def test_gauges_carry_a_bar_only_where_the_scoring_table_has_a_good_and_bad_mark():
    rows = [{"metric": "roe", "value": 0.125, "basis": "FY2026-03-31", "computed_at": "2026-12-01"},
            {"metric": "pe", "value": 22.0, "basis": "latest snapshot", "computed_at": "2026-12-01"}]
    g = {x["metric"]: x for x in research.gauges(rows, "stock")}
    assert g["roe"]["frac"] == pytest.approx(0.5) and g["roe"]["value_text"] == "12.5%" and "tea stall" in g["roe"]["help"]
    assert g["roe"]["label"] == "Profit made on the owners' money" and g["roe"]["group"] == "Does it make money?" and g["roe"]["word"] == "Okay"
    assert g["pe"]["frac"] is None and g["pe"]["word"] == "" and g["pe"]["period"].startswith("As of")


def test_fetch_runs_the_sources_at_the_same_time(monkeypatch):
    barrier = threading.Barrier(3, timeout=3)          # all three calls must be in flight together or this raises
    def source(*a):
        barrier.wait()
        return 1
    monkeypatch.setattr(research.market_data, "update_prices", source)
    monkeypatch.setattr(research.news, "google_news", source)
    monkeypatch.setattr(research.fundamentals, "fetch_fundamentals", source)
    monkeypatch.setattr(research, "_fundamentals_fresh", lambda s: False)
    seen_threads = []
    out = research.fetch("ABC", "Abc", "stock", progress=lambda r: seen_threads.append(threading.current_thread()))
    assert sorted(r["step"] for r in out) == ["fundamentals", "news", "prices"] and all(r["ok"] for r in out)
    assert set(seen_threads) == {threading.current_thread()}            # progress is reported from the calling thread, so it can draw on screen


def test_one_failing_source_is_reported_and_the_others_still_finish(monkeypatch):
    monkeypatch.setattr(research.market_data, "update_prices", lambda s: 3)
    monkeypatch.setattr(research.news, "google_news", lambda s, n: 1 / 0)
    monkeypatch.setattr(research, "RETRY_WAIT_S", 0)
    out = {r["step"]: r for r in research.fetch("ABC", "Abc", "etf")}
    assert out["prices"]["ok"] and not out["news"]["ok"] and "ZeroDivisionError" in out["news"]["detail"]
    assert "fundamentals" not in out                                    # an ETF has no company statements


def test_fresh_fundamentals_are_not_fetched_again(monkeypatch):
    monkeypatch.setattr(research.fundamentals, "load_metrics", lambda s: [{"computed_at": time.strftime("%Y-%m-%d")}])
    assert research._fundamentals_fresh("ABC")
    monkeypatch.setattr(research.fundamentals, "load_metrics", lambda s: [{"computed_at": "2020-01-01"}])
    assert not research._fundamentals_fresh("ABC")
    monkeypatch.setattr(research.fundamentals, "load_metrics", lambda s: [])
    assert not research._fundamentals_fresh("ABC")


def test_analyse_builds_the_whole_card_for_an_etf(monkeypatch):
    df = ohlc(series())
    monkeypatch.setattr(research, "fetch", lambda *a, **k: [{"step": "prices", "ok": True, "detail": "1 new rows", "seconds": 0.1}])
    monkeypatch.setattr(research.market_data, "load_prices", lambda s: df)
    monkeypatch.setattr(research, "headlines", lambda s, **k: [{"title": "Fund rallies", "source": "ET", "published": "2026-12-10", "tone": "positive", "url": ""}])
    card = research.analyse_listed("ABCBEES", "Abc BeES", "etf")
    assert card["gauges"] == [] and card["facts"]["close"] > 0 and card["stats"] and card["holding"]["range"] and "trades on the exchange" in card["note"]
    assert card["buy"] and card["sell"]
    lines = research.card_lines(card)
    assert any("Fund rallies" in line for line in lines) and any(l.startswith("Selling, question") for l in lines) and any(l.startswith("Buying, question") for l in lines)


def test_analyse_says_why_when_no_prices_could_be_loaded(monkeypatch):
    monkeypatch.setattr(research, "fetch", lambda *a, **k: [{"step": "prices", "ok": False, "detail": "HTTPError", "seconds": 0}])
    monkeypatch.setattr(research.market_data, "load_prices", lambda s: pd.DataFrame())
    with pytest.raises(ValueError, match="HTTPError"):
        research.analyse_listed("ZZZ", "Zzz", "stock")


def test_a_flat_year_near_the_high_does_not_read_as_up_minus_zero():
    flat = {**FACTS, "return1y": -0.003, "pos52": 0.9}
    ans = by_q(research.sell_view(flat, snap(), "etf", {}, [], {}, [], []))["Has it already gone up a lot?"]["answer"]
    assert "about the same" in ans and "-0%" not in ans and "near its 1-year high" in ans


def test_headlines_about_other_companies_are_left_out():
    name, sym = "Anthem Biosciences Limited", "ANTHEM"
    assert research.about_company("Anthem Biosciences promoter Keerthi Trust sells 0.89% stake", sym, name)
    assert not research.about_company("SanBio Company Limited 4592.T Seasonal returns chart", sym, name)
    assert not research.about_company("Biocon Limited BIOCON.BO Seasonal Returns Chart - Yahoo Finance", sym, name)
    assert not research.about_company("Akums Drugs and Pharmaceuticals NSEI:AKUMS Stock Forecast", sym, name)


def test_the_two_day_outlook_comes_from_the_shares_own_past_moves():
    import numpy as np
    from datetime import date
    idx = pd.bdate_range("2025-11-01", periods=300)
    rng = np.random.default_rng(3)
    close = 100 * np.cumprod(1 + rng.normal(0.001, 0.01, 300))
    df = pd.DataFrame({"open": close * 0.999, "close": close, "high": close * 1.01, "low": close * 0.99, "volume": 1000.0}, index=idx)
    heads = [{"tone": "positive", "published": "2026-12-20"}, {"tone": "negative", "published": "2026-12-01"}]
    o = research.two_day_outlook(df, heads, today=date(2026, 12, 23))
    moves = (df["close"].shift(-2) / df["close"] - 1).dropna().tail(250)
    assert o["samples"] == 250 and abs(o["up_share"] - (moves > 0).mean()) < 1e-12
    lo, hi = o["range50"]
    assert lo < o["price"] < hi and o["range80"][0] <= lo and o["range80"][1] >= hi       # the 8-in-10 range holds the half range
    assert o["up_days"] == 10 and abs(o["change_10d"] - (close[-1] / close[-11] - 1)) < 1e-12   # closes above opens every day here
    assert o["news"] == {"good": 1, "bad": 0, "neutral": 0}                                      # only the last 10 days' headlines
    assert research.two_day_outlook(df.tail(30)) is None                                       # too little history: no outlook
