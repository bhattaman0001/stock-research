"""NSE's yearly results: parsed to ₹ crore, stored, and read back on one basis per company."""

import pandas as pd
import pytest

from stock_research import annual_results


def _list_row(year, basis, seq, filed="20-May"):
    return {"toDate": f"31-Mar-{year}", "consolidated": basis, "period": "Annual", "relatingTo": "Annual", "audited": "Audited",
            "params": f"P{year}{basis[:3]}", "seqNumber": str(seq), "industry": "-", "oldNewFlag": None, "format": "Old",
            "broadCastDate": f"{filed}-{year} 17:00:00"}


def _detail(sales, profit, pdup, res):
    return {"resultsData2": {"re_net_sale": sales, "re_net_profit": profit, "re_pdup": pdup, "re_res_reval": res}}


def _fake(rows, details):
    def get(path):
        if path.startswith("/api/corporates-financial-results?"):
            return rows
        seq = path.split("seq_id=")[1].split("&")[0]
        return details[seq]
    return get


def test_old_format_row_parsed_to_crore():
    rows = [_list_row(2012, "Non-Consolidated", 95600)]
    n = annual_results.fetch("ITC", get=_fake(rows, {"95600": _detail("2479843", "616237", "78184", "1795700")}))
    assert n == 1
    h = annual_results.history("ITC", stmt_fn=lambda s, k: pd.DataFrame())
    r = h.loc[pd.Timestamp("2012-03-31")]
    assert r["sales"] == pytest.approx(24798.43) and r["net_profit"] == pytest.approx(6162.37)
    assert r["equity"] == pytest.approx(18738.84)


def _years(basis, years, seq0):
    return [_list_row(y, basis, seq0 + y) for y in years]


def _details(rows):
    return {r["seqNumber"]: _detail("100000", "20000", "1000", "99000") for r in rows}


def test_one_basis_consolidated_when_complete():
    rows = _years("Consolidated", range(2015, 2025), 0) + _years("Non-Consolidated", range(2015, 2025), 10000)
    annual_results.fetch("AAA", get=_fake(rows, _details(rows)))
    h = annual_results.history("AAA", stmt_fn=lambda s, k: pd.DataFrame())
    assert set(h["basis"]) == {"Consolidated"} and len(h) == 10


def test_falls_back_to_standalone_when_consolidated_has_gaps():
    rows = _years("Consolidated", [2016, 2018, 2024], 0) + _years("Non-Consolidated", range(2015, 2025), 10000)
    annual_results.fetch("BBB", get=_fake(rows, _details(rows)))
    h = annual_results.history("BBB", stmt_fn=lambda s, k: pd.DataFrame())
    assert set(h["basis"]) == {"Non-Consolidated"} and len(h) == 10


def test_newer_years_filled_from_stored_statements():
    rows = _years("Consolidated", range(2020, 2025), 0)
    annual_results.fetch("CCC", get=_fake(rows, _details(rows)))
    when = pd.Timestamp("2025-03-31")
    inc = pd.DataFrame({when: {"Total Revenue": 1.2e12, "Net Income": 2.5e11}})
    bal = pd.DataFrame({when: {"Stockholders Equity": 1.1e12}})
    h = annual_results.history("CCC", stmt_fn=lambda s, k: {"income": inc, "balance": bal}[k])
    assert h.loc[when, "sales"] == pytest.approx(120000.0) and h.loc[when, "equity"] == pytest.approx(110000.0)


def test_unreachable_saves_nothing():
    def boom(path):
        raise ConnectionError("NSE down")
    assert annual_results.fetch("DDD", get=boom) == 0
    assert annual_results.history("DDD", stmt_fn=lambda s, k: pd.DataFrame()).empty


def test_original_filing_wins_over_later_restatement():
    rows = [_list_row(2016, "Non-Consolidated", 1, filed="23-May"), _list_row(2016, "Non-Consolidated", 2, filed="09-Jun")]
    rows[1]["broadCastDate"] = "09-Jun-2017 09:44:08"
    det = {"1": _detail("3647527", "929000", "80472", "3207187"), "2": _detail("5194457", "929000", "80472", "40851.71")}
    annual_results.fetch("EEE", get=_fake(rows, det))
    h = annual_results.history("EEE", stmt_fn=lambda s, k: pd.DataFrame())
    assert h.iloc[0]["sales"] == pytest.approx(36475.27)


def test_equity_out_of_line_with_neighbours_is_dropped():
    rows = _years("Non-Consolidated", range(2014, 2019), 0)
    det = {r["seqNumber"]: _detail("3600000", "900000", "80472", "3207187") for r in rows}
    det[str(2016)] = _detail("100000", "20000", "80472", "40851.71")     # reserves in crore, not lakh
    annual_results.fetch("FFF", get=_fake(rows, det))
    h = annual_results.history("FFF", stmt_fn=lambda s, k: pd.DataFrame())
    assert pd.isna(h.loc[pd.Timestamp("2016-03-31"), "equity"]) and h["equity"].notna().sum() == 4


