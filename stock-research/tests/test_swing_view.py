"""The Swing page: Setups (today's picks with the full plan and each strategy's record), Paper trades, How did the app do."""

import json
from contextlib import closing
from datetime import datetime

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from stock_research import paper, swing_jobs, swing_setups as ss


def _period(n, mean, nifty):
    return {"n": n, "win": 0.4, "median": -0.01, "mean": mean, "p10": -0.05, "p90": 0.07, "days": 5.0, "nifty_median": nifty,
            "nifty_mean": nifty}


def _stats():
    with closing(swing_jobs._connect()) as conn, conn:
        for s in ss.STRATEGIES:
            for h in ss.HOLDS:
                st = {"periods": {"2016–2022": _period(400, -0.004, 0.001), "2023–today": _period(120, -0.003, 0.001)}, "edge": False, "shown": True}
                conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (f"setup:{s}|{h}", "2026-12-30T18:00:00", json.dumps(st)))


PICK = {"symbol": "ITC", "day": "2026-12-30", "strategy": "nr7", "rs": 0.9, "entry_ref": 400.0, "stop": 390.0, "target": 420.0, "rr": 2.0,
        "quantity": 100, "at_risk": 1000.0, "hold": 10}


def _picks(*ps):
    with closing(swing_jobs._connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO swing_picks VALUES (?, ?, ?, ?)", [(p["day"], p["symbol"], p["strategy"], json.dumps(p)) for p in ps])


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    from stock_research import swing_view
    monkeypatch.setattr(paper, "settle", lambda prices_fn=None, now=None, refresh_fn=None: {"filled": 0, "closed": 0, "skipped": 0})
    monkeypatch.setattr(swing_view, "_now", lambda: datetime(2026, 12, 30, 16, 0))
    monkeypatch.setattr(swing_view, "_update_open", lambda: None)
    monkeypatch.setattr(swing_view, "_tested_frames", lambda: ({}, pd.Series(dtype=float)))


def _app():
    def run():
        from stock_research import swing_view
        swing_view.render_swing()
    return AppTest.from_function(run, default_timeout=30)


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])


def test_setups_table_has_the_full_plan_and_copy():
    _stats(); _picks(PICK)
    at = _app().run()
    assert not at.exception
    df = at.dataframe[0].value
    assert {"Share", "Strategy", "Entry", "Stop", "Target", "Reward:risk", "Time limit", "Quantity", "₹ at risk", "Average (2023–)",
            "Edge"} <= set(df.columns)
    assert df["Share"].iloc[0] == "ITC" and df["Strategy"].iloc[0] == ss.NAMES["nr7"]


def test_the_old_six_no_longer_add_paper_trades_but_old_ones_still_settle(monkeypatch):
    _stats(); _picks(PICK, PICK | {"symbol": "TCS"})
    paper.record([PICK | {"day": "2026-12-29"}], now=datetime(2026, 12, 29, 18, 0))       # a trade from before the stop
    at = _app().run()
    assert [(t["symbol"], t["day"]) for t in paper.trades()] == [("ITC", "2026-12-29")]
    assert "no longer saved as paper trades" in _text(at)


def test_find_todays_setups_saves_no_paper_trades(monkeypatch):
    from tests.test_swing_setups import _frame, _nr7_last
    monkeypatch.setattr(paper, "record", lambda *a, **k: pytest.fail("the old six must not add paper trades"))
    swing_jobs.setups_backtest(frames={"AAA": _nr7_last(_frame()), "BBB": _frame(step=0.1, seed=3)}, nifty=_frame(seed=9)["close"])
    assert swing_jobs.picks()                                                       # today's setups are still found and shown


def test_paper_tab_is_marked_and_separate_from_holdings():
    _stats(); _picks(PICK)
    at = _app().run()
    t = _text(at)
    assert "PAPER" in t and "not your real holdings" in t.lower()
    assert any(b.key == "paper_settle" for b in at.button)


def test_report_compares_with_nifty_and_marks_too_few():
    _stats(); _picks(PICK)
    paper.record([PICK])
    with closing(paper._connect()) as conn, conn:
        conn.execute("UPDATE paper_trades SET status='closed', fill_day='2026-12-31', fill_price=400.2, exit_day='2027-01-04', "
                     "exit_price=420, reason='TARGET', costs=30, pnl=1950")
    at = _app().run()
    t = _text(at)
    assert "Nifty" in t and "too few trades to judge" in t.lower()


