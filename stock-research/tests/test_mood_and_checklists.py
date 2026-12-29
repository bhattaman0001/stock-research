import numpy as np
import pandas as pd
import pytest

from stock_research import checklists, fundamentals, market_mood

REAL_MOOD = market_mood.mood          # conftest swaps mood() out for every test; this file tests the real one


def series(values, end="2026-12-22"):
    return pd.Series(values, index=pd.bdate_range(end=end, periods=len(values)), dtype=float)


def test_a_steady_rise_with_low_fear_is_calm_and_a_falling_fearful_market_is_fearful():
    up = series(100 * 1.0005 ** np.arange(400))
    calm = market_mood.readings(up, series([12.0] * 400))
    assert calm["level"].iloc[-1] == 0 and calm["falls"].iloc[-1] == 0
    rng = np.random.default_rng(2)
    steps = np.concatenate([np.full(330, 0.001), rng.choice([-0.02, 0.004], size=70, p=[0.4, 0.6])])
    down = series(100 * np.cumprod(1 + steps))
    scared = market_mood.readings(down, series([12.0] * 330 + [26.0] * 70))
    last = scared.iloc[-1]
    assert last["vix_pts"] == 2 and last["fall_pts"] == 2 and last["level"] == 2


def test_the_mood_sets_the_pace_and_reports_its_own_record():
    n = 252 * 3
    nifty = pd.DataFrame({"close": 100 * 1.0004 ** np.arange(n)}, index=pd.bdate_range(end="2026-12-22", periods=n))
    vix = pd.DataFrame({"close": [13.0] * n}, index=nifty.index)
    m = REAL_MOOD(prices_fn=lambda s: nifty if s == market_mood.NIFTY else vix)
    assert m["mood"] == "calm" and (m["now_share"], m["months"]) == market_mood.PACE["calm"]
    assert m["record"]["calm"]["up_share"] == 1.0 and m["record"]["fearful"]["days"] == 0
    assert REAL_MOOD(prices_fn=lambda s: nifty.tail(100)) is None


def numbers(monkeypatch, metrics, info=None, profits=(10, 12, 14, 16), dividend_years=(2022, 2023, 2024, 2025, 2026)):
    monkeypatch.setattr(fundamentals, "load_metrics", lambda s: [{"metric": k, "value": v} for k, v in metrics.items()])
    monkeypatch.setattr(fundamentals, "load_info", lambda s: info or {"sector": "Industrials", "heldPercentInstitutions": 0.3})
    years = pd.to_datetime([f"{2023 + i}-03-31" for i in range(len(profits))])
    monkeypatch.setattr(fundamentals, "load_statement", lambda s, k: pd.DataFrame([list(profits)], index=["Net Income"], columns=years))
    monkeypatch.setattr(fundamentals, "load_dividends", lambda s: pd.Series(1.0, index=pd.to_datetime([f"{y}-06-01" for y in dividend_years])))


QUALITY = {"roe": 0.25, "debt_equity": 0.1, "operating_margin": 0.2, "operating_margin_change_2y": 0.0, "profit_cagr_all": 0.12,
           "fcf_conversion": 0.9}
FAIR = {"ok": True, "margin": 0.1, "price": 100, "cases": {"base": 110, "bear": 90}, "implied_growth": 0.1, "inputs": {"growth_seen": 0.12}}


def _buffett(monkeypatch, metrics, value=FAIR, kind="stock", info=None):
    numbers(monkeypatch, metrics, info)
    monkeypatch.setattr(checklists, "_history", lambda s: pd.DataFrame())
    return checklists.run("X", kind=kind, value=value)["buffett"]


def test_no_graham_or_lynch(monkeypatch):
    numbers(monkeypatch, QUALITY)
    monkeypatch.setattr(checklists, "_history", lambda s: pd.DataFrame())
    assert set(checklists.run("X", value=FAIR)) == {"buffett", "coffee_can"} and set(checklists.NAMES) == {"buffett", "coffee_can"}


def test_buffett_full_marks_pass(monkeypatch):
    b = _buffett(monkeypatch, QUALITY)
    assert b["score"] == 100 and b["pass"] is True and b["breaker"] is None


def test_buffett_passes_at_70_points(monkeypatch):
    b = _buffett(monkeypatch, QUALITY | {"fcf_conversion": 0.5})                  # all but cash: 80
    assert b["score"] == 80 and b["pass"] is True


def test_buffett_fails_under_70(monkeypatch):
    b = _buffett(monkeypatch, QUALITY | {"fcf_conversion": 0.5, "operating_margin": 0.1})    # 60
    assert b["score"] == 60 and b["pass"] is False


