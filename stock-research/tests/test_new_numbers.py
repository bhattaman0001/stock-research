from datetime import date

import pandas as pd

from stock_research import fundamentals, nse_data, valuation

YEAR_ENDS = pd.to_datetime(["2026-03-31", "2025-03-31", "2024-03-31"])      # newest first, as yfinance gives them


def _statements(profit: list[float], cash: list[float], eps: list[float] | None = None):
    inc = pd.DataFrame([profit] + ([eps] if eps else []), index=["Net Income"] + (["Diluted EPS"] if eps else []), columns=YEAR_ENDS[:len(profit)])
    cfs = pd.DataFrame([cash], index=["Operating Cash Flow"], columns=YEAR_ENDS[:len(cash)])
    return inc, cfs


def test_cash_against_profit_per_year_and_its_mark():
    inc, cfs = _statements(profit=[100, 100, 100], cash=[90, 110, 60])
    out = fundamentals.cash_vs_profit("X", inc, cfs)
    assert [round(y["ratio"], 2) for y in out["years"]] == [0.9, 1.1, 0.6] and out["years"][0]["year"] == "FY2026"
    assert out["typical"] == 0.9 and out["mark"] == "✅" and "rule of thumb" in out["note"]


def test_a_loss_year_is_left_out_of_cash_against_profit():
    inc, cfs = _statements(profit=[100, -50, 100], cash=[40, 30, 50])
    out = fundamentals.cash_vs_profit("X", inc, cfs)
    assert len(out["years"]) == 2 and out["mark"] == "❌"


def test_one_usable_year_is_not_enough():
    inc, cfs = _statements(profit=[100, -5], cash=[90, 10])
    assert fundamentals.cash_vs_profit("X", inc, cfs) is None


PE24 = b"SYMBOL,SYMBOL P/E,ADJUSTED P/E\nTHERMAX,55.09,59.49\nITC,19.81,19.79\nM&M,20.32,20.12\n"
BHAV_HEAD = "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n"
BHAV24 = (BHAV_HEAD + "ITC, EQ, 24-Dec-2026, 1, 1, 1, 1, 1, 296.5, 1, 2000, 1, 1, 951, 47.57\n").encode()


def _files(files: dict):
    def get(url, *a, **k):
        for stamp, data in files.items():
            if stamp in url:
                return data
        raise RuntimeError("HTTP 404 Not Found")
    return get


def test_pe_today_comes_from_nse_for_the_last_trading_day():
    get = _files({"sec_bhavdata_full_24122026": BHAV24, "PE_241226": PE24, "PE_251226": b"SYMBOL,SYMBOL P/E,ADJUSTED P/E\nITC,99,99\n"})
    assert nse_data.pe_today("ITC", today=date(2026, 12, 26), get=get) == {"pe": 19.81, "date": "2026-12-24"}
    assert nse_data.pe_today("M&M", today=date(2026, 12, 26), get=get)["pe"] == 20.32


def test_pe_today_is_none_when_the_share_is_not_listed_in_the_file():
    get = _files({"sec_bhavdata_full_24122026": BHAV24, "PE_241226": PE24})
    assert nse_data.pe_today("ZZZ", today=date(2026, 12, 26), get=get) is None


def test_pe_history_divides_each_year_end_price_by_that_years_eps():
    inc, _ = _statements(profit=[1, 1, 1], cash=[1, 1, 1], eps=[10, 8, -1])
    prices = pd.DataFrame({"close": [150.0, 160.0, 200.0]}, index=pd.to_datetime(["2024-03-28", "2025-03-28", "2026-03-31"]))
    assert fundamentals.pe_history("X", prices, inc) == [{"year": "FY2026", "pe": 20.0}, {"year": "FY2025", "pe": 20.0}, {"year": "FY2024", "pe": None}]


X = {"ok": True, "start": 1000.0, "growth": 0.10, "cash": 500.0, "debt": 200.0, "shares": 100.0}


