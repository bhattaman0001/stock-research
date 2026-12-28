from datetime import date

import pandas as pd

from stock_research import nse_data

HEAD = "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n"


def _csv(day: str, rows: list[tuple]) -> bytes:
    body = "".join(f"{s}, {ser}, {day}, 1, 1, 1, 1, 1, {c}, 1, {q}, 1, 1, {dq}, {dp}\n" for s, ser, c, q, dq, dp in rows)
    return (HEAD + body).encode()


DAY24 = _csv("24-Dec-2026", [("M&M", "EQ", 3150.5, 1000, 480, 48.00), ("M&M", "BE", 1, 1, 1, 1), ("ITC", "EQ", 296.5, 2000, 951, 47.57)])


def _get_for(files: dict):
    def get(url, *a, **k):
        for stamp, data in files.items():
            if stamp in url:
                return data
        raise RuntimeError("HTTP 404 Not Found")
    return get


def test_the_bhavcopy_keeps_eq_rows_with_spaces_stripped():
    rows = nse_data.bhavcopy(date(2026, 12, 24), get=_get_for({"24122026": DAY24}))
    mm = [r for r in rows if r["symbol"] == "M&M"]
    assert len(mm) == 1 and mm[0]["close"] == 3150.5 and mm[0]["deliv_pct"] == 48.0 and mm[0]["series"] == "EQ"


def test_a_saved_day_is_not_downloaded_again():
    nse_data.bhavcopy(date(2026, 12, 24), get=_get_for({"24122026": DAY24}))
    again = nse_data.bhavcopy(date(2026, 12, 24), get=_get_for({}))
    assert {r["symbol"] for r in again} == {"M&M", "ITC"}


def test_a_holiday_steps_back_to_the_last_trading_day():
    days = nse_data.latest_days(1, today=date(2026, 12, 26), get=_get_for({"24122026": DAY24}))
    assert days == [date(2026, 12, 24)]


def test_a_gap_over_one_percent_on_a_matching_day_is_listed():
    yahoo = pd.Series([290.0], index=pd.to_datetime(["2026-12-24"]))
    out = nse_data.price_check("ITC", yahoo, days=1, today=date(2026, 12, 26), get=_get_for({"24122026": DAY24}))
    assert out["nse_close"] == 296.5 and out["date"] == "2026-12-24"
    assert len(out["differences"]) == 1 and round(out["differences"][0]["gap"], 4) == round(296.5 / 290 - 1, 4)


def test_no_overlap_means_no_differences():
    yahoo = pd.Series([290.0], index=pd.to_datetime(["2026-12-20"]))
    out = nse_data.price_check("ITC", yahoo, days=1, today=date(2026, 12, 26), get=_get_for({"24122026": DAY24}))
    assert out["nse_close"] == 296.5 and out["differences"] == []


def _store_days(symbol: str, pcts: list[float], start: date = date(2026, 12, 24)):
    """Weekdays going back from `start`, newest first, each with one row for `symbol`."""
    from contextlib import closing
    from datetime import timedelta
    day, n = start, 0
    with closing(nse_data._connect()) as conn, conn:
        while n < len(pcts):
            if day.weekday() < 5:
                conn.execute("INSERT INTO nse_bhav VALUES (?, ?, 100, 1000, ?, ?)", (day.isoformat(), symbol, pcts[n] * 10, pcts[n]))
                n += 1
            day -= timedelta(days=1)


def test_delivery_gives_the_latest_day_against_the_usual():
    _store_days("ITC", [55.0] + [40.0] * 19)
    d = nse_data.delivery("ITC", days=20, today=date(2026, 12, 24))
    assert d["latest"] == 55.0 and d["date"] == "2026-12-24" and d["days"] == 20 and abs(d["average"] - (55 + 40 * 19) / 20) < 1e-9


def test_delivery_needs_at_least_five_days():
    _store_days("ITC", [40.0] * 3)
    assert nse_data.delivery("ITC", days=20, today=date(2026, 12, 24)) is None


def test_delivery_has_a_plain_name_and_explanation():
    assert nse_data.DELIVERY_NAME == "Delivery %" and "bought to keep" in nse_data.DELIVERY_HELP


FIX = __import__("pathlib").Path(__file__).parent / "fixtures" / "nse"


def _nse_get(url, *a, **k):
    if "fiidiiTradeReact" in url:
        return (FIX / "fiidii.json").read_bytes()
    if "corporate-share-holdings-master" in url:
        return (FIX / "shp_master.json").read_bytes()
    return (FIX / url.rsplit("/", 1)[1]).read_bytes()


def test_market_flows_give_fii_and_dii_net_buying_in_crore():
    f = nse_data.market_flows(get=_nse_get)
    assert f == {"date": "2026-12-24", "fii_net": -1855.15, "dii_net": 2211.2}


def test_holding_reads_fii_dii_and_promoter_per_quarter_newest_first():
    h = nse_data.holding("ITC", quarters=8, get=_nse_get)
    assert [q["quarter"] for q in h] == ["Sep 2026", "Jun 2026", "Mar 2026"]
    assert h[0] == {"quarter": "Sep 2026", "fii": 33.22, "dii": 49.82, "promoter": 50.44}
    assert h[1]["promoter"] is None


