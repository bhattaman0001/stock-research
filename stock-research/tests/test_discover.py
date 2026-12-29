from datetime import date

import pytest

from stock_research import discover


def test_funds_list_the_top_of_a_category_with_the_apps_call():
    rows = [{"code": i, "name": f"Fund {i}", "rank": i, "score": 100 - i, "cagr3": 0.20 - i / 100, "max_drawdown": -0.1}
            for i in range(1, 9)]
    out = discover.funds("Corporate Bond", rank_fn=lambda c: {"rows": rows, "count": 8}, n=3)
    assert [r["name"] for r in out] == ["Fund 1", "Fund 2", "Fund 3"]
    assert out[0]["call"] == "Invest" and out[0]["of"] == 8 and out[0]["return_3y"] == 0.19


def test_schemes_are_ranked_by_return_after_your_tax():
    out = discover.schemes(slab=30.0, gsec=0.07)
    after = [r["after_tax"] for r in out]
    assert after == sorted(after, reverse=True) and len(out) >= 6
    ppf = next(r for r in out if r["key"] == "ppf")
    assert ppf["after_tax"] == ppf["rate"]                       # tax-free


ETF_ROWS = [
    {"symbol": "NIFTYBEES", "assets": "Nifty 50", "ltP": "288.76", "nav": "291.33", "perChange365d": "12.1", "trdVal": "1854074469"},
    {"symbol": "JUNIORBEES", "assets": "Nifty Next 50", "ltP": "700", "nav": "701", "perChange365d": "18.0", "trdVal": "300000000"},
    {"symbol": "TINYETF", "assets": "Nifty 50", "ltP": "100", "nav": "100", "perChange365d": "30.0", "trdVal": "5000"},
    {"symbol": "GOLDBEES", "assets": "Gold", "ltP": "102.92", "nav": "101.80", "perChange365d": "25.0", "trdVal": "2097977529"},
    {"symbol": "SBIGOLD", "assets": "Gold", "ltP": "100", "nav": "100", "perChange365d": "0", "trdVal": "200000000"},
    {"symbol": "LIQUIDETF", "assets": "Nifty 1D Rate Index", "ltP": "1000", "nav": "1000", "perChange365d": "5.1", "trdVal": "200000000"},
    {"symbol": "MON100", "assets": "Nasdaq100", "ltP": "283.45", "nav": "252.98", "perChange365d": "40.0", "trdVal": "123919234"}]


def test_every_etf_is_listed_with_its_group_and_thin_ones_are_marked():
    out = discover.etfs(rows_fn=lambda: ETF_ROWS)
    assert len(out) == len(ETF_ROWS)                                                  # nothing left out
    by = {r["symbol"]: r for r in out}
    assert by["TINYETF"]["thin"] and by["TINYETF"]["call"] == "Don't invest"          # trades too little: never a buy
    assert by["GOLDBEES"]["group"] == "gold" and by["MON100"]["group"] == "international" and by["MON100"]["call"] == "Wait"
    assert not by["NIFTYBEES"]["thin"]
    gold = [r for r in out if r["group"] == "gold"]
    assert gold[-1]["return_1y"] is None                                              # NSE's 0 means no 1-year figure: last in its group


