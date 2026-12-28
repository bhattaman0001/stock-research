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
