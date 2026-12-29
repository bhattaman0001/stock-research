from datetime import date

import numpy as np
import pandas as pd
import pytest

from stock_research import fund_rank as fr

REAL_POSITION = fr.position          # conftest swaps fr.position out for every test; this file tests the real one
REAL_NAVALL = fr._navall_text


@pytest.fixture(autouse=True)
def real_fund_ranking(monkeypatch):
    """conftest blocks fund downloads for every test; here every download is faked, so the real reader is put back."""
    monkeypatch.setattr(fr, "_navall_text", REAL_NAVALL)

NAVALL = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Flexi Cap Fund)

1;INF1;-;Steady Flexi Cap Fund;Direct Plan;Growth;150.0;22-Dec-2026
2;INF2;-;Steady Flexi Cap Fund;Direct Plan;IDCW Payout;150.0;22-Dec-2026
3;INF3;-;Jumpy Flexi Cap Fund;Direct Plan;Growth;150.0;22-Dec-2026
4;INF4;-;Jumpy Flexi Cap Fund;Regular Plan;Growth;140.0;22-Dec-2026
5;INF5;-;Slow Flexi Cap Fund;Direct Plan;Growth;120.0;22-Dec-2026
6;INF6;-;Baby Flexi Cap Fund;Direct Plan;Growth;11.0;22-Dec-2026

Open Ended Schemes(Other Scheme - Index Funds)

7;INF7;-;Abc Nifty 50 Index Fund;Direct Plan;Growth;20.0;22-Dec-2026
8;INF8;-;Abc Nifty Next 50 Index Fund;Direct Plan;Growth;20.0;22-Dec-2026
"""


def navall_get(url):
    return NAVALL.encode()


def fake_mfapi(paths: dict[int, np.ndarray]):
    """mfapi.in answers for each code: daily NAVs ending 22 Dec 2026."""
    def get(url):
        code = int(url.rsplit("/", 1)[-1])
        nav = paths[code]
        idx = pd.bdate_range(end="2026-12-22", periods=len(nav))
        return {"meta": {"scheme_name": f"Fund {code}", "fund_house": "X", "scheme_category": "Equity Scheme - Flexi Cap Fund"},
                "data": [{"date": d.strftime("%d-%m-%Y"), "nav": f"{v:.4f}"} for d, v in zip(idx[::-1], nav[::-1])]}
    return get


def paths():
    n = 252 * 6
    t = np.arange(n)
    rng = np.random.default_rng(0)
    return {1: 100 * 1.13 ** (t / 252) * (1 + 0.01 * np.sin(t / 30)),                              # 13% a year, smooth
            3: 100 * 1.15 ** (t / 252) * np.exp(np.cumsum(rng.normal(0, 0.02, n)) * 0.6 - 0.0) ,  # a bit more, much jumpier
            5: 100 * 1.06 ** (t / 252),                                                           # 6% a year, smooth
            6: 10 * 1.10 ** (np.arange(252) / 252)}                                               # only 1 year old


def test_the_universe_keeps_direct_growth_only_and_filters_index_names():
    flexi = fr.universe("Flexi Cap", navall_get)
    assert [f["code"] for f in flexi] == [1, 3, 5, 6]               # no IDCW, no Regular plan
    assert [f["code"] for f in fr.universe("Nifty 50 Index", navall_get)] == [7]     # not 'Nifty Next 50'


def test_xirr_matches_a_known_rate():
    flows = [(date(2025, 1, 1), -100.0), (date(2026, 1, 1), 110.0)]
    assert fr.xirr(flows) == pytest.approx(0.10, abs=1e-3)
    assert fr.xirr([(date(2025, 1, 1), -100.0)]) is None


def test_a_sip_into_a_steady_10pc_fund_earns_about_10pc():
    idx = pd.bdate_range(end="2026-12-22", periods=252 * 4)
    nav = pd.Series(100 * 1.10 ** (np.arange(len(idx)) / 252), index=idx)
    assert fr.sip_xirr(nav, 3) == pytest.approx(0.10, abs=0.01)
    assert fr.cagr(nav, 3) == pytest.approx(0.10, abs=0.01)
    assert fr.max_drawdown(nav) == pytest.approx(0.0, abs=1e-9)


def test_the_category_is_ranked_best_first_and_a_young_fund_is_left_out():
    res = fr.rank_category("Flexi Cap", get=fake_mfapi(paths()), navall_get=navall_get)
    codes = [r["code"] for r in res["rows"]]
    assert 6 not in codes and res["skipped"] == 1                    # under 3 years of history
    assert codes[-1] == 5                                            # the slow fund is last
    assert [r["rank"] for r in res["rows"]] == [1, 2, 3] and res["rows"][0]["score"] >= res["rows"][1]["score"]
    again = fr.rank_category("Flexi Cap")                            # cached: no downloads needed
    assert [r["code"] for r in again["rows"]] == codes


def test_a_fund_knows_its_place_and_the_lines_name_the_best(monkeypatch):
    fr.rank_category("Flexi Cap", get=fake_mfapi(paths()), navall_get=navall_get)
    pos = REAL_POSITION(5, "Equity Scheme - Flexi Cap Fund", "Slow Flexi Cap Fund")
    assert pos["rank"] == 3 and pos["count"] == 3
    lines = fr.rank_lines(pos)
    assert lines[0].startswith("Rank in its category (Flexi Cap") and "#3 of 3" in lines[0]
    assert any(l.startswith("Best in Flexi Cap:") for l in lines)
    assert REAL_POSITION(5, "Exchange Traded Funds (ETFs) - Gold ETF") is None      # ETFs have their own tab: not ranked here


# ---- Plan 10: every AMFI category

NAVALL10 = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date
Open Ended Schemes(Equity Scheme - Large Cap Fund)
1;x;y;Alpha Large Cap Fund - Direct Plan - Growth;100;29-Dec-2026
Open Ended Schemes(Equity Schemes - Large Cap Fund)
2;x;y;Beta Large Cap Fund - Direct Plan - Growth;100;29-Dec-2026
3;x;y;Beta Large Cap Fund - Regular Plan - Growth;100;29-Dec-2026
Open Ended Schemes(Equity Schemes - Thematic Fund)
4;x;y;Gamma Manufacturing Fund - Direct Plan - Growth;100;29-Dec-2026
Open Ended Schemes(Income/Debt Oriented Schemes - Short Term Fund)
5;x;y;Delta Short Term Fund - Direct Plan - Growth;100;29-Dec-2026
Open Ended Schemes(Debt Scheme - Short Duration Fund)
6;x;y;Eps Short Duration Fund - Direct Plan - Growth;100;29-Dec-2026
Open Ended Schemes(Exchange Traded Funds (ETFs) - Gold ETF)
7;x;y;Zeta Gold ETF;100;29-Dec-2026
Open Ended Schemes(Other Scheme - Index Funds)
8;x;y;Eta Nifty 50 Index Fund - Direct Plan - Growth;100;29-Dec-2026
9;x;y;Theta Nifty SDL Apr 2030 Index Fund - Direct Plan - Growth;100;29-Dec-2026
Close Ended Schemes(Income)
10;x;y;Iota FMP Series 1 - Direct Plan - Growth;100;29-Dec-2026
"""


