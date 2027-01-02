"""Door 2, "Find a trade": the cards, the working-out, honest banners and anti-hindsight logging (Plan 21).
Test data copies the real shapes: plans from intraday.plans via practice.plan_day, swing picks and stats as swing_jobs saves
them, the rules search record as rules_search saves it."""

import json
from contextlib import closing
from datetime import date, datetime

import pytest

from stock_research import door_trade as dt, intraday as it, practice, rules_search, swing_jobs
from tests.test_practice import DAY, _book

PICK = {"symbol": "TCS", "day": "2026-12-31", "strategy": "vcp", "rs": 0.92, "entry_ref": 4100.0, "stop": 3990.5,
        "target": 4319.0, "rr": 2.0, "quantity": 9, "at_risk": 985.5, "hold": 10}
WEAK = PICK | {"symbol": "ABB", "rs": 0.75, "strategy": "nr7"}


def _save_picks(*picks):
    with closing(swing_jobs._connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO swing_picks VALUES (?, ?, ?, ?)",
                         [(p["day"], p["symbol"], p["strategy"], json.dumps(p)) for p in picks])


def _save_setup_stats(strategy, edge):
    period = {"n": 120, "win": 0.5, "median": 0.0, "p10": -0.05, "p90": 0.06, "days": 8, "nifty_median": 0.01, "mean": 0.0, "nifty_mean": 0.01}
    stats = {"periods": {"2016–2022": period, "2023–today": period}, "edge": edge, "shown": True}
    with closing(swing_jobs._connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO swing_stats VALUES (?, ?, ?)", (f"setup:{strategy}|10", "2026-12-31T18:00:00", json.dumps(stats)))


def _save_rules_verdict(verdict):
    with closing(practice._connect()) as conn, conn:
        conn.execute(rules_search._SCHEMA)
        conn.execute("INSERT OR REPLACE INTO rules_search VALUES ('last', ?, ?)", ("2027-01-01T18:00:00", json.dumps({"verdict": verdict})))


def _edit_plans(fn):
    with closing(practice._connect()) as conn, conn:
        for pid, strat, sym, plan in conn.execute("SELECT id, strategy, symbol, plan FROM practice_plans WHERE kind='intraday'").fetchall():
            new = fn(sym, strat, json.loads(plan))
            conn.execute("UPDATE practice_plans SET plan = ? WHERE id = ?", (json.dumps(new), pid))


BEFORE = datetime(2026, 12, 31, 8, 30)


# ---- intraday card

def test_intraday_card_is_none_before_planning():
    assert dt.intraday_card(BEFORE) is None


def test_intraday_card_picks_the_first_share_and_first_fixed_entry_plan():
    _book()
    c = dt.intraday_card(BEFORE)
    assert c["symbol"] == "I1" and c["strategy"] == "pdh" and c["rr"] == 3.0
    assert c["entry"] and c["target"] == pytest.approx(c["entry"] + 3 * (c["entry"] - c["stop"]), abs=0.01)
    assert {"Opening range breakout", "Gap-and-go", "VWAP pullback"} <= set(c["waiting"])


def test_intraday_card_with_no_fixed_entry_says_why():
    _book()
    _edit_plans(lambda sym, strat, p: p | ({"no_setup": True} if sym == "I1" and strat in ("pdh", "nr7", "pivot") else {}))
    c = dt.intraday_card(BEFORE)
    assert c["symbol"] == "I1" and c["entry"] is None and "no plan with a fixed entry" in c["why"]


# ---- swing card

def test_swing_card_uses_the_strongest_pick_with_a_3r_target():
    _save_picks(WEAK, PICK)
    c = dt.swing_card(datetime(2026, 12, 31, 18, 0))
    assert c["symbol"] == "TCS" and c["target"] == 4428.5 and c["qty"] == 9 and c["stop"] == 3990.5 and not c["stale"]


def test_swing_card_marks_stale_picks():
    _save_picks(PICK)
    assert dt.swing_card(datetime(2027, 1, 5, 18, 0))["stale"]


def test_swing_card_is_none_without_picks():
    assert dt.swing_card(datetime(2026, 12, 31, 18, 0)) is None


# ---- working-out and banners

def test_working_lines_compute_risk_target_qty_charges_and_net():
    card = {"entry": 102.0, "stop": 100.0, "target": 108.0, "qty": 2500, "rr": 3.0}
    lines = " ".join(dt.working(card, "intraday"))
    charges = it.costs(2500 * 102.0, 2500 * 108.0)
    for part in ("₹2.00 a share", "₹108.00", "2,500 shares", f"₹{charges:,.0f}", f"₹{2500 * 6 - charges:,.0f}"):
        assert part in lines, part


def test_banner_reads_the_saved_verdicts():
    assert "Not tested on enough days yet" in dt.banner("intraday", "pdh")
    _save_rules_verdict("nothing passed")
    assert "lost money in testing" in dt.banner("intraday", "pdh")
    assert "Not tested yet" in dt.banner("swing", "vcp")
    _save_setup_stats("vcp", False)
    assert "Lost money in its 10-year test" in dt.banner("swing", "vcp")
    _save_setup_stats("vcp", True)
    assert "Beat the Nifty in its 10-year test" in dt.banner("swing", "vcp")


# ---- logging

def test_log_plan_before_0915_only_and_once():
    _book()
    pid = dt.intraday_card(BEFORE)["plan_id"]
    with pytest.raises(ValueError, match="Logging closed"):
        practice.log_plan(pid, datetime(2026, 12, 31, 9, 15, 0))
    practice.log_plan(pid, datetime(2026, 12, 31, 9, 14, 59))
    with pytest.raises(ValueError, match="Already logged"):
        practice.log_plan(pid, datetime(2026, 12, 31, 9, 14, 59))
    assert [p["id"] for p in practice.logged()] == [pid]


def test_log_swing_window_crosses_a_weekend():
    _save_picks(PICK | {"day": "2027-01-01"})                       # a Friday
    c = dt.swing_card(datetime(2027, 1, 2, 10, 0))
    assert dt.can_log("swing", c, datetime(2027, 1, 2, 10, 0))[0]       # Saturday
    assert dt.can_log("swing", c, datetime(2027, 1, 4, 9, 14))[0]       # Monday before the open
    ok, why = dt.can_log("swing", c, datetime(2027, 1, 4, 9, 15))
    assert not ok and "Logging closed" in why
    assert dt.log_swing(c, datetime(2027, 1, 2, 10, 0)) == 1
    with pytest.raises(ValueError, match="Already logged"):
        dt.log_swing(c, datetime(2027, 1, 2, 10, 0))


# ---- review fixes

def test_intraday_card_shows_what_settling_would_do_at_the_planned_price():
    _book()
    _edit_plans(lambda sym, strat, p: p | ({"level": 1000.0, "stop": 997.0, "target": 1009.0, "capital": 100_000.0}
                                           if sym == "I1" and strat == "pdh" else {}))
    c = dt.intraday_card(BEFORE)
    entry = 1000.0 * (1 + it.SLIPPAGE)
    stop = 1000.0 * (1 - it.MIN_STOP)                          # a 0.3% stop is widened to 0.5%, as replay does
    assert c["entry"] == pytest.approx(entry) and c["stop"] == pytest.approx(stop)
    assert c["target"] == pytest.approx(entry + 3 * (entry - stop))
    assert c["qty"] == it._qty(entry, entry - stop, 100_000.0)


def test_a_logged_swing_pick_shows_as_logged_after_a_reload():
    _save_picks(PICK | {"day": "2027-01-01"})
    now = datetime(2027, 1, 2, 10, 0)
    dt.log_swing(dt.swing_card(now), now)
    c = dt.swing_card(now)                                     # a fresh read, as after a reload
    assert c["logged"] and not dt.can_log("swing", c, now)[0]


def test_a_swing_pick_already_open_says_why_not_already_logged():
    from stock_research import paper
    _save_picks(PICK | {"day": "2027-01-01"})
    paper.record([PICK | {"day": "2026-12-28"}], source="door", now=datetime(2026, 12, 28, 18, 0))   # an earlier trade, still pending
    now = datetime(2027, 1, 2, 10, 0)
    with pytest.raises(ValueError, match="already has a paper trade waiting or open"):
        dt.log_swing(dt.swing_card(now), now)