def test_a_quarter_missing_fii_shows_none_not_zero():
    assert nse_data.holding("ITC", get=_nse_get)[2]["fii"] is None


def test_fii_and_dii_have_full_names_and_plain_explanations():
    assert nse_data.FII_NAME == "FII (Foreign Institutional Investors)" and "Overseas" in nse_data.FII_HELP
    assert nse_data.DII_NAME == "DII (Domestic Institutional Investors)" and "mutual funds" in nse_data.DII_HELP


def test_an_unreadable_filing_is_not_kept_as_a_quarter():
    assert nse_data._shp_percentages("<html>Access Denied</html>") == {}


def _card(monkeypatch, nse_ok: bool):
    from stock_research import research
    from tests.test_research import ohlc, series
    df = ohlc(series())
    monkeypatch.setattr(research, "fetch", lambda *a, **k: [{"step": "prices", "ok": True, "detail": "1 new rows", "seconds": 0.1}])
    monkeypatch.setattr(research.market_data, "load_prices", lambda s: df)
    monkeypatch.setattr(research, "headlines", lambda s, **k: [])

    def fail(*a, **k):
        raise RuntimeError("NSE down")
    monkeypatch.setattr(nse_data, "price_check", (lambda *a, **k: {"nse_close": 101.0, "date": "2026-12-24", "differences": []}) if nse_ok else fail)
    monkeypatch.setattr(nse_data, "delivery", (lambda *a, **k: {"latest": 50.0, "date": "2026-12-24", "average": 45.0, "days": 20}) if nse_ok else fail)
    monkeypatch.setattr(nse_data, "holding", (lambda *a, **k: [{"quarter": "Sep 2026", "fii": 20.0, "dii": 15.0, "promoter": 50.0}]) if nse_ok else fail)
    monkeypatch.setattr(nse_data, "market_flows", (lambda *a, **k: {"date": "2026-12-24", "fii_net": -10.0, "dii_net": 12.0}) if nse_ok else fail)
    return research.analyse_listed("ABCBEES", "Abc BeES", "etf")


def test_the_card_carries_nse_closes_delivery_and_fii_dii(monkeypatch):
    card = _card(monkeypatch, True)
    assert card["nse"]["price"]["nse_close"] == 101.0 and card["nse"]["delivery"]["latest"] == 50.0
    assert card["nse"]["holding"] == [] and card["market_flows"]["dii_net"] == 12.0      # an ETF has no shareholding of its own


def test_nse_data_never_changes_the_call(monkeypatch):
    up, down = _card(monkeypatch, True), _card(monkeypatch, False)
    assert down["nse"] == {"price": None, "delivery": None, "holding": [], "insiders": None, "effect": None} and down["market_flows"] is None
    for key in ("verdict", "short", "three", "holding"):
        assert up.get(key) == down.get(key)


def test_a_holiday_file_that_is_really_the_day_before_is_not_counted():
    # NSE answers a holiday's address with the previous trading day's file; its DATE1 column gives it away
    assert nse_data.bhavcopy(date(2026, 12, 25), get=_get_for({"25122026": DAY24})) is None
    assert nse_data.latest_days(2, today=date(2026, 12, 25), get=_get_for({"25122026": DAY24, "24122026": DAY24})) == [date(2026, 12, 24)]


def test_tests_never_reach_nse_through_the_flows_library():
    import pytest
    with pytest.raises(ConnectionError):
        nse_data._flows_library()


def test_flows_that_are_an_error_object_count_as_missing():
    import json
    assert nse_data.market_flows(get=lambda url, *a: json.dumps({"msg": "blocked"}).encode()) is None


def test_a_past_day_with_no_file_is_asked_for_only_once():
    asked = []
    def get(url, *a, **k):
        asked.append(url)
        raise RuntimeError("HTTP 404 Not Found")
    assert nse_data.bhavcopy(date(2026, 12, 25), get=get, today=date(2026, 12, 28)) is None
    assert nse_data.bhavcopy(date(2026, 12, 25), get=get, today=date(2026, 12, 28)) is None
    assert len(asked) == 1


def test_todays_missing_file_is_asked_for_again():
    asked = []
    def get(url, *a, **k):
        asked.append(url)
        raise RuntimeError("HTTP 404 Not Found")
    nse_data.bhavcopy(date(2026, 12, 28), get=get, today=date(2026, 12, 28))
    nse_data.bhavcopy(date(2026, 12, 28), get=get, today=date(2026, 12, 28))
    assert len(asked) == 2


def test_funds_and_trusts_get_no_shareholding_lookup(monkeypatch):
    from stock_research import research
    seen = []
    monkeypatch.setattr(nse_data, "holding", lambda *a, **k: seen.append(1) or [])
    monkeypatch.setattr(nse_data, "price_check", lambda *a, **k: None)
    monkeypatch.setattr(nse_data, "delivery", lambda *a, **k: None)
    monkeypatch.setattr(nse_data, "market_flows", lambda *a, **k: None)
    research.nse_view("NIFTYBEES", None, "etf")
    research.nse_view("ITC", None, "stock")
    assert seen == [1]
