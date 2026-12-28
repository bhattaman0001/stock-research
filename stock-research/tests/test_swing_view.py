"""The Swing page: each setup's record, today's signals, tracking, and the build buttons."""

import json
from contextlib import closing

from streamlit.testing.v1 import AppTest

from stock_research import journal, swing_jobs


def _period(n, win, med, nifty):
    return {"n": n, "win": win, "median": med, "p10": -0.05, "p90": 0.07, "days": 8.0, "nifty_median": nifty}


def _stats(setup, edge, shown=True):
    s = {"periods": {"2016–2022": _period(400, 0.52, 0.006, 0.003), "2023–today": _period(120, 0.55, 0.008 if edge else 0.001, 0.004)},
         "edge": edge, "shown": shown}
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (setup, "2026-12-28T18:00:00", json.dumps(s)))


def _signal(setup, symbol):
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_signals VALUES (?, ?, ?, ?, ?)", ("2026-12-24", setup, symbol, 200.0, 4.0))


def _app():
    def run():
        from stock_research import swing_view
        swing_view.render_swing()
    return AppTest.from_function(run, default_timeout=30)


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])


def test_page_shows_each_setup_record_both_periods():
    _stats("pullback", True); _stats("breakout", False)
    at = _app().run()
    rec = at.table[0].value.to_string()
    assert "Pullback in an uptrend" in rec and "Breakout" in rec and "400" in rec and "120" in rec


def test_no_edge_setup_is_marked_and_its_signals_hidden(monkeypatch):
    _stats("pullback", True); _stats("breakout", False)
    _signal("pullback", "ITC"); _signal("breakout", "TCS")
    monkeypatch.setattr(swing_jobs, "_capital", lambda: 100_000.0)
    at = _app().run()
    assert "No edge" in at.table[0].value.to_string()
    today = at.table[1].value.to_string()
    assert "ITC" in today and "TCS" not in today


def test_today_signals_table_with_stop_target_size(monkeypatch):
    _stats("pullback", True); _signal("pullback", "ITC")
    monkeypatch.setattr(swing_jobs, "_capital", lambda: 100_000.0)
    at = _app().run()
    today = at.table[1].value.to_string()
    assert "192" in today and "212" in today and "125" in today          # stop 200-8, target 200+12, 1,000 / 8 shares


def test_track_this_adds_to_journal(monkeypatch):
    _stats("pullback", True); _signal("pullback", "ITC")
    monkeypatch.setattr(swing_jobs, "_capital", lambda: None)
    at = _app().run()
    at.button(key="swing_track_pullback_ITC").click().run()
    (e,) = journal.entries()
    assert e["ident"] == "ITC" and e["action"] == "Bought" and e["app_call"].startswith("Swing")


def test_build_buttons_and_progress():
    at = _app().run()
    labels = [b.label for b in at.button]
    assert "Fetch delivery history" in labels and "Run the backtest" in labels
    assert "Not tested yet" in _text(at)


def test_limits_note_mentions_survivorship():
    _stats("pullback", True)
    assert "delisted" in _text(_app().run())