def test_the_middle_of_the_worth_grid_is_the_base_case():
    grid = valuation.sensitivity(X)
    base = (valuation.project(X["start"], X["growth"], valuation.DISCOUNT) + X["cash"] - X["debt"]) / X["shares"]
    assert grid["discounts"] == [0.11, 0.12, 0.13] and grid["growths"] == [0.05, 0.10, 0.13]
    assert abs(grid["values"][1][1] - base) < 1e-9


def test_worth_rises_with_growth_and_falls_with_the_discount_rate():
    v = valuation.sensitivity(X)["values"]
    assert v[0][1] < v[1][1] < v[2][1] and v[1][0] > v[1][1] > v[1][2]


def test_no_grid_without_a_cash_flow_value():
    assert valuation.sensitivity(None) is None and valuation.sensitivity({"ok": False}) is None


def _prices(n: int, yearly: float) -> pd.Series:
    days = pd.bdate_range("2018-01-01", periods=n)
    return pd.Series([100 * (1 + yearly) ** (i / 252) for i in range(n)], index=days)


def test_a_steady_rise_shows_its_yearly_gain_and_no_losses():
    from stock_research import price_range
    rows = {r["horizon"]: r for r in price_range.holding_range(_prices(1500, 0.10))}
    one = rows["1 year"]
    assert abs(one["middle"] - 0.10) < 1e-6 and one["loss_share"] == 0 and one["windows"] == 1500 - 252


def test_short_history_leaves_out_the_long_horizons():
    from stock_research import price_range
    horizons = [r["horizon"] for r in price_range.holding_range(_prices(300, 0.10))]
    assert horizons == ["3 months", "6 months"]


def test_a_falling_share_mostly_ends_in_a_loss():
    from stock_research import price_range
    rows = {r["horizon"]: r for r in price_range.holding_range(_prices(600, -0.20))}
    assert rows["6 months"]["loss_share"] > 0.5 and rows["6 months"]["worst_10"] <= rows["6 months"]["best_10"]
    assert "not a forecast" in price_range.RANGE_HELP


FIX = __import__("pathlib").Path(__file__).parent / "fixtures" / "nse"


def _insider_get(url, *a, **k):
    return (FIX / ("pit.json" if "corporates-pit" in url else "sast.json")).read_bytes()


def test_insider_trades_count_only_open_market_deals_by_insiders():
    out = nse_data.insiders("ITC", today=date(2026, 12, 28), get=_insider_get)
    assert out["buys"] == {"count": 2, "value": 1_000_000.0} and out["sells"] == {"count": 1, "value": 5_000_000.0}
    assert out["pledges"] == 1 and [p["name"] for p in out["people"]] == ["A Director", "B Family Trust", "G Director"]


def test_large_holders_show_the_change_and_what_they_hold_now():
    big = nse_data.insiders("ITC", today=date(2026, 12, 28), get=_insider_get)["big_holders"]
    assert big[0] == {"name": "GQG Partners LLC", "side": "sold", "change": 0.32, "after": 3.17, "date": "2026-10-27"}
    assert big[1]["side"] == "bought" and big[1]["change"] == 2.10


def test_insider_trades_have_a_plain_name_and_explanation():
    assert nse_data.INSIDER_NAME == "Insider trades" and "own money" in nse_data.INSIDER_HELP


QUARTERS = ["Sep 2026", "Jun 2026", "Mar 2026", "Dec 2025", "Sep 2025", "Jun 2025"]      # newest first


def _holding(sums: list[float]) -> list[dict]:
    return [{"quarter": q, "fii": s - 20, "dii": 20.0, "promoter": None} for q, s in zip(QUARTERS, sums)]


