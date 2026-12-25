from datetime import date

import pytest

from stock_research import allocation, config, holdings

PROFILE = {"investable": 1_000_000.0, "slab": 30.0}


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")


def test_a_bond_is_kept_under_its_borrower_and_rating_and_valued_at_cost(db):
    holdings.add_bond("Navi Finserv NCD May 2028", "A+", 10, 10_000.0, date(2026, 6, 1))
    lot = holdings.lots()[0]
    assert (lot["kind"], lot["ident"], lot["category"]) == ("bond", "navi finserv", "A+")
    assert holdings.price_now(lot) == (10_000.0, None)                                    # no market price: valued at what you paid
    t = holdings.lot_tax(lot, 10_000.0, date(2026, 12, 25), slab=30.0)
    assert t["term"] == "slab" and t["value"] == 100_000.0


def test_held_bonds_count_against_the_same_borrower_and_the_a_range_total():
    held = lambda: [{"symbol": "navi finserv", "sector": "bond:A+", "value": 20_000.0},
                    {"symbol": "keertana finserv", "sector": "bond:A-", "value": 25_000.0}]
    navi = allocation.size_bond("Navi Finserv", "Buy a small part", "A+", PROFILE, holdings_fn=held)
    assert navi["amount"] == 5_000 and any("already hold ₹20,000" in r for r in navi["reasons"])      # 2.5% = ₹25,000, less ₹20,000 held
    other = allocation.size_bond("Muthoot Fincorp", "Buy a small part", "A", PROFILE, holdings_fn=held)
    assert other["amount"] == 5_000 and any("A-range" in r for r in other["reasons"])                # 5% across A-range = ₹50,000, ₹45,000 held


def test_holdings_now_reports_bonds_with_their_rating(db):
    holdings.add_bond("Muthoot Finance NCD", "AA+", 5, 1_000.0, date(2026, 1, 1))
    assert allocation.holdings_now() == [{"symbol": "muthoot finance", "sector": "bond:AA+", "value": 5_000.0}]


def test_a_bond_can_be_added_in_my_holdings_and_shows_at_cost(db, monkeypatch):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_string("from stock_research import app\napp._holdings_dialog()", default_timeout=30).run()
    at.segmented_control(key="h_kind").set_value("Bond / NCD").run()
    at.text_input(key="h_bond_name").set_value("Navi Finserv NCD May 2028")
    at.selectbox(key="h_bond_rating").set_value("A+")
    at.number_input(key="h_qty").set_value(10.0)
    at.number_input(key="h_price").set_value(10_000.0)
    next(b for b in at.get("form_submit_button") if b.label == "Add").click().run()
    assert not at.exception and holdings.lots()[0]["ident"] == "navi finserv"
    text = " ".join(str(v) for df in at.dataframe for v in df.value.astype(str).values.ravel())
    assert "at cost" in text
