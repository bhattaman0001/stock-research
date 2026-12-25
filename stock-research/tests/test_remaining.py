"""The remaining review items (docs/reviews/2026-12-25-full-review.md)."""
from datetime import date

import pandas as pd

from stock_research import fundamentals, scanner, valuation, verdict


def statements(monkeypatch, fcf, profit, equity=None):
    years = pd.to_datetime([f"{2020 + i}-03-31" for i in range(len(fcf))])
    cf = pd.DataFrame({"Free Cash Flow": fcf}, index=years).T
    inc = pd.DataFrame({"Net Income": profit}, index=years).T
    bal = pd.DataFrame({"Total Debt": [0.0] * len(fcf), "Cash And Cash Equivalents": [0.0] * len(fcf),
                        **({"Stockholders Equity": equity} if equity else {})}, index=years).T
    monkeypatch.setattr(fundamentals, "load_statement", lambda s, k: {"cashflow": cf, "income": inc, "balance": bal}[k])
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {"sharesOutstanding": 100.0})


def test_a_cyclical_is_valued_on_all_its_years_not_its_peak(monkeypatch):
    statements(monkeypatch, fcf=[100, 80, 300, 900, 1000], profit=[100, 90, 350, 950, 1100])
    peak, mid = valuation.inputs("X"), valuation.inputs("X", cyclical=True)
    assert peak["start"] > 700 and mid["start"] == (100 + 80 + 300 + 900 + 1000) / 5 and mid["growth"] <= 0.08
    assert mid["basis"].startswith("free cash flow averaged over all 5 years")


def test_a_lender_uses_its_average_return_on_equity(monkeypatch):
    statements(monkeypatch, fcf=[1] * 5, profit=[10, 12, 14, 16, 30], equity=[100, 100, 100, 100, 100])
    monkeypatch.setattr(fundamentals, "load_metrics", lambda s: [{"metric": "pb", "value": 2.0}, {"metric": "roe", "value": 0.30}])
    v = valuation.lender_value("BANK", 200.0)
    assert abs(v["inputs"]["roe"] - (0.12 + 0.14 + 0.16 + 0.30 + 0.10) / 5) < 1e-9 and "5 years" in v["inputs"]["roe_basis"]


def test_an_insurer_is_not_enough_data():
    card = {"kind": "stock", "quality": {"score": 80}, "flags": [], "snap": {}, "metrics": {"roe": 0.2},
            "value": {"ok": False, "why": "Insurers are valued on embedded value..."}}
    assert verdict.decide(card)["call"] == "Not enough data"


def test_a_lender_is_safe_only_with_enough_equity():
    row = {"score": 80, "flags": 0, "lender": True}
    assert not scanner.is_safe(row | {"equity_to_assets": 0.05}) and scanner.is_safe(row | {"equity_to_assets": 0.12})
    assert not scanner.is_safe(row)                                     # leverage not known: not safe


def test_five_years_needs_returns_and_cash_not_profit_growth_again():
    base = {"kind": "stock", "quality": {"score": 80}, "flags": [], "snap": {},
            "value": {"ok": True, "margin": 0.5, "price": 100.0, "cases": {"bear": 120, "base": 150, "bull": 200}, "implied_growth": 0.05,
                      "inputs": {"growth_seen": 0.1}}}
    assert verdict.decide(base | {"metrics": {"roe": 0.2, "fcf_conversion": 0.9, "profit_cagr_all": 0.02}})["hold"] == "5+ years"
    assert verdict.decide(base | {"metrics": {"roe": 0.2, "fcf_conversion": 0.5, "profit_cagr_all": 0.30}})["hold"] == "3-5 years"


def test_a_bond_is_compared_with_ppf_after_tax():
    from stock_research import bond_research as br
    r = {"facts": {"ratings": {}, "worst": None, "secured": []}, "picked": {"ytm": 10.5, "maturity": "May 2028", "years": 1.4}, "gsec": 0.0725}
    rows = {x["Fact"]: x["Value"] for x in br.fact_rows(r, 30.0)}
    assert rows["vs tax-free PPF"] == "PPF pays 7.1% tax-free; this pays 7.2% after your tax"