def test_buffett_fails_on_low_roe_whatever_the_points(monkeypatch):
    b = _buffett(monkeypatch, QUALITY | {"roe": 0.12})
    assert b["pass"] is False and "return on equity" in b["breaker"]


def test_buffett_fails_on_high_debt(monkeypatch):
    b = _buffett(monkeypatch, QUALITY | {"debt_equity": 0.8})
    assert b["pass"] is False and "borrowing" in b["breaker"].lower()


def test_buffett_missing_rules_scaled(monkeypatch):
    m = dict(QUALITY); del m["fcf_conversion"]
    b = _buffett(monkeypatch, m)                                                 # 80 of the 80 points checked
    assert b["score"] == 100 and b["out_of"] == 5


def test_buffett_lender_skips_debt_margin_cash(monkeypatch):
    b = _buffett(monkeypatch, {"roe": 0.16, "debt_equity": 6.0, "profit_cagr_all": 0.1}, kind="bank",
                 info={"sector": "Financial Services", "industry": "Banks - Regional"})
    assert b["out_of"] == 3 and b["pass"] is True and b["breaker"] is None


def test_buffett_not_known_under_three_rules(monkeypatch):
    b = _buffett(monkeypatch, {"roe": 0.2, "profit_cagr_all": 0.1}, value=None)
    assert b["pass"] is None


def _hist(n, growth=0.12, roe=0.2, start=2016, equity=None):
    idx = pd.to_datetime([f"{start + i}-03-31" for i in range(n)])
    sales = pd.Series([1000 * (1 + growth) ** i for i in range(n)], index=idx)
    eq = pd.Series(equity if equity is not None else [500.0] * n, index=idx)
    return pd.DataFrame({"sales": sales, "net_profit": eq * roe, "equity": eq})


def test_coffee_can_ten_years_pass():
    c = checklists.coffee_can(_hist(11, start=2015), lender=False)
    assert c["pass"] is True and c["years"] == 10 and c["label"] == "10 of 10 years"


def test_coffee_can_needs_every_year():
    h = _hist(11, start=2015)
    h.loc[pd.Timestamp("2021-03-31"), "net_profit"] = 50.0                         # one year at 10% return on equity
    c = checklists.coffee_can(h, lender=False)
    assert c["pass"] is False and any(not r["ok"] for r in c["rows"])


def test_coffee_can_slow_sales_year_fails():
    h = _hist(11, start=2015)
    h.loc[pd.Timestamp("2022-03-31"):, "sales"] *= 0.9
    assert checklists.coffee_can(h, lender=False)["pass"] is False


def test_coffee_can_seven_years_labelled():
    c = checklists.coffee_can(_hist(7, start=2020), lender=False)          # 7 filings, 6 with a year before them to grow from
    assert c["pass"] is True and c["years"] == 6 and c["label"] == "6 of 10 years"


def test_coffee_can_too_new_under_five():
    c = checklists.coffee_can(_hist(4, start=2023), lender=False)
    assert c["pass"] is None and c["label"] == "too new"


def test_coffee_can_negative_equity_year_fails():
    c = checklists.coffee_can(_hist(8, start=2019, equity=[500, 500, -100, 500, 500, 500, 500, 500]), lender=False)
    assert c["pass"] is False


def test_coffee_can_skips_sales_growth_across_gst():
    h = _hist(11, start=2014)
    h.loc[pd.Timestamp("2017-03-31"), "sales"] *= 1.5                                # excise counted in FY2017's sales
    c = checklists.coffee_can(h, lender=False)
    assert c["pass"] is True and {r["year"] for r in c["rows"] if r["sales_growth_skipped"]} == {2017, 2018, 2021}


def test_coffee_can_lender_uses_return_on_equity_only():
    h = _hist(10, growth=0.0, start=2016)
    assert checklists.coffee_can(h, lender=True)["pass"] is True


def test_summaries_and_chat_lines_have_both():
    b = {"rules": [{"rule": "Earns 15%+", "pass": False, "shown": "12%", "points": 25}], "passed": 0, "out_of": 4, "score": 50,
         "pass": False, "breaker": "return on equity under 15%"}
    c = {"pass": True, "years": 7, "label": "7 of 10 years", "rows": []}
    assert checklists.summary("buffett", b) == "Buffett 50/100, fails (return on equity under 15%)"
    assert checklists.summary("coffee_can", c) == "Coffee Can passes, 7 of 10 years"
    assert checklists.summary("coffee_can", {"pass": None, "label": "too new"}) == "Coffee Can: too new"
    lines = checklists.checklist_lines({"buffett": b, "coffee_can": c})
    assert lines[0].startswith("Buffett check (Python rules): 50/100, fails") and lines[1].startswith("Coffee Can check (Python rules): passes")


