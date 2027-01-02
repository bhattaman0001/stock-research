"""The practice page: Plan a trade, today's plans moving, the scoreboard and the month review."""

from datetime import datetime

import pytest
from streamlit.testing.v1 import AppTest

from stock_research import practice
from tests.test_practice import DAY, _bars_fn, _book


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    from stock_research import practice_view
    monkeypatch.setattr(practice_view, "_now", lambda: datetime(2026, 12, 31, 8, 55))
    monkeypatch.setattr(practice_view, "_plan_today", lambda now: _book())


def _app():
    def run():
        from stock_research import practice_view
        practice_view.render_practice()
    return AppTest.from_function(run, default_timeout=30)


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [w.body for w in at.warning]
                    + [i.body for i in at.info])


def test_plan_button_once_a_day():
    at = _app().run()
    assert any(b.key == "plan_trade" for b in at.button)
    at.button(key="plan_trade").click().run()
    assert not at.exception
    assert len([p for p in practice.plans(DAY) if p["kind"] != "experiment"]) == 21
    assert not any(b.key == "plan_trade" for b in _app().run().button)


def test_today_shows_every_plan_and_status():
    _, daily = _book()
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    at = _app().run()
    assert not at.exception
    intra, swing = at.dataframe[0].value, at.dataframe[1].value
    assert {"Share", "Strategy", "Entry rule", "Stop", "Target", "Quantity", "Status", "Result ₹", "R"} <= set(intra.columns)
    assert len(intra) == 18 and len(swing) == 3 and set(swing["Strategy"]) == {"RSI(2) pullback"}
    assert "Target hit" in set(intra["Status"]) or "Sold at 3:15" in set(intra["Status"])


def test_scoreboard_and_review_tabs():
    _book()
    at = _app().run()
    labels = [t.label for t in at.tabs]
    assert labels[:3] == ["Today", "Scoreboard", "Month review"]
    t = _text(at)
    assert "day 1 of 30" in t.lower() and "too few trades" in t.lower()


def test_marked_practice_not_holdings():
    t = _text(_app().run())
    assert "PRACTICE" in t and "not your real holdings" in t.lower() and "never places" in t.lower()


def test_empty_numbers_are_blank_not_none():
    from stock_research import practice_view
    _book()
    df = practice_view._rows(practice.plans(DAY))
    for col in ("Stop", "Target", "Entry", "Exit", "Result ₹", "R"):
        assert df[col].dtype.kind == "f", col                                          # numbers, so empty shows as a blank, not "None"


def test_evening_click_records_the_day_and_plans_the_next(monkeypatch):
    from stock_research import practice_view
    _, daily = _book()                                                                  # Thu 31 Dec was planned that morning
    monkeypatch.setattr(practice_view, "_now", lambda: datetime(2026, 12, 31, 18, 0))
    settled = []
    monkeypatch.setattr(practice_view, "_settle", lambda now: settled.append(now) or practice.settle(
        now=now, bars_fn=_bars_fn, daily_fn=lambda s: daily[s]))
    monkeypatch.setattr(practice_view, "_plan_today", lambda now: None)
    at = _app().run()
    assert any(b.key == "plan_trade" for b in at.button)                               # the evening button plans Fri 1 Jan
    t = _text(at)
    assert "Fri 01 Jan" in t and "Results for Thu 31 Dec" in t
    at.button(key="plan_trade").click().run()
    assert settled and all(p["status"] != "waiting" for p in practice.plans(DAY) if p["kind"] == "intraday")


def test_planned_buy_price_shows_before_the_open():
    from stock_research import practice_view
    _book()
    df = practice_view._rows([p for p in practice.plans(DAY) if p["kind"] != "experiment"])
    pdh = df[df["Strategy"] == "Yesterday's high breakout"]
    assert pdh["Entry"].notna().all() and pdh["Quantity"].notna().all()
    swing = df.iloc[18:]
    assert len(swing) == 3
    assert swing["Entry"].notna().all() and swing["Quantity"].notna().all()