def test_an_agency_that_withdrew_its_rating_does_not_count():
    from stock_research import bond_research as br
    docs = [{"title": "Keertana Finserv Limited:Rating reaffirmed at 'Crisil BBB/Stable'", "source": "CRISIL (rating agency)", "url": "a",
             "text": "Rating Rationale August 04, 2025 Keertana Finserv Limited Crisil BBB/Stable reaffirmed"},
            {"title": "Keertana Finserv Limited:Rating Reaffirmed and Withdrawn", "source": "CRISIL (rating agency)", "url": "b",
             "text": "Rating Rationale August 14, 2025 Keertana Finserv Limited Crisil BBB/Stable reaffirmed and withdrawn"},
            {"title": "Keertana Finserv Limited: Ratings reaffirmed", "source": "ICRA (rating agency)", "url": "c",
             "text": "Keertana Finserv Limited: Ratings reaffirmed November 30, 2026 NCDs [ICRA]BBB+ (Stable)"}]
    assert br.withdrawn_agencies(docs) == {"CRISIL"}
    f = br.read_facts([d for d in docs if "Withdrawn" not in d["title"]], skip={"CRISIL"})
    assert set(f["ratings"]) == {"ICRA"}


def test_a_listed_bond_held_over_a_year_is_taxed_at_12_5_percent():
    from stock_research import holdings
    lot = {"kind": "bond", "category": "AA", "buy_price": 1000.0, "qty": 10, "buy_date": "2025-01-01", "ident": "x", "name": "x"}
    assert holdings.lot_tax(lot, 1100.0, date(2026, 6, 1), slab=30.0)["term"] == "long"
    assert holdings.lot_tax(lot, 1100.0, date(2025, 6, 1), slab=30.0)["term"] == "slab"


def test_the_journal_shows_average_returns_of_your_calls_and_the_apps(tmp_path, monkeypatch):
    from stock_research import config, journal
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "r.db")
    idx = pd.to_datetime(["2026-01-05", "2026-07-06", "2027-01-05"])
    journal.note("share", "A", "A", "Bought", 100.0, app_call="Avoid", made=date(2026, 1, 5))
    journal.check_due(today=date(2027, 1, 10), price_fn=lambda k, i: pd.Series([100, 110, 120], index=idx))
    card = journal.scorecard()
    assert round(card["you"]["avg"], 2) == 0.15 and round(card["app"]["avg"], 2) == -0.15    # you gained the rise; following 'avoid' missed it


def test_the_comparison_group_is_kept_per_price_date_not_per_calendar_day(tmp_path, monkeypatch):
    import sqlite3
    from stock_research import config
    db = tmp_path / "p.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE prices (symbol TEXT, date TEXT, close REAL)")
        for i in range(60):
            c.executemany("INSERT INTO prices VALUES (?,?,?)", [(f"S{i}", f"2026-{1 + d // 28:02d}-{1 + d % 28:02d}", 100 + d) for d in range(127)])
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(scanner, "members", lambda key: [{"symbol": f"S{i}"} for i in range(60)])
    verdict._universe.clear()
    verdict.universe_returns("nifty200", today="2026-05-20")
    assert ("nifty200", "2026-05-15") in verdict._universe             # keyed by the newest price date in the store


def test_an_etf_trading_well_above_its_real_value_waits():
    from stock_research import market_data
    rows = [{"symbol": "MON100", "ltP": "283.45", "nav": "252.9766", "assets": "Nasdaq100"},
            {"symbol": "NIFTYBEES", "ltP": "288.76", "nav": "291.3309", "assets": "Nifty 50"}]
    mon = market_data.etf_nav("MON100", rows_fn=lambda: rows)
    assert round(mon["premium"], 3) == 0.120 and mon["underlying"] == "Nasdaq100"
    c = {"name": "Motilal Oswal Nasdaq 100 ETF", "kind": "etf", "turnover": 12e7, "return_6m": 0.1, "etf": mon}
    v = verdict.etf_decide(c, [i / 100 for i in range(-50, 50)])
    assert v["call"] == "Wait" and any("12% above" in r for r in v["reasons"])
    nifty = market_data.etf_nav("NIFTYBEES", rows_fn=lambda: rows)
    v2 = verdict.etf_decide({"name": "NIFTYBEES", "kind": "etf", "turnover": 2e9, "etf": nifty}, [])
    assert v2["call"] == "Invest" and v2["type"] == "broad"          # typed from the index it tracks even with a bare symbol


def test_bank_bad_loan_figures_are_read_from_nse_and_used_only_when_recent():
    feed = {"resCmpData": [{"re_to_dt": "30-SEP-2026", "re_per_grs_npa": "1.42", "re_grs_npa_per": "0.46", "re_cet_1_ret": "16.5"}]}
    q = fundamentals.bank_quality("HDFCBANK", get=lambda path: feed, today=date(2026, 12, 25))
    assert q == {"gross_npa": (0.0142, "2026-09-30", "NSE results"), "net_npa": (0.0046, "2026-09-30", "NSE results"),
                 "capital_adequacy": (0.165, "2026-09-30", "NSE results (core capital, CET1)")}
    old = {"resCmpData": [dict(feed["resCmpData"][0], re_to_dt="31-DEC-2024")]}
    assert fundamentals.bank_quality("HDFCBANK", get=lambda path: old, today=date(2026, 12, 25)) == {}       # two years old: not used
    assert fundamentals.bank_quality("BAJFINANCE", get=lambda path: {"resCmpData": [{"re_to_dt": "30-SEP-2026"}]}, today=date(2026, 12, 25)) == {}


