from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import ledger


def setup(symbol="ABC", as_of="2026-01-05", price=100.0, levels=(1, 0, -1)):
    names = {1: "Okay to buy", 0: "Wait and watch", -1: "Better not to buy yet"}
    return {"symbol": symbol, "as_of": as_of, "price": price,
            "horizons": {h: {"decision": names[lv], "level": lv, "stop": 90.0, "target": 120.0} for h, lv in zip(("short", "medium", "long"), levels)}}


def prices(path: dict[str, float]):
    df = pd.DataFrame({"close": list(path.values())}, index=pd.to_datetime(list(path)))
    return lambda symbol: df


def test_a_decision_is_written_once_per_share_and_day():
    assert ledger.record_share(setup()) == 3
    assert ledger.record_share(setup()) == 0                          # looked up again the same day: not counted twice
    assert ledger.record_share(setup(as_of="2026-01-06")) == 3
    assert ledger.scorecard()["open"] == 6


def test_due_decisions_are_checked_and_scored():
    ledger.record_share(setup(levels=(1, 0, -1)))
    px = prices({"2026-01-05": 100.0, "2026-02-04": 110.0, "2026-04-06": 105.0, "2027-01-05": 90.0})
    assert ledger.check_due(today=date(2026, 3, 1), prices_fn=px) == 1          # only the 1-month call is due
    assert ledger.check_due(today=date(2027, 2, 1), prices_fn=px) == 2
    card = ledger.scorecard()
    assert card["open"] == 0
    assert card["shares"]["short"] == {"calls": 1, "right": 1, "wrong": 0, "right_share": 1.0, "avg_ret": pytest.approx(0.10)}
    assert "medium" not in card["shares"]                              # 'wait' is not scored
    assert card["shares"]["long"]["right"] == 1                        # avoid, and it fell


def test_verdicts():
    assert ledger.verdict(2, 0.05) == "right" and ledger.verdict(1, -0.01) == "wrong"
    assert ledger.verdict(-2, -0.05) == "right" and ledger.verdict(-1, 0.02) == "wrong"
    assert ledger.verdict(0, 0.5) == "not scored"


def test_a_plan_is_checked_against_its_own_range():
    plans = [{"style": "balanced", "label": "Balanced", "equity": 50000.0,
              "sim": {"final": {"p10": 105000.0, "p50": 115000.0, "p90": 130000.0}},
              "parts": [{"amount": 50000.0, "rate": 7.0, "years": 1, "after_tax_interest": 3500.0}],
              "funds": [{"code": 9, "name": "Fund", "amount": 50000.0}]}]
    assert ledger.record_plan(100000.0, 1, plans, made=date(2026, 1, 1)) == 1
    nav = pd.Series([10.0, 13.0], index=pd.to_datetime(["2026-01-01", "2027-01-04"]))
    assert ledger.check_due(today=date(2027, 2, 1), nav_fn=lambda code: nav) == 1
    assert ledger.scorecard()["plans"] == {"inside the range": 1}      # 53,500 fixed + 65,000 equity = 118,500


def test_the_backtest_replays_the_rules_and_reports_each_kind_of_call():
    n = 900
    idx = pd.bdate_range(end="2026-12-22", periods=n)
    rng = np.random.default_rng(3)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n)))
    df = pd.DataFrame({"open": close * 0.998, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e6}, index=idx)
    bt = ledger.backtest_share("ABC", df, step=20, years=3)
    assert bt and set(bt["horizons"]) == {"short", "medium", "long"}
    short = bt["horizons"]["short"]
    assert sum(short["calls"][k]["n"] for k in ("buy", "wait", "avoid")) == short["all"]["n"] > 10
    lines = ledger.backtest_lines(bt)
    assert lines[0].startswith("Track record of these price rules on ABC") and any("after a buy call" in l for l in lines)
    assert ledger.backtest_share("ABC", df.tail(100)) is None


def test_track_record_lines_never_look_like_decision_lines():
    """The history sidebar reads decisions from lines starting 'A few days to 1 month:'; the track record must not match that."""
    import re
    bt = {"symbol": "ABC", "from": "2021-01-01", "to": "2026-01-01", "horizons": {"short": {
        "calls": {"buy": {"n": 5, "up_share": 0.6, "avg_ret": 0.02}, "wait": {"n": 3, "up_share": 0.5, "avg_ret": 0.0},
                  "avoid": {"n": 0, "up_share": None, "avg_ret": None}}, "all": {"n": 8, "up_share": 0.55, "avg_ret": 0.01}, "edge": 0.05}}}
    for line in ledger.backtest_lines(bt):
        assert not re.match(r"^(Intraday|A few days to 1 month|About 3 months|1 year or more)[ :(]", line)