def test_card_fetch_takes_one_basis_and_the_last_years():
    rows = _years("Consolidated", range(2010, 2025), 0) + _years("Non-Consolidated", range(2010, 2025), 10000)
    asked = []
    get = _fake(rows, _details(rows))
    def counting(path):
        asked.append(path)
        return get(path)
    assert annual_results.fetch("GGG", get=counting, years=12) == 12
    assert len(asked) == 13
    h = annual_results.history("GGG", stmt_fn=lambda s, k: pd.DataFrame())
    assert set(h["basis"]) == {"Consolidated"} and h.index.min() == pd.Timestamp("2013-03-31")


def test_yfinance_years_not_added_to_a_standalone_series():
    rows = _years("Non-Consolidated", range(2020, 2025), 0)
    annual_results.fetch("HHH", get=_fake(rows, _details(rows)))
    when = pd.Timestamp("2025-03-31")
    inc = pd.DataFrame({when: {"Total Revenue": 9e12, "Net Income": 2.5e11}})
    bal = pd.DataFrame({when: {"Stockholders Equity": 9e12}})
    h = annual_results.history("HHH", stmt_fn=lambda s, k: {"income": inc, "balance": bal}[k])
    assert when not in h.index


def test_a_symbol_with_an_ampersand_is_encoded():
    asked = []
    def get(path):
        asked.append(path)
        return []
    annual_results.fetch("M&M", get=get)
    assert "symbol=M%26M&" in asked[0]


# ---- deferred review minors

def test_a_fetch_with_failed_details_is_not_complete():                       # 1
    rows = _years("Non-Consolidated", range(2015, 2025), 0)
    det = _details(rows)
    def get(path):
        if "seq_id=2019" in path or "seq_id=2020" in path:
            raise TimeoutError("NSE slow")
        return _fake(rows, det)(path)
    annual_results.fetch("PPP", get=get, years=12)
    f = annual_results.last_fetch("PPP")
    assert f["saved"] == 8 and f["complete"] is False


def test_an_empty_fetch_is_still_recorded():                                   # 11
    annual_results.fetch("ZZZ", get=lambda path: [])
    f = annual_results.last_fetch("ZZZ")
    assert f["saved"] == 0 and f["complete"] is True and f["at"]


def test_no_broadcast_date_falls_back_to_year_end_plus_60_days():              # 3
    rows = [_list_row(2016, "Non-Consolidated", 1)]
    rows[0]["broadCastDate"] = "-"
    annual_results.fetch("QQQ", get=_fake(rows, _details(rows)))
    assert len(annual_results.history("QQQ", before="2016-06-01")) == 1
    assert annual_results.history("QQQ", before="2016-05-29").empty


def test_consolidated_chosen_when_it_covers_the_window():                       # 12
    rows = _years("Consolidated", range(2014, 2026), 0) + _years("Non-Consolidated", range(2012, 2026), 10000)
    annual_results.fetch("RRR", get=_fake(rows, _details(rows)), years=12)
    h = annual_results.history("RRR", stmt_fn=lambda s, k: pd.DataFrame())
    assert set(h["basis"]) == {"Consolidated"} and len(h) == 12


def test_a_unit_slip_year_is_dropped_whole():                                   # 2
    rows = _years("Non-Consolidated", range(2014, 2019), 0)
    det = {r["seqNumber"]: _detail("3600000", "900000", "80472", "3207187") for r in rows}
    det["2016"] = _detail("36000", "9000", "804.72", "32071.87")                 # the whole filing in crore, not lakh
    annual_results.fetch("SSS", get=_fake(rows, det))
    h = annual_results.history("SSS", stmt_fn=lambda s, k: pd.DataFrame())
    assert h.loc[pd.Timestamp("2016-03-31"), ["sales", "net_profit", "equity"]].isna().all()


def test_a_real_jump_in_the_newest_year_is_kept():                              # 2
    rows = _years("Non-Consolidated", range(2014, 2019), 0)
    det = {r["seqNumber"]: _detail("3600000", "900000", "80472", "3207187") for r in rows}
    det["2018"] = _detail("3600000", "900000", "80472", "32071870")             # equity up 10x (a merger) in the newest year
    annual_results.fetch("TTT", get=_fake(rows, det))
    h = annual_results.history("TTT", stmt_fn=lambda s, k: pd.DataFrame())
    assert pd.notna(h.loc[pd.Timestamp("2018-03-31"), "equity"])


def test_fast_real_growth_is_not_a_unit_slip():                                   # review: band too wide
    rows = _years("Non-Consolidated", range(2014, 2019), 0)
    sales = {"2014": "1000000", "2015": "5000000", "2016": "30000000", "2017": "150000000", "2018": "400000000"}
    det = {r["seqNumber"]: _detail(sales[r["seqNumber"]], "100000", "80472", "3207187") for r in rows}
    annual_results.fetch("FAST", get=_fake(rows, det))
    h = annual_results.history("FAST", stmt_fn=lambda s, k: pd.DataFrame())
    assert h["sales"].notna().all()