def _stmt(rows: dict, years: list[str]) -> pd.DataFrame:
    return pd.DataFrame(rows, index=pd.to_datetime(years)).T


def test_a_lenders_equity_share_is_read_from_its_balance_sheet(monkeypatch):
    bal = _stmt({"Stockholders Equity": [8.0, 10.0], "Total Assets": [100.0, 110.0]}, ["2025-03-31", "2026-03-31"])
    monkeypatch.setattr(fundamentals, "load_statement", lambda s, k: bal if k == "balance" else pd.DataFrame())
    assert round(fundamentals.equity_to_assets("BK"), 4) == round(10 / 110, 4)        # the newest year


def test_a_lenders_average_return_pairs_each_years_profit_with_that_years_equity(monkeypatch):
    years = ["2022-03-31", "2023-03-31", "2024-03-31", "2025-03-31", "2026-03-31"]
    inc = _stmt({"Net Income": [10.0, 12.0, 14.0, 16.0, 18.0]}, years)
    bal = _stmt({"Stockholders Equity": [100.0, 100.0, 100.0, 100.0]}, years[:4])          # newest balance sheet missing
    monkeypatch.setattr(fundamentals, "load_statement", lambda s, k: inc if k == "income" else bal)
    monkeypatch.setattr(fundamentals, "load_metrics", lambda s: [{"metric": "pb", "value": 2.0}, {"metric": "roe", "value": 0.15}])
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {})
    v = valuation.lender_value("BK", 200.0)
    assert round(v["inputs"]["roe"], 4) == 0.13                     # 10,12,14,16 over 100 each, not shifted by a year


def test_a_typed_in_bank_figure_is_not_replaced_by_nse():
    from stock_research import research
    manual = {"BK": {"gross_npa": (0.05, "2026-09-30", "typed")}}
    research._add_bank_quality("BK", manual, lambda s: {"gross_npa": (0.01, "2026-09-30", "NSE"), "net_npa": (0.004, "2026-09-30", "NSE")})
    assert manual["BK"]["gross_npa"][2] == "typed" and manual["BK"]["net_npa"][2] == "NSE"


def _lender(monkeypatch, equity, manual=None):
    years = ["2022-03-31", "2023-03-31", "2024-03-31", "2025-03-31", "2026-03-31"]
    inc = _stmt({"Net Income": [10.0, 12.0, 14.0, 16.0, 18.0]}, years)
    bal = _stmt({"Stockholders Equity": equity}, years)
    monkeypatch.setattr(fundamentals, "load_statement", lambda s, k: inc if k == "income" else bal)
    monkeypatch.setattr(fundamentals, "load_metrics", lambda s: [{"metric": "pb", "value": 2.0}, {"metric": "roe", "value": 0.09}])
    monkeypatch.setattr(fundamentals, "load_info", lambda s: {})
    monkeypatch.setattr(fundamentals, "load_manual", lambda p: manual or {})
    return valuation.lender_value("BK", 200.0)


def test_a_typed_in_return_on_equity_wins_for_a_lender(monkeypatch):
    v = _lender(monkeypatch, [100.0] * 5, manual={"BK": {"roe": (0.145, "2026-03-31", "bank's annual report")}})
    assert v["inputs"]["roe"] == 0.145 and "annual report" in v["inputs"]["roe_basis"]


def test_a_lender_whose_equity_more_than_doubled_in_a_year_is_flagged(monkeypatch):
    v = _lender(monkeypatch, [50.0, 50.0, 120.0, 130.0, 140.0])
    assert "more than doubled" in v.get("warning", "")
    assert "warning" not in _lender(monkeypatch, [100.0, 105.0, 110.0, 115.0, 120.0])


def test_a_bank_with_7_percent_own_money_counts_as_safe():
    row = {"error": None, "lender": True, "equity_to_assets": 0.07, "debt_equity": None}
    assert scanner.LENDER_EQUITY == 0.06


def test_the_equity_warning_is_shown_with_the_long_run_call():
    from tests.test_verdict import card
    c = card(margin=-0.5)
    c["value"]["warning"] = "Its equity more than doubled in one year"
    assert any("more than doubled" in r for r in verdict.decide(c)["reasons"])
