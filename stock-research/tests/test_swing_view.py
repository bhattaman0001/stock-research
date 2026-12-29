"""The Swing page: selectors, records (bare and filtered), which filter does the work, the Nifty 500 checklist, tracking."""

import json
from contextlib import closing

import pytest
from streamlit.testing.v1 import AppTest

from stock_research import journal, swing, swing_jobs


def _period(n, med, nifty):
    return {"n": n, "win": 0.5, "median": med, "p10": -0.05, "p90": 0.07, "days": 2.0, "nifty_median": nifty}


def _stats(key, edge, n=120):
    s = {"periods": {"2016–2022": _period(400, 0.002, 0.001), "2023–today": _period(n, 0.006 if edge else -0.003, 0.001)},
         "edge": edge, "shown": n >= 30}
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (key, "2026-12-29T18:00:00", json.dumps(s)))


def _all_stats(edge_key=None):
    for setup in swing.SETUPS:
        for plan in swing.PLANS:
            for hold in swing.HOLDS:
                for v in ("bare", "filtered", *(f"without_{x}" for x in swing.FILTERS)):
                    key = f"{setup}|{v}|{plan}|{hold}"
                    _stats(key, key == edge_key)


def _row(symbol, setups=(), all_ok=True, rr=2.5):
    d = {"industry": "Banks", "close": 200.0, "setups": list(setups), "checks": {x: all_ok for x in swing.FILTERS}, "all": all_ok,
         "levels": {"support": {"stop": 192.0, "target": 220.0, "rr": rr}, "pivot": {"stop": 195.0, "target": 210.0, "rr": 2.0}},
         "pp": 201.0, "r1": 210.0, "s1": 195.0}
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_checklist VALUES (?, ?, ?)", (symbol, "2026-12-29", json.dumps(d)))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(swing_jobs, "results_due_soon", lambda days=2, today=None, get=None: {})
    monkeypatch.setattr(swing_jobs, "_nse_close", lambda symbol, day: None)
    monkeypatch.setattr(swing_jobs, "_capital", lambda: 100_000.0)


def _app():
    def run():
        from stock_research import swing_view
        swing_view.render_swing()
    return AppTest.from_function(run, default_timeout=30)


def _text(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])


def test_build_buttons_and_not_tested_note():
    at = _app().run()
    labels = [b.label for b in at.button]
    assert "Fetch delivery history" in labels and "Run the backtest" in labels and "Not tested yet" in _text(at)


def test_hold_and_plan_selectors_default_to_2_days_and_support():
    _all_stats(); _row("ITC")
    at = _app().run()
    assert at.segmented_control(key="swing_hold").value == "2 days"
    assert at.segmented_control(key="swing_plan").value == "Support and resistance"


def test_records_show_bare_and_filtered():
    _all_stats(); _row("ITC")
    rec = _app().run().table[0].value.to_string()
    assert "Pullback in an uptrend" in rec and "with filters" in rec and "bare" in rec


def test_attribution_table():
    _all_stats(); _row("ITC")
    at = _app().run()
    assert "Which filter does the work" in _text(at)
    assert "without India VIX below 20" in at.table[1].value.to_string()


def test_checklist_table_has_levels_and_toggle_filters_rows():
    _all_stats(); _row("ITC"); _row("TCS", all_ok=False)
    at = _app().run()
    df = at.dataframe[0].value
    assert {"Share", "Entry", "Stop", "Target", "Reward:risk", "Time limit", "PP", "R1", "S1"} <= set(df.columns)
    assert set(df["Share"]) == {"ITC", "TCS"}
    at.toggle(key="swing_only_all").set_value(True).run()
    assert set(at.dataframe[0].value["Share"]) == {"ITC"}


def test_f6_unknown_shown_as_question_mark(monkeypatch):
    monkeypatch.setattr(swing_jobs, "results_due_soon", lambda days=2, today=None, get=None: None)
    _all_stats(); _row("ITC")
    df = _app().run().dataframe[0].value
    assert df["No results due"].iloc[0] == "?"


def test_signal_only_for_edge_variant_and_track_adds_to_journal():
    _all_stats(edge_key="pullback|filtered|support|2"); _row("ITC", setups=["pullback"]); _row("TCS", setups=["breakout"])
    at = _app().run()
    assert "ITC" in _text(at) and any(b.key == "swing_track_ITC" for b in at.button)
    assert not any(b.key == "swing_track_TCS" for b in at.button)
    at.button(key="swing_track_ITC").click().run()
    (e,) = journal.entries()
    assert e["ident"] == "ITC" and e["app_call"].startswith("Swing")


def test_how_to_read_and_limits():
    _all_stats(); _row("ITC")
    at = _app().run()
    assert not at.exception, at.exception[0].value if at.exception else ""
    t = _text(at)
    assert "PP = (high + low + close) ÷ 3" in t and "after-market order" in t and "delisted" in t