def test_categories_come_from_amfi_headings():
    cats = fr.categories(text=NAVALL10)
    assert {"Large Cap", "Sectoral / Thematic", "Short Duration Debt", "Index Funds (equity)", "Index Funds (debt)"} <= set(cats)
    assert not any("ETF" in c for c in cats) and "Income" not in cats                 # ETFs have their own tab; closed-ended left out


def test_old_and_new_amfi_names_merge_into_one_category():
    get = lambda url: NAVALL10.encode()
    assert {f["code"] for f in fr.universe("Large Cap", get=get)} == {1, 2}     # both namings; Regular plan left out
    assert {f["code"] for f in fr.universe("Short Duration Debt", get=get)} == {5, 6}
    assert {f["code"] for f in fr.universe("Index Funds (debt)", get=get)} == {9}
    assert {f["code"] for f in fr.universe("Nifty 50 Index", get=get)} == {8}


def test_a_funds_own_category_text_maps_to_the_same_label():
    assert fr.category_of("Equity Scheme - Large Cap Fund") == "Large Cap"
    assert fr.category_of("Income/Debt Oriented Schemes - Short Term Fund") == "Short Duration Debt"
    assert fr.category_of("Exchange Traded Funds (ETFs) - Gold ETF") is None


def test_saved_categories_are_the_ones_ranked_before():
    import json
    from contextlib import closing
    with closing(fr._connect()) as conn, conn:
        conn.execute("INSERT INTO fund_rank VALUES (?, ?, ?)", ("Gilt", "2026-12-29T10:00:00", json.dumps([])))
    assert fr.saved_categories() == ["Gilt"]


def test_a_fund_under_an_old_bare_heading_is_not_dropped():
    assert fr.category("Income", "Old Income Fund - Direct Plan - Growth") == "Debt (other)"
    assert fr.category("Equity Scheme - Something New Fund") == "Equity (other)"