def test_bonds_are_kept_only_in_the_a_aa_and_aaa_series_with_python_worked_yields():
    rows = [
        {"symbol": "AAA1", "ltP": "1000", "coupr": "8.0", "face_value": "1000", "maturity_date": "25-Dec-2029",
         "credit_rating": "AAA/Stable", "trdValcsv": 500000},
        {"symbol": "AA1", "ltP": "1000", "coupr": "10.0", "face_value": "1000", "maturity_date": "25-Jun-2029",
         "credit_rating": "AA-/Stable, AA/Stable", "trdValcsv": 500000},
        {"symbol": "A1", "ltP": "1000", "coupr": "12.0", "face_value": "1000", "maturity_date": "25-Dec-2028",
         "credit_rating": "A+/Stable", "trdValcsv": 500000},
        {"symbol": "BBB1", "ltP": "1000", "coupr": "13.0", "face_value": "1000", "maturity_date": "25-Dec-2028",
         "credit_rating": "BBB+/Stable", "trdValcsv": 500000},
        {"symbol": "AA2", "ltP": "1000", "coupr": "9.0", "face_value": "1000", "maturity_date": "25-Jun-2029",
         "credit_rating": "AA/Stable", "trdValcsv": 500000},
        {"symbol": "OLD", "ltP": "1000", "coupr": "9.0", "face_value": "1000", "maturity_date": "25-Dec-2025",
         "credit_rating": "AAA/Stable", "trdValcsv": 500000}]
    rows += [{"symbol": "THIN", "ltP": "1000", "coupr": "9.0", "face_value": "1000", "maturity_date": "25-Jun-2029",
              "credit_rating": "AA/Stable", "trdValcsv": 2000},
             {"symbol": "PP", "ltP": "1000", "coupr": "9.0", "face_value": "1000", "maturity_date": "25-Jun-2029",
              "credit_rating": "AA++/STABLE, AA++/STABLE", "trdValcsv": 500000},
             {"symbol": "JUNK", "ltP": "400", "coupr": "9.0", "face_value": "1000", "maturity_date": "25-Jun-2028",
              "credit_rating": "A/Stable", "trdValcsv": 500000}]
    res = discover.bonds(slab=30.0, gsec=0.07, rows_fn=lambda: rows, names_fn=lambda: {"AA1": "Some Finance Ltd", "AA2": "Some Finance Ltd"},
                         today=date(2026, 12, 25))
    by = {r["symbol"]: r for r in res["rows"]}
    assert set(by) == {"AAA1", "AA1", "A1", "AA2", "THIN", "PP"}                       # both Some Finance bonds kept; BBB, maturing, junk out
    aa = by["AA1"]
    assert aa["name"] == "Some Finance Ltd" and aa["series"] == "AA" and aa["rating"] == "AA-" and abs(aa["ytm"] - 0.10) < 0.002
    assert abs(aa["after_tax"] - aa["ytm"] * 100 * (1 - 0.3 * 1.04)) < 1e-9
    assert round(aa["minimum"]) == 1050      # one bond: ₹1,000 plus half a year of 10% interest built up since its last coupon
    assert by["AAA1"]["call"] == "Buy" and by["A1"]["call"] == "Buy a small part"
    assert by["THIN"]["thin"] and by["THIN"]["call"] == "Wait" and not by["AA1"]["thin"]
    assert by["PP"]["rating"] == "AA+"
    assert res["left_out"] == {"below_a": 1, "unrated": 0, "high_yield": 0, "no_yield": 1, "maturing": 1, "no_maturity": 0, "no_coupon": 0}


def test_a_trust_list_uses_the_reit_rules():
    card = {"metrics": {"distribution_yield": 0.075, "distribution_payout_of_ocf": 0.8, "net_debt_to_assets": 0.3}, "quality": {"score": 70}}
    out = discover.reits(gsec=0.065, trusts_fn=lambda: [("EMBASSY", "EMBASSY OFFICE PARKS REIT", "REIT")], card_fn=lambda s: card,
                         prices_fn=lambda: {})
    assert out[0]["call"] == "Invest" and out[0]["kind"] == "REIT" and out[0]["yield"] == 0.075


def test_a_trust_yahoo_does_not_cover_gets_its_yield_from_nse_prices_and_payouts():
    actions = [{"exDate": "12-Nov-2026", "subject": "Distribution - Rs 2.529 Per Unit Consisting Of Rs 2.518 Per Unit As Interest"},
               {"exDate": "12-Aug-2026", "subject": "Distribution - Rs 3.187 Per Unit"},
               {"exDate": "15-May-2026", "subject": "Distribution - Re 1.970 Per Unit"},
               {"exDate": "20-Mar-2026", "subject": "Distribution - Rs 1.160 Per Unit"},
               {"exDate": "10-Nov-2025", "subject": "Distribution - Rs 9.000 Per Unit"}]          # over a year ago: not counted
    assert round(discover.nse_payouts("NHIT", today=date(2026, 12, 25), get=lambda p: actions), 3) == 8.846
    out = discover.reits(gsec=0.065, trusts_fn=lambda: [("NHIT", "National Highways Infra Trust", "InvIT")], card_fn=lambda s: {},
                         prices_fn=lambda: {"NHIT": (168.25, 4.6e7)}, payouts_fn=lambda s: 8.846)
    r = out[0]
    assert round(r["yield"], 4) == round(8.846 / 168.25, 4) and r["traded"] == 4.6e7 and r["call"] == "Wait"   # 5.3% is below the 6.5% bond


def test_a_trust_that_trades_too_little_is_a_wait():
    out = discover.reits(gsec=0.065, trusts_fn=lambda: [("THIN", "Thin Trust", "InvIT")], card_fn=lambda s: {},
                         prices_fn=lambda: {"THIN": (100.0, 6e5)}, payouts_fn=lambda s: 9.7)
    assert out[0]["call"] == "Wait" and out[0]["thin"]


def test_lock_in_reads_plainly():
    assert discover.years_text(9.58333) == "9 years 7 months" and discover.years_text(1) == "1 year" and discover.years_text(5) == "5 years"


def test_the_trust_list_is_saved_and_shown_again_after_a_restart(tmp_path, monkeypatch):
    from stock_research import config
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    assert discover.latest_reits() is None
    rows = [{"symbol": "PGINVIT", "name": "Powergrid", "kind": "InvIT", "yield": 0.13, "payout_of_cash": 0.93, "debt_to_assets": None,
             "traded": 1.1e8, "thin": False, "call": "Invest", "hold": "5+ years"}]
    discover.save_reits(rows, at="2026-12-25 22:30")
    got = discover.latest_reits()
    assert got == {"at": "2026-12-25 22:30", "rows": rows}