QUARTER_CLOSES = pd.Series([100.0, 110.0, 99.0, 108.9, 98.0, 107.8],
                           index=pd.to_datetime(["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]))


def test_the_effect_compares_the_next_quarter_after_institutions_bought_or_sold():
    out = nse_data.institution_effect(_holding([50, 49, 50, 49, 50, 49]), QUARTER_CLOSES)
    assert out["used"] == 4 and out["rose"]["quarters"] == 2 and out["fell"]["quarters"] == 2
    assert abs(out["rose"]["next_return"] - (-0.1 + (98 / 108.9 - 1)) / 2) < 1e-9 and abs(out["fell"]["next_return"] - (0.1 + 0.1) / 2) < 1e-9


def test_the_effect_needs_four_usable_quarters():
    assert nse_data.institution_effect(_holding([50, 49, 50]), QUARTER_CLOSES) is None


def test_the_effect_is_labelled_as_this_shares_past_only():
    assert "not tested as a rule" in nse_data.EFFECT_NOTE.format(n=4) and len(nse_data.EFFECT_HELP.split(". ")) <= 3


def _fakes(monkeypatch, ok: bool):
    from stock_research import price_range
    def fail(*a, **k):
        raise RuntimeError("down")
    fake = lambda v: (lambda *a, **k: v) if ok else fail
    monkeypatch.setattr(fundamentals, "cash_vs_profit", fake({"average": 0.9}))
    monkeypatch.setattr(fundamentals, "pe_history", fake([{"year": "FY2026", "pe": 20.0}]))
    monkeypatch.setattr(nse_data, "pe_today", fake({"pe": 19.8, "date": "2026-12-24"}))
    monkeypatch.setattr(price_range, "holding_range", fake([{"horizon": "6 months"}]))
    monkeypatch.setattr(nse_data, "insiders", fake({"buys": {"count": 1}}))
    monkeypatch.setattr(nse_data, "holding", fake([{"quarter": "Sep 2026", "fii": 20.0, "dii": 15.0, "promoter": 50.0}]))
    monkeypatch.setattr(nse_data, "institution_effect", fake({"used": 4}))
    for name in ("price_check", "delivery", "market_flows"):
        monkeypatch.setattr(nse_data, name, fake(None))


def test_a_company_gets_every_new_figure(monkeypatch):
    from stock_research import research
    _fakes(monkeypatch, True)
    card = {"kind": "stock", "value": {"ok": True}}
    research.new_figures(card, "ITC.NS", pd.DataFrame({"close": [1.0]}))
    assert card["cash_profit"] == {"average": 0.9} and card["pe"]["today"]["pe"] == 19.8 and card["range"]
    view, _ = research.nse_view("ITC.NS", None, "stock")
    assert view["insiders"] == {"buys": {"count": 1}} and view["effect"] == {"used": 4}


def test_a_lender_gets_no_cash_against_profit(monkeypatch):
    from stock_research import research
    _fakes(monkeypatch, True)
    card = {"kind": "stock", "value": {"ok": True, "method": "pb"}}
    research.new_figures(card, "HDFCBANK.NS", pd.DataFrame({"close": [1.0]}))
    assert card["cash_profit"] is None and card["pe"]["today"]


def test_an_etf_gets_the_range_but_no_company_figures(monkeypatch):
    from stock_research import research
    _fakes(monkeypatch, True)
    card = {"kind": "etf"}
    research.new_figures(card, "NIFTYBEES.NS", pd.DataFrame({"close": [1.0]}))
    assert card["range"] and card["cash_profit"] is None and card["pe"] is None
    view, _ = research.nse_view("NIFTYBEES", None, "etf")
    assert view["insiders"] is None and view["effect"] is None


def test_the_new_figures_never_change_the_call(monkeypatch):
    from tests.test_nse_data import _card
    _fakes(monkeypatch, True)
    up = _card(monkeypatch, True)
    _fakes(monkeypatch, False)
    down = _card(monkeypatch, False)
    assert down["range"] == [] and all(up.get(k) == down.get(k) for k in ("verdict", "short", "three"))


def _xbrl(rows: dict, total: str, suffix: str) -> str:
    tag = "in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares"
    lines = [f'<{tag} contextRef="{ctx}{suffix}" unitRef="pure" decimals="INF">{v}</{tag}>' for ctx, v in {**rows, "ShareholdingPattern": total}.items()]
    return "<xbrli:xbrl>" + "".join(lines) + "</xbrli:xbrl>"


def test_an_older_filing_with_other_names_and_percents_is_read():
    old = _xbrl({"InstitutionsForeign": "39.87", "InstitutionsDomestic": "45.19", "ShareholdingOfPromoterAndPromoterGroup": "0"}, "100", "I")
    assert nse_data._shp_percentages(old) == {"fii": 39.87, "dii": 45.19, "promoter": 0.0}


def test_a_newer_filing_written_in_percents_is_not_multiplied_again():
    mid = _xbrl({"InstitutionsForeign": "37.98", "InstitutionsDomestic": "46.91"}, "100", "_ContextI")
    assert nse_data._shp_percentages(mid) == {"fii": 37.98, "dii": 46.91, "promoter": None}


def test_large_holder_notes_with_no_change_or_older_than_a_year_are_left_out():
    import json
    sast = {"data": [{"acquirerName": "Trustee", "acqSaleType": "Sale", "totSaleShare": "0", "totAftShare": "0", "timestamp": "01-Dec-2026 12:24"},
                     {"acquirerName": "Old Fund", "acqSaleType": "Sale", "totSaleShare": "2.0", "totAftShare": "3.0", "timestamp": "01-Apr-2024 12:24"},
                     {"acquirerName": "New Fund", "acqSaleType": "Acquisition", "totAcqShare": "2.1", "totAftShare": "5.1", "timestamp": "01-Sep-2026 12:24"}]}
    get = lambda url, *a, **k: json.dumps(sast if "sast" in url else {"data": []}).encode()
    big = nse_data.insiders("X", today=date(2026, 12, 28), get=get)["big_holders"]
    assert [b["name"] for b in big] == ["New Fund"]


def test_pe_history_undoes_yahoos_dividend_adjustment():
    inc, _ = _statements(profit=[1, 1], cash=[1, 1], eps=[10, 10])
    # raw price 100 all along; a ₹10 dividend went ex on 1 Jun 2025, so Yahoo shows the earlier closes as 90
    prices = pd.DataFrame({"close": [90.0, 90.0, 90.0]}, index=pd.to_datetime(["2025-03-31", "2025-06-02", "2026-03-31"]))
    divs = pd.Series([10.0], index=pd.to_datetime(["2025-06-02"]))
    out = fundamentals.pe_history("X", prices, inc, divs=divs)
    assert out == [{"year": "FY2026", "pe": 9.0}, {"year": "FY2025", "pe": 10.0}]


def test_a_filing_without_a_total_and_in_percents_is_not_read_100_times_too_high():
    no_total = _xbrl({"InstitutionsForeign": "33.22", "InstitutionsDomestic": "49.82"}, "", "I").replace(
        '<in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="ShareholdingPatternI" unitRef="pure" decimals="INF"></in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares>', "")
    assert nse_data._shp_percentages(no_total)["fii"] == 33.22


def test_quarters_more_than_three_months_apart_are_not_paired():
    gap = [h for h in _holding([50, 49, 50, 49, 50, 49]) if h["quarter"] != "Mar 2026"]     # the Mar 2026 filing could not be read
    out = nse_data.institution_effect(gap, QUARTER_CLOSES, min_quarters=1)
    assert out["used"] == 1                       # only Sep 2025 has a neighbour 3 months either side


def test_a_year_with_a_tiny_profit_does_not_swing_cash_against_profit():
    inc, cfs = _statements(profit=[100, 100, 1], cash=[90, 95, 50])
    out = fundamentals.cash_vs_profit("X", inc, cfs)
    assert out["typical"] == 0.95 and out["mark"] == "✅"