def test_settle_starts_in_the_background_once_after_the_close(monkeypatch):
    from stock_research import swing_view
    started = []
    monkeypatch.setattr(swing_view, "_start_settle", lambda now: started.append(now))
    monkeypatch.setattr(swing_view, "_now", lambda: datetime(2026, 12, 30, 16, 0))
    _stats(); _picks(PICK)
    at = _app().run()
    assert not at.exception and at.dataframe                                          # the page is drawn, not waiting on prices
    at.run()
    assert len(started) == 1
    monkeypatch.setattr(swing_view, "_now", lambda: datetime(2026, 12, 30, 11, 0))
    started.clear()
    _app().run()
    assert started == []


def test_the_background_settle_updates_prices_then_settles(monkeypatch):
    from stock_research import swing_view
    order = []
    monkeypatch.setattr(swing_view, "_update_open", lambda: order.append("prices"))
    monkeypatch.setattr(paper, "settle", lambda prices_fn=None, now=None, refresh_fn=None: order.append("settle") or {"filled": 1, "closed": 0, "skipped": 0})
    swing_view._settle_job(datetime(2026, 12, 30, 16, 0))
    assert order == ["prices", "settle"] and swing_view._settle_state["running"] is False and swing_view._settle_state["done"]["filled"] == 1

def test_an_old_saved_pick_is_not_recorded_later():
    _stats(); _picks(PICK | {"day": "2026-12-24"})
    _app().run()
    assert paper.trades() == []


def test_the_record_shown_is_for_the_picks_own_time_limit():
    _stats(); _picks(PICK)
    at = _app().run()
    assert not any(sc.key == "swing_hold" for sc in at.get("segmented_control"))


def test_blank_paper_cells_are_empty_not_the_word_none():
    _stats(); _picks(PICK)
    paper.record([PICK | {"day": "2026-12-29"}], now=datetime(2026, 12, 29, 18, 0))   # an open trade: no sell price yet
    at = _app().run()
    df = next(d.value for d in at.dataframe if "Sell" in d.value.columns)
    assert not (df.astype(str) == "None").any().any()


# ---- strategy explanations