def test_swing_caption_explains_rsi2():
    _book()
    t = _text(_app().run())
    assert "RSI(2) pullback" in t and "bought at the close the signal fired" in t


def test_every_practice_table_shows_empty_cells_blank_not_none():
    _book()
    at = _app().run()
    assert at.dataframe and all(d.proto.HasField("placeholder") and d.proto.placeholder == "" for d in at.dataframe)


def test_a_day_with_no_rsi2_signal_says_so_instead_of_an_empty_table():
    from tests.test_practice import _frame
    import pandas as pd
    d = _frame(); d.index = pd.bdate_range(end="2026-12-30", periods=len(d))
    practice.plan_day(DAY, ["I1"], [], daily_fn=lambda s: d, capital=100_000, now=datetime(2026, 12, 31, 8, 0))
    at = _app().run()
    assert "No RSI(2) signal on the last close, so no swing trade for this day." in _text(at)
    assert not any(d.value.empty for d in at.dataframe)                               # no empty swing table


# ---- the course-ideas test (Plan 14)

def _course_saved(at="2026-12-30T18:00:00"):
    import json
    from contextlib import closing
    from stock_research import intraday, storage
    half = {"trades": 20, "avg_r": 0.1}
    st = {"trades": 40, "wins": 20, "avg_r": 0.1, "worst_r": -1.1, "first": half, "second": half}
    rec = {"runs": {run: {k: st for k in intraday.STRATEGIES} for run in practice.RUNS},
           "verdict": {run: {k: "passed" for k in intraday.STRATEGIES} for run in practice.JUDGED},
           "days": 60, "split_day": "2026-11-15", "symbols": 100}
    with closing(storage.connect(practice._COURSE_SCHEMA)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO practice_course_test VALUES ('result', ?, ?)", (at, json.dumps(rec)))


def test_course_test_button_starts_the_background_run(monkeypatch):
    from stock_research import swing_jobs
    started = []
    monkeypatch.setattr(swing_jobs, "course_start", lambda: started.append(1) or True)
    at = _app().run()
    at.button(key="course_run").click().run()
    assert not at.exception and started


def test_course_results_table_with_both_halves_and_limits():
    _course_saved()
    at = _app().run()
    df = next(d.value for d in at.dataframe if "Verdict" in d.value.columns)
    assert {"Run", "Strategy", "Trades", "Average R (first half)", "Average R (second half)", "Average R", "Worst R"} <= set(df.columns)
    assert len(df) == len(practice.RUNS) * 6 and "Opening range breakdown (short)" in set(df["Strategy"])
    t = _text(at)
    for words in ("saved 5-minute", "60 trading days", "both halves", "assumes every short can be placed", "not a licensed advisor"):
        assert words in t, words
    assert all(d.proto.placeholder == "" and d.proto.HasField("placeholder") for d in at.dataframe)


def test_monthly_reminder_after_30_days():
    _course_saved(at="2026-11-20T18:00:00")
    assert "over 30 days ago" in _text(_app().run())
    _course_saved(at="2026-12-20T18:00:00")
    assert "over 30 days ago" not in _text(_app().run())


def test_a_failed_course_test_says_so(monkeypatch):
    from stock_research import swing_jobs
    monkeypatch.setattr(swing_jobs, "status", lambda: {"running": False, "kind": "course", "error": "ConnectionError: Yahoo said no",
                                                       "done": 0, "total": 0, "current": ""})
    at = _app().run()
    assert any("could not finish" in e.body and "Yahoo said no" in e.body for e in at.error)


# ---- Nifty options (Plan 16)

def _options_text(at):
    return _text(at) + " " + " ".join(e.body for e in at.error)


def test_options_tab_shows_the_estimated_test_and_why_live_is_off(monkeypatch):
    from stock_research import swing_jobs
    started = []
    monkeypatch.setattr(swing_jobs, "options_start", lambda: started.append(1) or True)
    at = _app().run()
    assert "Nifty options" in [t.label for t in at.tabs]
    t = _options_text(at)
    for words in ("only buying", "most a trade can lose is the premium", "9 in 10", "not a licensed advisor"):
        assert words in t, words
    at.button(key="options_test").click().run()
    assert started


def test_options_tab_with_a_saved_estimate_and_live_trades():
    import json
    from contextlib import closing
    from stock_research import options, storage
    with closing(storage.connect(options._SCHEMA)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO options_stats VALUES ('estimated', '2027-01-06T18:00', ?)", (json.dumps(
            {"verdict": "did not help", "trades": 40, "avg_r": -0.2, "first": {"trades": 20, "avg_r": -0.1},
             "second": {"trades": 20, "avg_r": -0.3}, "days": 60, "split_day": "2026-11-18", "skipped": 2, "sample": []}),))
    t = _options_text(_app().run())
    assert "estimated, not real option prices" in t and "did not help" in t and "live practice is off" in t.lower()