BHAV = b"""SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER
ITC, EQ, 29-Dec-2026, 300, 300, 301, 299, 300, 300.5, 300, 1000, 3.0, 10, 500, 50
SGBAPR28I, GB, 29-Dec-2026, 12390, 12371, 12450, 12371, 12450, 12441.84, 12423.99, 96, 11.93, 25, 72, 75
SGBAUG27, GB, 29-Dec-2026, 12374, 12400, 12400, 12400, 12400, 12400, 12400, 1, 0.12, 1, 1, 100
"""


def test_sgbs_listed_from_nse_series_gb():
    out = discover.sgbs(get=lambda url: BHAV, today=date(2026, 12, 30))
    by = {r["symbol"]: r for r in out["rows"]}
    assert set(by) == {"SGBAPR28I", "SGBAUG27"} and out["day"] == date(2026, 12, 29)
    assert by["SGBAPR28I"]["price"] == 12441.84 and by["SGBAPR28I"]["matures"] == "Apr 2028" and not by["SGBAPR28I"]["thin"]
    assert by["SGBAUG27"]["thin"]                                                     # ₹12,000 traded: under ₹1 lakh


def test_bonds_with_no_trade_today_are_listed_not_dropped():
    rows = [{"symbol": "NOTRADE", "ltP": "0", "coupr": "7.27", "face_value": "100000", "maturity_date": "23-Feb-2029",
             "credit_rating": "AAA/Stable", "trdValcsv": None},
            {"symbol": "PCT", "ltP": "1065", "coupr": "10.27%", "face_value": "1000", "maturity_date": "06-May-2029",
             "credit_rating": "AA/Stable", "trdValcsv": 500000}]
    res = discover.bonds(slab=30.0, gsec=0.07, rows_fn=lambda: rows, names_fn=lambda: {}, today=date(2026, 12, 25))
    by = {r["symbol"]: r for r in res["rows"]}
    assert by["NOTRADE"]["ytm"] is None and by["NOTRADE"]["call"] == "Wait" and by["NOTRADE"]["no_trade"]
    assert abs(by["PCT"]["coupon"] - 0.1027) < 1e-9                                     # '10.27%' read as 10.27
    assert res["rows"][-1]["symbol"] == "NOTRADE"                                       # unpriced ones go last


def test_sgbs_use_todays_file_once_published():
    asked = []
    def get(url):
        asked.append(url)
        return BHAV
    out = discover.sgbs(get=get, today=date(2026, 12, 29))
    assert out["day"] == date(2026, 12, 29) and "29122026" in asked[0]


def test_sgb_short_month_codes_are_read():
    rows = b"SYMBOL, SERIES, DATE1, CLOSE_PRICE, TURNOVER_LACS\n" + b"\n".join(
        f"{s}, GB, 29-Dec-2026, 12000, 5".encode() for s in ("SGBDE30III", "SGBD29VIII", "SGBMR29XII", "SGBNV29VII", "SGBN28VIII", "SGBOC28VII", "SGBJ28VIII"))
    by = {r["symbol"]: r["matures"] for r in discover.sgbs(get=lambda url: rows, today=date(2026, 12, 29))["rows"]}
    assert by["SGBDE30III"] == "Dec 2030" and by["SGBD29VIII"] == "Dec 2029" and by["SGBMR29XII"] == "Mar 2029"
    assert by["SGBNV29VII"] == "Nov 2029" and by["SGBN28VIII"] == "Nov 2028" and by["SGBOC28VII"] == "Oct 2028"
    assert by["SGBJ28VIII"] is None                                                   # J could be Jan, Jun or Jul: not guessed


def test_sgbs_raise_when_nse_cannot_be_reached():
    def boom(url):
        raise ConnectionError("NSE down")
    with pytest.raises(ConnectionError):
        discover.sgbs(get=boom, today=date(2026, 12, 29))


def test_bond_left_out_reasons_are_counted_separately():
    base = {"ltP": "1000", "coupr": "9", "face_value": "1000", "maturity_date": "25-Jun-2029", "credit_rating": "AA/Stable", "trdValcsv": 500000}
    rows = [base | {"symbol": "NOCPN", "coupr": "-"}, base | {"symbol": "NOMAT", "maturity_date": "-"},
            base | {"symbol": "NOYLD", "ltP": "5000"}]
    res = discover.bonds(slab=30.0, gsec=0.07, rows_fn=lambda: rows, names_fn=lambda: {}, today=date(2026, 12, 25))
    assert res["rows"] == [] and res["left_out"]["no_coupon"] == 1 and res["left_out"]["no_maturity"] == 1
    assert res["left_out"]["no_yield"] == 1 and res["left_out"]["maturing"] == 0 and res["left_out"]["high_yield"] == 0