def _example():
    from stock_research import swing_jobs as sj
    ex = {"symbol": "ITC", "day": "2026-11-02", "entry": 400.2, "stop": 390.0, "target": 420.4, "exit_day": "2026-11-09", "exit": 420.4,
          "reason": "target", "ret": 0.045}
    with closing(sj._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", ("example:nr7", "2026-12-30T18:00:00", json.dumps(ex)))


def test_clicking_a_strategy_shows_its_explanation_below_the_table(monkeypatch):
    from stock_research import market_data
    from tests.test_swing_setups import _frame
    df = _frame()
    df.index = __import__("pandas").bdate_range(end="2026-12-30", periods=len(df))
    monkeypatch.setattr(market_data, "load_prices", lambda s: df)
    _stats(); _picks(PICK); _example()
    at = _app()
    at.session_state["swing_learn"] = "nr7"
    at.run()
    assert not at.exception
    t = _text(at)
    assert f"Learn: {ss.NAMES['nr7']}" in t and "narrowest" in t.lower() and "when it goes wrong" in t.lower()
    assert "ITC" in t and "target" in t.lower()


def test_the_strategies_tab_lists_all_six():
    _stats(); _picks(PICK)
    at = _app().run()
    pills = at.get("button_group")
    assert any(set(ss.NAMES[k] for k in ss.STRATEGIES) <= set(getattr(p, "options", [])) for p in pills)


def test_the_same_strategy_open_in_both_places_does_not_clash(monkeypatch):
    from stock_research import market_data
    from tests.test_swing_setups import _frame
    df = _frame()
    df.index = __import__("pandas").bdate_range(end="2026-12-30", periods=len(df))
    monkeypatch.setattr(market_data, "load_prices", lambda s: df)
    _stats(); _picks(PICK); _example()
    at = _app()
    at.session_state["swing_learn"] = "nr7"                                           # open under the Setups table
    at.session_state["swing_learn_pick"] = ss.NAMES["nr7"]                             # and in the Strategies tab
    at.run()
    assert not at.exception


# ---- Tested strategies

def _tested(monkeypatch):
    from stock_research import swing_view, tested
    from tests.test_tested import RISE, _prices, _trend, _universe
    frames = _universe() | {"DIP": _prices(RISE + [206, 203, 195])}                # RSI(2) fires on the last close
    nifty = _trend(0.0003, vol=0.008, start="2024-01-01", seed=99)["close"]
    monkeypatch.setattr(swing_view, "_tested_frames", lambda: (frames, nifty))
    return frames, nifty


def test_tested_tab_comes_first_and_offers_the_10_year_test(monkeypatch):
    from stock_research import swing_jobs as sj
    _tested(monkeypatch)
    started = []
    monkeypatch.setattr(sj, "tested_start", lambda: started.append(1) or True)
    at = _app().run()
    assert not at.exception and at.tabs[0].label == "Tested strategies"
    at.button(key="tested_run").click().run()
    assert started


def test_tested_tab_shows_both_records_with_the_nifty_and_a_verdict(monkeypatch):
    from stock_research import tested
    frames, nifty = _tested(monkeypatch)
    fr = {k: v for k, v in list(frames.items())[:35]}
    tested.run_test(fr, nifty, pit_frames=fr, members_fn=lambda d: set(fr), official={})
    at = _app().run()
    t = _text(at)
    df = next(d.value for d in at.dataframe if "Nifty, same days" in d.value.columns and "Period" in d.value.columns)
    assert "RSI(2) pullback" in set(df["Strategy"]) and len(df) == 6
    verdicts = " ".join([x.body for x in at.success] + [x.body for x in at.warning])
    assert verdicts.count("Passed") + verdicts.count("Did not survive Indian costs") == 2
    assert "Connors" in t and "Jegadeesh" in t
    assert "not a licensed advisor" in t and "equal weight" in t.lower() and "left the index" in t.lower()
    assert "DIP" in t                                                                # today's RSI(2) signal


def test_setups_tab_labels_the_old_six(monkeypatch):
    _stats(); _picks(PICK)
    assert "our own exit rule, lost money in our 10-year test" in _text(_app().run())


def test_momentum_portfolio_starts_on_a_click_and_shows_30_holdings(monkeypatch):
    _tested(monkeypatch)
    at = _app().run()
    at.button(key="momentum_start").click().run()
    assert not at.exception
    df = next(d.value for d in at.dataframe if "Bought at" in d.value.columns)
    assert len(df) == 30 and "against the Nifty" in _text(at)
    assert not any(b.key == "momentum_start" for b in at.button)


def test_every_table_shows_empty_cells_blank_not_none(monkeypatch):
    _stats(); _picks(PICK)
    _tested(monkeypatch)
    at = _app().run()
    assert at.dataframe and all(d.proto.HasField("placeholder") and d.proto.placeholder == "" for d in at.dataframe)


# ---- momentum with the members of each date (Plan 15)

def _pit_saved(monkeypatch, members_fn=None, official=None):
    from stock_research import tested
    frames, nifty = _tested(monkeypatch)
    fr = {k: v for k, v in list(frames.items())[:35]}
    tested.run_test(fr, nifty, pit_frames=fr, members_fn=members_fn or (lambda d: set(fr)),
                    official=official if official is not None else {2025: 0.9, 2026: 0.0})


def test_momentum_shows_the_corrected_and_the_biased_result(monkeypatch):
    _pit_saved(monkeypatch)
    at = _app().run()
    df = next(d.value for d in at.dataframe if "Period" in d.value.columns)
    names = set(df["Strategy"])
    assert any("members of each date" in n for n in names) and any("today's members (biased)" in n for n in names)


def test_yearly_table_against_the_official_index(monkeypatch):
    _pit_saved(monkeypatch)
    at = _app().run()
    df = next(d.value for d in at.dataframe if "Official index" in d.value.columns)
    assert {"Year", "Ours", "Official index", "Gap", "Check"} <= set(df.columns)
    assert "check the test" in set(df["Check"])                                          # 2025 official 90% is far off


def test_unreliable_period_is_said_plainly(monkeypatch):
    _pit_saved(monkeypatch, members_fn=lambda d: {f"GONE{i}" for i in range(10)} | {f"S{i}" for i in range(35)})
    t = " ".join([m.value for m in _app().run().markdown] + [c.value for c in _app().run().caption])
    assert "unreliable: prices missing for some members" in t


def test_pass_or_fail_uses_the_corrected_result(monkeypatch):
    from stock_research import tested
    _pit_saved(monkeypatch)
    rec = tested.record()
    at = _app().run()
    verdicts = " ".join([x.body for x in at.success] + [x.body for x in at.warning])
    word = "Passed" if rec["momentum_pit"]["passed"] else "Did not survive"
    assert f"Momentum (Nifty200 Momentum 30 rules, members of each date): {word}" in verdicts