# ---- experiments (tested, still losing), kept apart

def test_experiments_show_in_their_own_table_and_scoreboard_rows():
    _, daily = _book()
    practice.settle(now=datetime(2026, 12, 31, 18, 0), bars_fn=_bars_fn, daily_fn=lambda s: daily[s])
    at = _app().run()
    assert not at.exception
    assert any("Experiments" in e.label and "tested: still losing" in e.label for e in at.expander)
    assert "do not change the plans or the scores above" in _text(at)
    exp = next(d.value for d in at.dataframe if "Strategy" in d.value.columns and
               d.value["Strategy"].astype(str).str.contains("volume filter").any())
    assert len(exp) == 3 * 24
    boards = [d.value for d in at.dataframe if "Type" in d.value.columns]
    assert all("Experiment" not in set(b["Type"]) for b in boards)                     # main scoreboard and month review
    assert any("Filter" in d.value.columns for d in at.dataframe)                       # experiments scored in their own table


# ---- Picker test (Plan 17)

def _picker_saved(at="2026-12-30T18:00:00", verdict="no better than random", hurts=("setup",)):
    import json
    from contextlib import closing
    from stock_research import picker_test
    g = {"avg_r": 0.05, "trades": 150, "win_rate": 0.4}
    rec = {"groups": {k: g for k in ("picker", "random", "all", "off_range", "off_setup", "off_turnover", "off_sector")},
           "beats": 0.72, "verdict": verdict, "days": 61, "draws": 200, "split_day": "2026-11-17", "at": at,
           "hurts": list(hurts), "halves": {"first": {"picker": 0.1, "median": 0.0}, "second": {"picker": 0.0, "median": 0.0}}}
    with closing(practice._connect()) as conn, conn:
        conn.execute(picker_test._SCHEMA)
        conn.execute("INSERT OR REPLACE INTO picker_test VALUES ('last', ?, ?)", (at, json.dumps(rec)))


def test_picker_section_with_a_run_button(monkeypatch):
    from stock_research import swing_jobs
    started = []
    monkeypatch.setattr(swing_jobs, "picker_start", lambda: started.append(1) or True)
    at = _app().run()
    assert "Is the picker any good?" in _text(at)
    at.button(key="picker_run").click().run()
    assert not at.exception and started


def test_picker_results_tables_rank_and_verdict():
    _picker_saved()
    at = _app().run()
    main = next(d.value for d in at.dataframe if "Group" in d.value.columns)
    assert list(main["Group"]) == ["Picker", "Random (median of 200)", "All shares"]
    assert {"Avg R", "Trades", "Win rate"} <= set(main.columns)
    off = next(d.value for d in at.dataframe if "Rule switched off" in d.value.columns)
    assert "this rule hurts" in set(off["Note"])
    t = _text(at)
    for words in ("better than 72% of random picks", "no better than random", "not a licensed advisor"):
        assert words in t, words


def test_picker_not_enough_days_yet():
    _picker_saved(verdict="not enough days yet")
    assert "not enough days yet (61 days" in _text(_app().run())


def test_picker_monthly_reminder():
    _picker_saved(at="2026-11-20T18:00:00")
    assert "picker was last tested on 2026-11-20" in _text(_app().run())


