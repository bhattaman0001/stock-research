"""Strategy explanations: plain words, a real chart example with entry/stop/target, the record, and when it goes wrong."""

import pandas as pd

from stock_research import swing_learn as sl, swing_setups as ss
from tests.test_swing_setups import _frame


def test_every_strategy_is_explained_in_plain_words():
    assert set(sl.EXPLAIN) == set(ss.STRATEGIES)
    for e in sl.EXPLAIN.values():
        assert e["what"] and e["why"] and e["wrong"] and len(e["what"]) < 400


def test_the_chart_marks_the_setup_entry_stop_and_target():
    df = _frame()
    day = df.index[-20]
    ex = {"symbol": "ABC", "day": day.date().isoformat(), "entry": 101.0, "stop": 97.0, "target": 109.0,
          "exit_day": df.index[-12].date().isoformat(), "exit": 109.0, "reason": "target"}
    spec = sl.chart(df, ex)
    kinds = [s["type"] for s in spec["series"]]
    assert "candlestick" in kinds and kinds.count("line") == 2                         # price, 20- and 50-day averages
    lines = {m["name"]: m["yAxis"] for m in spec["series"][0]["markLine"]["data"]}
    assert lines == {"Entry": 101.0, "Stop": 97.0, "Target": 109.0}
    dates = spec["xAxis"]["data"]
    assert day.date().isoformat() in dates and len(dates) <= 90                         # about 60 days before, to a little after


def test_the_backtest_saves_each_strategys_latest_finished_example():
    from stock_research import swing_jobs
    frames = {f"S{i}": _frame(seed=i, step=0.4 - 0.03 * i) for i in range(5)}
    swing_jobs.setups_backtest(frames=frames, nifty=_frame(seed=9)["close"])
    ex = sl.examples()
    assert ex and all(k in ss.STRATEGIES for k in ex)
    one = next(iter(ex.values()))
    assert {"symbol", "day", "entry", "stop", "target", "exit_day", "exit", "reason"} <= set(one)