def test_young_funds_are_listed_as_too_new():
    res = fr.rank_category("Flexi Cap", get=fake_mfapi(paths()), navall_get=navall_get)
    assert [y["code"] for y in res["young"]] == [6] and res["young"][0]["years"] < 3
    assert [y["code"] for y in fr.cached("Flexi Cap")["young"]] == [6]
    from stock_research import discover
    out = discover.funds("Flexi Cap", rank_fn=lambda c: fr.cached(c), n=None)
    baby = next(f for f in out if f["code"] == 6)
    assert baby["call"] == "Too new to rank" and baby["rank"] is None and len(out) == 4


def test_one_failed_category_does_not_stop_the_rest():
    done = []
    def rank(cat, force=False):
        if cat == "Gilt":
            raise ValueError("AMFI down")
        done.append(cat)
    fr.rank_all(cats=["Large Cap", "Gilt", "Liquid"], rank_fn=rank)
    st = fr.rank_all_status()
    assert done == ["Large Cap", "Liquid"] and st["failed"] == {"Gilt": "ValueError"} and (st["done"], st["total"]) == (3, 3)


def test_a_second_ranking_job_is_refused_while_one_runs():
    import threading, time
    gate = threading.Event()
    assert fr.rank_all_start(cats=["A"], rank_fn=lambda c, force=False: gate.wait(2)) is True
    assert fr.rank_all_start(cats=["A"], rank_fn=lambda c, force=False: None) is False
    gate.set()
    for _ in range(100):
        if not fr.rank_all_status()["running"]:
            break
        time.sleep(0.02)


# ---- Plan 10 review fixes

def test_the_heading_decides_index_funds_before_the_name():
    assert fr.category("Index Funds - Equity Funds", "Groww Nifty PSU Bank Index Fund") == "Index Funds (equity)"
    assert fr.category("Other Scheme - Index Funds", "SBI BSE PSU BANK INDEX FUND") == "Index Funds (equity)"
    assert fr.category("Index Funds - Hybrid Fund", "HDFC Nifty LargeMidcap250 Plus 8-13 yr G-sec 70:30 Index Fund") == "Index Funds (hybrid)"
    assert fr.category("Other Scheme - Index Funds", "Theta Nifty SDL Apr 2030 Index Fund") == "Index Funds (debt)"
    assert fr.category("Other Scheme - Index Funds", "Abc CRISIL IBX PSU Bond Index Fund") == "Index Funds (debt)"


def test_a_failed_download_is_not_called_young():
    good = fake_mfapi(paths())
    def get(url):
        if url.endswith("/3"):
            raise TimeoutError("mfapi slow")
        return good(url)
    res = fr.rank_category("Flexi Cap", get=get, navall_get=navall_get)
    assert [y["code"] for y in res["young"]] == [6] and res["failed"] == [3]


def test_failed_downloads_fall_back_to_saved_prices_or_save_nothing():
    def boom(url):
        raise ConnectionError("mfapi down")
    with pytest.raises(ValueError):                                                   # never downloaded: nothing to rank, nothing saved
        fr.rank_category("Flexi Cap", get=boom, navall_get=navall_get, force=True)
    assert fr.cached("Flexi Cap") is None
    fr.rank_category("Flexi Cap", get=fake_mfapi(paths()), navall_get=navall_get)
    before = fr.cached("Flexi Cap")
    again = fr.rank_category("Flexi Cap", get=boom, navall_get=navall_get, force=True)   # saved prices still rank them
    assert [r["code"] for r in again["rows"]] == [r["code"] for r in before["rows"]] and again["failed"] == []


def test_an_empty_download_does_not_wipe_saved_prices():
    fr.history(1, get=fake_mfapi(paths()))
    n = len(fr.history(1))
    fr.history(1, get=lambda url: {"meta": {}, "data": []})
    assert len(fr.history(1)) == n


def test_nifty_50_is_not_a_second_listed_category():
    assert "Nifty 50 Index" not in fr.categories(text=NAVALL10)


def test_a_download_that_fails_once_is_retried():
    good, tries = fake_mfapi(paths()), {}
    def flaky(url):
        tries[url] = tries.get(url, 0) + 1
        if url.endswith("/3") and tries[url] == 1:
            raise TimeoutError("busy")
        return good(url)
    res = fr.rank_category("Flexi Cap", get=flaky, navall_get=navall_get)
    assert res["failed"] == [] and 3 in [r["code"] for r in res["rows"]]