def test_annual_results_fetched_only_when_stale(monkeypatch):
    from datetime import date
    from stock_research import annual_results, research
    asked = []
    monkeypatch.setattr(annual_results, "fetch", lambda s, years=None: asked.append((s, years)) or 1)
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: None)
    research._refresh_annual("ITC", today=date(2026, 12, 29))
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: {"at": "2026-12-01T10:00:00", "saved": 12, "complete": True})
    research._refresh_annual("ITC", today=date(2026, 12, 29))
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: {"at": "2026-08-01T10:00:00", "saved": 12, "complete": True})
    research._refresh_annual("ITC", today=date(2026, 12, 29))
    assert asked == [("ITC", 12), ("ITC", 12)]


def test_coffee_can_counts_only_years_with_return_on_equity():
    h = _hist(11, start=2015)
    h.loc[pd.Timestamp("2017-03-31"):pd.Timestamp("2024-03-31"), "equity"] = float("nan")
    c = checklists.coffee_can(h, lender=False)
    assert c["years"] == 2 and c["pass"] is None and c["label"] == "too new"


def test_coffee_can_skips_sales_growth_in_the_covid_year():
    h = _hist(11, start=2016)
    h.loc[pd.Timestamp("2021-03-31"):, "sales"] *= 0.9                               # FY2021 sales fell 10%, then grew again
    c = checklists.coffee_can(h, lender=False)
    assert c["pass"] is True and 2021 in {r["year"] for r in c["rows"] if r["sales_growth_skipped"]}


def test_return_on_equity_still_checked_in_the_covid_year():
    h = _hist(11, start=2016)
    h.loc[pd.Timestamp("2021-03-31"), "net_profit"] = 50.0                          # 10% return on equity in FY2021
    assert checklists.coffee_can(h, lender=False)["pass"] is False


def test_coffee_can_bar_is_11_percent_return_on_equity():
    assert checklists.coffee_can(_hist(11, start=2015, roe=0.12), lender=False)["pass"] is True
    assert checklists.coffee_can(_hist(11, start=2015, roe=0.105), lender=False)["pass"] is False


def test_refresh_retries_an_incomplete_fetch_but_not_an_empty_one(monkeypatch):   # 1, 11
    from datetime import date
    from stock_research import annual_results, research
    asked = []
    monkeypatch.setattr(annual_results, "fetch", lambda s, years=None: asked.append(s) or 0)
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: {"at": "2026-12-20T10:00:00", "saved": 0, "complete": True})
    research._refresh_annual("EMPTY", today=date(2026, 12, 29))
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: {"at": "2026-12-20T10:00:00", "saved": 3, "complete": False})
    research._refresh_annual("PART", today=date(2026, 12, 29))
    assert asked == ["PART"]


def test_coffee_can_window_is_the_last_ten_fiscal_years_not_ten_rows():          # 4
    h = _hist(13, start=2014).drop([pd.Timestamp("2016-03-31"), pd.Timestamp("2019-03-31")])   # 11 rows, FY2014-FY2026, 2 gaps
    c = checklists.coffee_can(h, lender=False)
    assert min(r["year"] for r in c["rows"]) == 2017 and c["label"] == "8 of 10 years"


def test_chat_lines_say_whether_the_adjustment_applies():                         # 13
    from stock_research import investor_backtest
    investor_backtest.save({"years": [], "wins": 4, "judged": 9, "kept": False})
    lines = checklists.checklist_lines({"coffee_can": {"pass": None, "label": "too new", "rows": []}})
    assert any(l.startswith("Past test (") and "4 of 9" in l for l in lines)


def test_an_incomplete_fetch_waits_a_day_before_retrying(monkeypatch):           # review: retry storm
    from datetime import date
    from stock_research import annual_results, research
    asked = []
    monkeypatch.setattr(annual_results, "fetch", lambda s, years=None: asked.append(s) or 11)
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: {"at": "2026-12-29T09:00:00", "saved": 11, "complete": False})
    research._refresh_annual("SAMEDAY", today=date(2026, 12, 29))
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: {"at": "2026-12-27T09:00:00", "saved": 11, "complete": False})
    research._refresh_annual("LATER", today=date(2026, 12, 29))
    assert asked == ["LATER"]


def test_a_failing_yearly_results_step_does_not_stop_the_analysis(monkeypatch):  # review: uncaught errors
    from stock_research import annual_results, research
    monkeypatch.setattr(annual_results, "last_fetch", lambda s: (_ for _ in ()).throw(RuntimeError("database is locked")))
    assert research._refresh_annual("X") == 0