def test_picker_running_note(monkeypatch):
    from stock_research import swing_jobs
    monkeypatch.setattr(swing_jobs, "status", lambda: {"running": True, "kind": "picker", "error": None,
                                                       "done": 0, "total": 0, "current": ""})
    assert "Running the picker test" in _text(_app().run())


# ---- Rules search (Plan 18)

def _search_saved(at="2026-12-30T18:00:00", verdict="nothing passed"):
    import json
    from contextlib import closing
    from stock_research import rules_search as rs
    part = {"avg_r": -0.1, "trades": 120}
    judged = {"choose": part, "check": part, "final": part, "verdict": "did not pass"}
    rec = {"breakdown": {"orb": {"trades": 200, "avg_r": -0.3, "avg_r_gross": 0.05, "exits": {"target": 40, "stop": 120, "time": 40},
                                 "windows": {"09:15–10:30": -0.2, "10:30–13:00": -0.4, "after 13:00": None}}},
           "base": {"choose": part, "check": part, "final": part},
           "changes": {c: part | {"helped": c == "rr3"} for c in rs.CHANGES},
           "combined": {"recipe": ["rr3"]} | judged, "new": {k: judged for k in rs.NEW}, "verdict": verdict, "days": 61,
           "parts": {"choose": ["2026-10-05", "2026-11-17"], "check": ["2026-11-18", "2026-12-09"],
                     "final": ["2026-12-10", "2027-01-01"]}, "at": at}
    with closing(practice._connect()) as conn, conn:
        conn.execute(rs._SCHEMA)
        conn.execute("INSERT OR REPLACE INTO rules_search VALUES ('last', ?, ?)", (at, json.dumps(rec)))


def test_search_section_with_a_run_button(monkeypatch):
    from stock_research import swing_jobs
    started = []
    monkeypatch.setattr(swing_jobs, "search_start", lambda: started.append(1) or True)
    at = _app().run()
    assert "Can the intraday rules be fixed?" in _text(at)
    at.button(key="search_run").click().run()
    assert not at.exception and started


def test_search_tables_and_nothing_passed():
    _search_saved()
    at = _app().run()
    cols = [set(d.value.columns) for d in at.dataframe]
    assert any({"Rule", "Avg R", "Avg R before charges", "Stops", "Targets"} <= c for c in cols)
    assert any({"Change", "Avg R (first half)", "Trades", "Helped"} <= c for c in cols)
    assert any({"Strategy", "Avg R (check)", "Avg R (final)", "Verdict"} <= c for c in cols)
    t = _text(at)
    for words in ("No intraday change made money after charges.", "may not allow every share", "not a licensed advisor"):
        assert words in t, words
    assert all(d.proto.placeholder == "" and d.proto.HasField("placeholder") for d in at.dataframe)


def test_search_monthly_reminder_and_running_note(monkeypatch):
    _search_saved(at="2026-11-20T18:00:00")
    assert "rules search was last run on 2026-11-20" in _text(_app().run())
    from stock_research import swing_jobs
    monkeypatch.setattr(swing_jobs, "status", lambda: {"running": True, "kind": "search", "error": None,
                                                       "done": 0, "total": 0, "current": ""})
    assert "Running the rules search" in _text(_app().run())


def test_search_with_too_few_days_shows_not_enough_days_and_readable_names():
    import json
    from contextlib import closing
    from stock_research import rules_search as rs
    part = {"avg_r": None, "trades": 0}
    judged = {"choose": part, "check": part, "final": part, "verdict": "not enough days yet"}
    rec = {"breakdown": {}, "base": {"choose": part, "check": part, "final": part},
           "changes": {c: part | {"helped": False} for c in rs.CHANGES}, "combined": None,
           "new": {k: judged for k in rs.NEW}, "verdict": "not enough days yet", "days": 2,
           "parts": {"choose": ["2026-12-30", "2026-12-30"], "check": None, "final": ["2026-12-31", "2026-12-31"]},
           "at": "2026-12-31T18:00:00"}
    with closing(practice._connect()) as conn, conn:
        conn.execute(rs._SCHEMA)
        conn.execute("INSERT OR REPLACE INTO rules_search VALUES ('last', ?, ?)", ("2026-12-31T18:00:00", json.dumps(rec)))
    at = _app().run()
    assert not at.exception and "Not enough days yet (2 days" in _text(at)
    from stock_research import practice_view as pv
    assert pv._verdict_text("passed: boll, combined") == "Passed: Bollinger Band reversal, Combined version"


