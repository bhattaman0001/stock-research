from datetime import date

import pandas as pd
import pytest

from stock_research import holdings


def prices(price):
    return lambda symbol: pd.DataFrame({"close": [price]}, index=pd.to_datetime(["2026-12-22"]))


def test_a_lot_is_short_term_until_it_has_been_held_more_than_a_year():
    lot = {"kind": "share", "qty": 100, "buy_price": 200.0, "buy_date": "2026-03-01", "category": ""}
    t = holdings.lot_tax(lot, 300.0, today=date(2026, 12, 23))
    assert t["term"] == "short" and t["gain"] == 10000
    assert t["tax"] == pytest.approx(10000 * 0.20 * 1.04)
    assert t["days_to_long"] == 69 and t["long_from"] == "2027-03-02"
    assert t["saving_if_wait"] == pytest.approx(10000 * 0.075 * 1.04)
    later = holdings.lot_tax(lot, 300.0, today=date(2027, 3, 2))
    assert later["term"] == "long" and later["days_to_long"] == 0


def test_a_debt_fund_is_taxed_at_the_slab_however_long_it_is_held():
    lot = {"kind": "fund", "qty": 1000, "buy_price": 10.0, "buy_date": "2024-01-01", "category": "Debt Scheme - Short Duration Fund"}
    t = holdings.lot_tax(lot, 12.0, today=date(2026, 12, 23), slab=30)
    assert t["term"] == "slab" and t["tax"] == pytest.approx(2000 * 0.30 * 1.04) and t["days_to_long"] is None
    assert holdings.is_equity({"kind": "fund", "category": "Equity Scheme - Flexi Cap Fund"})


def test_harvest_books_long_term_gains_up_to_the_exemption():
    rows = []
    for name, buy, now, qty in (("A", 100.0, 200.0, 1000), ("B", 50.0, 60.0, 2000), ("C", 300.0, 250.0, 10)):
        lot = {"kind": "share", "name": name, "qty": qty, "buy_price": buy, "buy_date": "2024-01-01", "category": ""}
        rows.append({"lot": lot, "price": now, "tax": holdings.lot_tax(lot, now, today=date(2026, 12, 23))})
    h = holdings.harvest(rows, booked_long=25000, today=date(2026, 12, 23))
    assert h["exempt_left"] == 100000
    assert [p["lot"]["name"] for p in h["picks"]] == ["A"] and h["picks"][0]["units"] == 1000 and h["booked_tax_free"] == 100000
    assert h["losses"][0]["lot"]["name"] == "C" and h["deadline"] == "2027-03-31" and h["days_left"] == 98


def test_holdings_are_stored_reviewed_and_described(monkeypatch):
    holdings.add("share", "ABC", "Abc Ltd", 10, 100.0, date(2026, 6, 1))
    with pytest.raises(ValueError):
        holdings.add("share", "ABC", "Abc Ltd", 0, 100.0, date(2026, 6, 1))
    rv = holdings.review(today=date(2026, 12, 23), prices_fn=prices(150.0), signs=False)
    assert rv["total"]["gain"] == 500 and rv["rows"][0]["tax"]["term"] == "short"
    assert rv["waits"][0]["lot"]["name"] == "Abc Ltd"
    lines = holdings.holding_lines(rv)
    assert lines[0].startswith("Holding: 10 of Abc Ltd") and "long-term in" in lines[0]
    holdings.remove(holdings.lots()[0]["id"])
    assert holdings.lots() == []


def test_a_fund_in_the_bottom_half_of_its_category_gets_a_switch_sign(monkeypatch):
    from stock_research import fund_rank
    pos = {"category": "Flexi Cap", "rank": 30, "count": 37, "score": 40, "row": {"consistency": 0.2},
           "best": {"name": "Best Fund", "score": 93}}
    monkeypatch.setattr(fund_rank, "position", lambda *a, **k: pos)
    signs = holdings.fund_signs(1, "Equity Scheme - Flexi Cap Fund")
    assert "#30 of 37" in signs[0]["sign"] and "Best Fund" in signs[0]["check"] and "20%" in signs[1]["sign"]


def test_an_ipo_share_gets_the_issue_price_stop_lockin_dates_and_first_year_warning():
    from tests.test_ipo import history
    rows = history(200) + [{"symbol": "NEWIPO", "listing_date": "2026-11-30", "issue_price": 100.0, "qib": 150.0, "total": 150.0}]
    signs = holdings.ipo_signs("NEWIPO", 130.0, today=date(2026, 12, 23), history=rows)
    texts = " | ".join(s["sign"] for s in signs)
    assert "lock-in ends on 26 Dec (3 days)" in texts and "Up 30% on its IPO price" in texts      # 30 days from allotment, Thu 26 Nov
    down = holdings.ipo_signs("NEWIPO", 85.0, today=date(2026, 12, 23), history=rows)
    assert down[0]["level"] == "red" and "15% below its IPO price" in down[0]["sign"]
    assert holdings.ipo_signs("NEWIPO", 130.0, today=date(2028, 12, 23), history=rows) == []            # long after listing
    assert holdings.ipo_signs("OTHER", 130.0, history=rows) == []
