"""The past test of Coffee Can: passes chosen only from filings public at each start, judged over the next 3 years."""

import pandas as pd

from stock_research import investor_backtest


def _hist(roe, filed_year_offset=0):
    idx = pd.to_datetime([f"{y}-03-31" for y in range(2005, 2024)])
    return pd.DataFrame({"sales": [100 * 1.15 ** i for i in range(len(idx))], "net_profit": [roe * 50] * len(idx),
                         "equity": [50.0] * len(idx), "filed": [f"{y + filed_year_offset}-05-20T17:00:00" for y in range(2005, 2024)]},
                        index=idx)


def _prices(rise):
    idx = pd.bdate_range("2015-06-01", "2026-12-23")
    return pd.DataFrame({s: [100 * (1 + r) ** (i / 250) for i in range(len(idx))] for s, r in rise.items()}, index=idx)


def _run(hists, rise, nifty_rise=0.10, years=range(2015, 2024), min_group=1, lender_fn=None, px=None):
    px = _prices(rise) if px is None else px
    def history_fn(symbol, before):
        h = hists[symbol]
        return h[h["filed"] < before]
    return investor_backtest.run(start_years=years, universe_fn=lambda day: list(hists), history_fn=history_fn,
                                 prices=px, nifty=_prices({"N": nifty_rise})["N"], min_group=min_group, lender_fn=lender_fn)


def test_kept_when_passes_beat_rest_most_years():
    out = _run({"GOOD": _hist(0.25), "GOOD2": _hist(0.3), "BAD": _hist(0.05), "BAD2": _hist(0.08)},
               {"GOOD": 0.2, "GOOD2": 0.18, "BAD": 0.05, "BAD2": 0.06})
    assert out["kept"] is True and len(out["years"]) == 9
    y = out["years"][0]
    assert y["passes"] == 2 and y["rest"] == 2 and y["passes_median"] > y["rest_median"]


def test_dropped_otherwise():
    out = _run({"GOOD": _hist(0.25), "GOOD2": _hist(0.3), "BAD": _hist(0.05), "BAD2": _hist(0.08)},
               {"GOOD": 0.02, "GOOD2": 0.03, "BAD": 0.15, "BAD2": 0.2})
    assert out["kept"] is False


def test_uses_only_filings_before_start():
    late = _hist(0.25, filed_year_offset=30)          # every filing broadcast long after the test dates: nothing is known
    out = _run({"LATE": late, "GOOD": _hist(0.25), "BAD": _hist(0.05)}, {"LATE": 0.5, "GOOD": 0.2, "BAD": 0.05})
    assert all(y["passes"] == 1 and y["unknown"] == 1 for y in out["years"])


def test_cost_taken_off_and_nifty_reported():
    out = _run({"GOOD": _hist(0.25), "BAD": _hist(0.05)}, {"GOOD": 0.0, "BAD": 0.0}, nifty_rise=0.0)
    y = out["years"][0]
    assert abs(y["passes_median"] + investor_backtest.COST) < 1e-6 and abs(y["nifty"]) < 1e-6


def test_missing_prices_are_counted_and_a_mostly_unpriced_year_is_not_judged():
    hists = {"GOOD": _hist(0.25), "BAD": _hist(0.05), "GONE1": _hist(0.05), "GONE2": _hist(0.05), "GONE3": _hist(0.05)}
    out = _run(hists, {"GOOD": 0.2, "BAD": 0.05})
    y = out["years"][0]
    assert y["unpriced"] == 3 and y["judged"] is False and out["judged"] == 0 and out["kept"] is None


def test_runner_builds_inputs_from_files(tmp_path):
    iv = tmp_path / "broad" / "intervals"; iv.mkdir(parents=True)
    for name in ("NIFTY100", "NIFTYMIDCAP150"):
        (iv / f"{name}.csv").write_text("current_symbol,symbol_at_entry,start,end,company,start_is_index_start\n"
                                        "AAA,AAA,2015-01-01,,A Ltd,True\nOLD,OLD,2015-01-01,2016-01-01,O Ltd,True\n")
    fn = investor_backtest.universe_from(tmp_path)
    assert fn(pd.Timestamp("2015-09-01")) == ["AAA", "OLD"] and fn(pd.Timestamp("2017-09-01")) == ["AAA"]



# ---- deferred review minors

def test_a_year_needs_five_in_each_group_to_be_judged():                         # 7
    hists = {"GOOD": _hist(0.25), "BAD": _hist(0.05)}
    out = _run(hists, {"GOOD": 0.2, "BAD": 0.05}, min_group=investor_backtest.MIN_GROUP)
    assert out["judged"] == 0 and out["kept"] is None and all(not y["judged"] for y in out["years"])


def test_lenders_come_from_the_lender_rule_or_missing_sales():                   # 6
    slow = _hist(0.25)
    slow["sales"] = 100.0                                                          # sales known but flat: fails as a company
    out = _run({"BANKLIKE": slow, "BAD": _hist(0.05)}, {"BANKLIKE": 0.2, "BAD": 0.05}, lender_fn=lambda s: False, years=[2015])
    assert out["years"][0]["passes"] == 0
    out = _run({"BANKLIKE": slow, "BAD": _hist(0.05)}, {"BANKLIKE": 0.2, "BAD": 0.05}, lender_fn=lambda s: s == "BANKLIKE", years=[2015])
    assert out["years"][0]["passes"] == 1                                          # the rule says lender: return on equity only


def test_a_stale_start_price_leaves_the_share_out():                             # 8
    px = _prices({"GOOD": 0.2, "BAD": 0.05})
    px.loc[pd.Timestamp("2015-07-01"):, "BAD"] = float("nan")                     # stopped trading two months before the start
    out = _run({"GOOD": _hist(0.25), "BAD": _hist(0.05)}, {}, px=px)
    assert out["years"][0]["unpriced"] == 1 and out["years"][0]["rest"] == 0


def test_a_lender_unknown_to_the_rule_is_still_caught_by_missing_sales():       # review: old lenders
    h = _hist(0.25)
    h["sales"] = float("nan")
    out = _run({"OLDBANK": h, "BAD": _hist(0.05)}, {"OLDBANK": 0.2, "BAD": 0.05}, lender_fn=lambda s: False, years=[2015])
    assert out["years"][0]["passes"] == 1


def test_summaries_when_no_year_could_be_judged():                               # review: kept None
    r = {"at": "2026-12-29T22:00:00", "wins": 0, "judged": 0, "kept": None}
    assert "undecided" in investor_backtest.summary(r, short=True) and "adjustment on" in investor_backtest.summary(r, short=True)
    assert "under 5" in investor_backtest.summary(r)