# ---- Door 2: the Scoreboard keeps 2R and 3R apart (Plan 21)

def test_scoreboard_shows_rr_and_the_divider_caption(monkeypatch):
    rows = [{"kind": "intraday", "strategy": "pdh", "rr": rr, "plans": 1, "triggered": 1, "trades": 1, "win_pct": 1.0,
             "avg_r": 1.0, "worst_r": 1.0, "kept_pct": 1.0, "pnl": 100.0, "judge": "too few trades to judge"} for rr in (2.0, 3.0)]
    monkeypatch.setattr(practice, "scoreboard", lambda: rows)
    at = _app().run()
    df = next(d.value for d in at.dataframe if "R:R" in d.value.columns)
    assert list(df["R:R"]) == ["2R", "3R"]
    assert "2R and 3R results are kept apart: 3R targets began with Door 2." in _text(at)


def test_month_review_gives_3r_rows_no_2r_reference_and_shows_rr(monkeypatch):
    rows = [{"kind": "intraday", "strategy": "pdh", "rr": rr, "plans": 20, "triggered": 20, "trades": 20, "win_pct": 0.6,
             "avg_r": 0.3, "worst_r": -1.0, "kept_pct": 1.0, "pnl": 100.0, "judge": "enough to judge"} for rr in (2.0, 3.0)]
    monkeypatch.setattr(practice, "scoreboard", lambda: rows)
    monkeypatch.setattr(practice, "replay_record", lambda: {"pdh": {"avg_r": 0.2}})
    at = _app().run()
    review = next(d.value for d in at.dataframe if "Verdict" in d.value.columns and "R:R" in d.value.columns)
    by = dict(zip(review["R:R"], review["Verdict"]))
    assert by["2R"] == "Worked sensibly" and by["3R"] == "Promising, keep testing"   # no 3R longer test yet
    board = next(d.value for d in at.dataframe if "60-day test (avg R)" in d.value.columns)
    assert board.loc[board["R:R"] == "3R", "60-day test (avg R)"].isna().all()
# ---- Intraday history (Plan 19)

def _history_run():
    import json
    from contextlib import closing
    from stock_research import history
    rep = {"source": "shares", "at": "2027-01-02T12:00:00", "symbols": 97, "days_kept": 123456,
           "left_out": {"daily_mismatch": 40, "short_day": 12}, "splits": [{"symbol": "INFY", "from": "2014-01-01",
           "to": "2014-12-02", "ratio": 0.5, "days": 230}], "period": ["2013-01-01", "2023-02-28"]}
    with closing(history._connect()) as conn, conn:
        conn.execute("INSERT INTO history_runs VALUES (?, ?, ?)", (rep["at"], "shares", json.dumps(rep)))


def test_history_note_shows_each_import():
    _history_run()
    t = _text(_app().run())
    for words in ("Intraday history", "97 symbols", "123,456 days", "2013-01-01 to 2023-02-28", "40 daily mismatch",
                  "1 stretch put on our daily prices' basis (dividends and splits"):
        assert words in t, words


def test_picker_caption_names_the_periods_used():
    import json
    from contextlib import closing
    from stock_research import picker_test
    _picker_saved()
    with closing(practice._connect()) as conn, conn:
        rec = json.loads(conn.execute("SELECT stats FROM picker_test").fetchone()[0])
        rec["periods"] = [["2017-04-03", "2023-02-28"], ["2026-10-05", "2027-01-01"]]
        conn.execute("UPDATE picker_test SET stats = ?", (json.dumps(rec),))
    assert "Days used: 2017-04-03 to 2023-02-28, 2026-10-05 to 2027-01-01" in _text(_app().run())
