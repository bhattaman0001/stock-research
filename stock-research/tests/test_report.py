"""The share report: one page, plain words, every figure, no drop-downs."""
from stock_research import report


def _verdict(call="Wait", colour="gray"):
    return {"call": call, "colour": colour, "hold": "", "reasons": ["Business is strong", "Price is above its worth"]}


def base_card(kind="stock") -> dict:
    return {
        "symbol": "ITC", "name": "ITC Limited", "kind": kind, "sector": "Consumer Defensive", "made": "2026-12-28",
        "facts": {"as_of": "24 Dec 2026", "close": 296.5, "change_pct": -2.43}, "steps": [], "note": "",
        "verdict": _verdict(), "short": {"call": "Don't invest", "colour": "red", "rank": 0.6, "hold": "", "reasons": ["Ranks in the middle of Nifty 200"]},
        "three": {"call": "Don't invest", "colour": "red", "hold": "", "reasons": ["Follows the 6-month ranking; weaker"]}, "size": {"line": "Put in nothing for now", "reasons": []},
        "quality": {"score": 75}, "metrics": {"roe": 0.29, "debt_equity": 0.0, "profit_cagr_all": 0.03}, "return_6m": 0.02,
        "flags": [], "headlines": [], "official": [], "checklists": None,
    }


def full_card() -> dict:
    c = base_card()
    c.update({
        "value": {"ok": True, "margin": -0.45, "price": 296.5, "cases": {"bear": 135, "base": 162, "bull": 195}, "implied_growth": 0.12,
                  "inputs": {"growth_seen": 0.03},
                  "sensitivity": {"growths": [0.015, 0.03, 0.039], "discounts": [0.11, 0.12, 0.13],
                                  "values": [[179, 154, 135], [189, 162, 142], [195, 167, 146]]}},
        "cash_profit": {"years": [{"year": "FY2026", "ratio": 0.89}, {"year": "FY2025", "ratio": 0.51}], "typical": 0.81, "mark": "✅",
                        "note": "rule of thumb: 80%+ means the profit is backed by cash"},
        "pe": {"today": {"pe": 19.81, "date": "2026-12-24"}, "history": [{"year": "FY2026", "pe": 17.4}, {"year": "FY2025", "pe": 14.8}]},
        "range": [{"horizon": "1 year", "worst_10": -0.27, "middle": 0.07, "best_10": 0.55, "loss_share": 0.37, "windows": 2000}],
        "nse": {"price": {"nse_close": 296.5, "date": "2026-12-24", "differences": []},
                "delivery": {"latest": 47.57, "date": "2026-12-24", "average": 54.0, "days": 20},
                "holding": [{"quarter": "Sep 2026", "fii": 33.22, "dii": 49.82, "promoter": None},
                            {"quarter": "Jun 2026", "fii": 34.23, "dii": 49.13, "promoter": None}],
                "insiders": {"buys": {"count": 0, "value": 0.0}, "sells": {"count": 0, "value": 0.0}, "pledges": 0, "people": [],
                             "big_holders": [{"name": "GQG Partners LLC", "side": "sold", "change": 0.32, "after": 3.17, "date": "2026-10-27"}]},
                "effect": {"rose": {"quarters": 1, "next_return": -0.067}, "fell": {"quarters": 3, "next_return": -0.017}, "used": 4}},
        "market_flows": {"date": "2026-12-24", "fii_net": -1855.15, "dii_net": 2211.2},
        "reading": {"summary": {"good": [{"text": "Bought Century Pulp and Paper", "quote": "q", "doc": "results 2026-11-02", "page": 4}],
                                "bad": [{"text": "Excise duty rose sharply", "quote": "q", "doc": "results 2026-11-02", "page": 4}],
                                "notice": [], "watch": [], "tone": {"word": "steady", "line": "Factual and even"}},
                    "at": "2026-12-28T10:00:00", "docs": ["a", "b"]},
        "reading_running": False,
        "checklists": {"buffett": {"passed": 5, "out_of": 6, "rules": [], "score": 85, "pass": True, "breaker": None},
                       "coffee_can": {"pass": None, "years": 4, "label": "too new", "rows": []}},
        "flags": ["debt rising"],
        "headlines": [{"title": "ITC shares fall on excise news", "source": "ET", "published": "2026-12-20", "tone": "negative", "url": ""}],
        "official": [{"title": "Outcome of Board Meeting", "date": "2026-11-02", "url": "", "kind": "results", "source": "NSE filing"}],
    })
    return c


def bank_card() -> dict:
    c = full_card()
    c["kind"] = "bank"
    c["cash_profit"] = None
    c["value"] = {"ok": True, "method": "pb", "margin": 0.2, "price": 859.8, "cases": {"bear": 400, "base": 488, "bull": 560}, "implied_growth": None,
                  "inputs": {}}
    return c


def bare_card() -> dict:
    c = base_card()
    c.update({"quality": {}, "metrics": {}, "return_6m": None, "facts": {"as_of": "24 Dec 2026", "close": 100.0, "change_pct": 1.0}})
    return c


def keys(card):
    return [s["key"] for s in report.sections(card)]


def test_a_full_company_card_has_every_section_in_order():
    assert keys(full_card()) == ["call", "business", "price", "who", "reading", "today", "checks", "risks", "news", "sources"]


def test_a_bank_has_no_cash_table_and_no_worth_grid():
    secs = {s["key"]: s for s in report.sections(bank_card())}
    tables = [t["title"] for s in secs.values() for t in s["tables"]]
    assert "Cash against profit" not in tables and "What moves the worth" not in tables


def test_a_bare_new_listing_shows_only_what_it_has():
    assert keys(bare_card()) == ["call", "today", "sources"]


def test_a_section_mark_follows_its_scorecard_rows():
    secs = {s["key"]: s for s in report.sections(full_card())}
    assert secs["price"]["mark"] == "❌"                      # price far above its worth
    assert secs["who"]["mark"] == "" and secs["reading"]["mark"] == ""


def test_fii_and_dii_full_names_appear_once():
    text = " ".join(" ".join(s["lines"]) + " " + (s.get("note") or "") for s in report.sections(full_card()))
    assert text.count("Foreign Institutional Investors") == 1 and text.count("Domestic Institutional Investors") == 1


def test_the_prose_reads_in_about_a_minute():
    assert report.prose_words(report.sections(full_card())) <= 220


def test_the_reading_section_says_when_it_is_running_or_not_read():
    c = full_card(); c["reading"], c["reading_running"] = None, True
    assert "Reading the filings now" in {s["key"]: s for s in report.sections(c)}["reading"]["note"]
    c["reading_running"] = False
    assert "Not read yet" in {s["key"]: s for s in report.sections(c)}["reading"]["note"]


def test_the_call_heading_says_what_to_do_and_how_much():
    assert report.sections(full_card())[0]["heading"] == "Wait: put in nothing for now"


def test_the_fii_dii_effect_reads_plainly():
    who = {s["key"]: s for s in report.sections(full_card())}["who"]
    line = next(l for l in who["lines"] if "next quarter" in l)
    assert "When institutions bought more, next quarter -7% (1q); when they sold, next quarter -2% (3q)" in line


def _app(card_fn: str):
    from streamlit.testing.v1 import AppTest
    script = f"from stock_research import report_view\nfrom tests.test_report import {card_fn}\nreport_view.render_report({card_fn}(), 't')"
    return AppTest.from_string(script, default_timeout=30).run()


def test_the_report_draws_every_section_with_no_drop_downs():
    at = _app("full_card")
    assert not at.exception and not at.expander
    text = " ".join(m.value for m in at.markdown)
    order = [h for h in ("Wait: put in nothing for now", "The business", "The price", "Who is buying", "What the filings and news say",
                         "Price today", "Famous investors' checks", "Risks", "News and filings", "Sources") if h in text]
    assert len(order) == 10 and [text.index(h) for h in order] == sorted(text.index(h) for h in order)
    assert len(at.table) >= 5


def test_a_bank_and_a_new_listing_draw_without_errors():
    assert not _app("bank_card").exception and not _app("bare_card").exception


def test_a_company_share_opens_as_the_report_and_an_etf_keeps_its_screen():
    from streamlit.testing.v1 import AppTest
    share = AppTest.from_string("from stock_research import card_view\nfrom tests.test_report import full_card\n"
                                "card_view.render_card(full_card(), 's')", default_timeout=30).run()
    assert not share.exception and not share.expander and "The business" in " ".join(m.value for m in share.markdown)
    etf = AppTest.from_string("from stock_research import card_view\nfrom tests.test_home import card\n"
                              "card_view.render_card(card('etf'), 'e')", default_timeout=30).run()
    assert not etf.exception and etf.expander


def test_the_call_says_how_long_to_hold_and_keeps_its_colour():
    c = full_card(); c["verdict"] = {**c["verdict"], "call": "Invest", "colour": "green", "hold": "5+ years"}
    call = report.sections(c)[0]
    assert "Hold 5+ years." in call["lines"] and call["colour"]


def test_dividends_and_owners_are_shown_when_nse_has_no_shareholding(monkeypatch):
    from stock_research import card_view
    monkeypatch.setattr(card_view, "_giving_back", lambda card: "no dividend in the last year")
    c = bare_card(); c["metrics"] = {"promoter_holding": 0.52, "institutional_holding": 0.31}
    secs = {s["key"]: s for s in report.sections(c)}
    assert any("no dividend in the last year" in l for l in secs["today"]["lines"])
    assert any("founders 52%" in l for l in secs["who"]["lines"])


def test_worth_grid_growth_rates_are_told_apart():
    price = {s["key"]: s for s in report.sections(full_card())}["price"]
    grid = next(t for t in price["tables"] if t["title"] == "What moves the worth")
    assert [r["Growth a year"] for r in grid["rows"]] == ["1.5%", "3.0%", "3.9%"]


def test_meeting_notices_are_left_out_of_news_and_filings():
    c = full_card()
    c["official"] = [{"title": "Con. Call Updates: ITC Limited has informed the Exchange about Schedule of meet", "date": "2026-11-04",
                      "url": "", "kind": "announcement"}] + c["official"]
    news_sec = {s["key"]: s for s in report.sections(c)}["news"]
    assert all("Schedule of meet" not in r["What"] for r in news_sec["tables"][0]["rows"])


def test_without_a_worth_figure_the_pe_and_range_tables_still_show():
    c = full_card(); c["value"] = {"ok": False, "why": "no cash flow value"}
    price = {s["key"]: s for s in report.sections(c)}.get("price")
    assert price and {t["title"] for t in price["tables"]} >= {"P/E (price to earnings)", "What happened before"}


def test_a_quarter_without_dii_does_not_break_the_report():
    c = full_card(); c["nse"]["holding"][0]["dii"] = None
    assert report.sections(c)


def test_missing_or_zero_market_flows_read_sensibly():
    c = full_card(); c["market_flows"] = {"date": "2026-12-24", "fii_net": 0.0, "dii_net": None}
    who = {s["key"]: s for s in report.sections(c)}["who"]
    assert not any("₹0 crore" in l for l in who["lines"])


def test_risks_keep_their_capital_letters():
    c = full_card(); c["flags"] = ["ROE fell below 10%"]
    risks = {s["key"]: s for s in report.sections(c)}["risks"]
    assert risks["lines"] == ["ROE fell below 10%."]


def test_a_headline_without_a_title_is_skipped():
    c = full_card(); c["headlines"] = [{"source": "ET", "published": "2026-12-20"}]
    assert report.sections(c)


def test_a_realistic_full_report_stays_within_the_word_budget():
    c = full_card()
    c["flags"] = ["operating margin fell 2+ points in 2 years", "debt rose 40% in a year", "promoter pledge above 10%", "receivables grew faster than sales"]
    c["nse"]["insiders"]["big_holders"] = [{"name": "Long Name Global Opportunities Fund LLC", "side": "sold", "change": 0.32, "after": 3.17, "date": "2026-10-27"}]
    c["nse"]["insiders"]["buys"] = {"count": 7, "value": 3.74e9}
    c["nse"]["price"]["differences"] = [{"date": "2026-12-24", "nse": 296.5, "yahoo": 290.0, "gap": 0.022}]
    c["reading_running"] = True
    assert report.prose_words(report.sections(c)) <= 220


def test_the_chart_has_no_string_tooltip_formatter():
    import inspect
    from stock_research import report_view
    assert '"valueFormatter": "%' not in inspect.getsource(report_view)


def test_the_reading_state_comes_from_the_job_not_the_saved_card(monkeypatch):
    from stock_research import reading, report_view
    saved = {"summary": {"good": [], "bad": [], "notice": [], "watch": [], "tone": {"word": "steady", "line": ""}}, "at": "2026-12-28T11:00:00", "docs": []}
    monkeypatch.setattr(reading, "latest", lambda symbol: saved)
    monkeypatch.setattr(reading, "status", lambda: {"running": False, "current": ""})
    card = {**full_card(), "reading": None, "reading_running": True}          # the card was saved while reading
    live, running = report_view.reading_state(card)
    assert running is False and live["reading"] == saved
    monkeypatch.setattr(reading, "status", lambda: {"running": True, "current": "ITC"})
    assert report_view.reading_state(card)[1] is True


def test_rupee_amounts_have_one_rupee_sign_and_indian_grouping():
    assert report._rs(617.0) == "₹617" and report._rs(100000.0) == "₹1,00,000" and report._rs(2475.4) == "₹2,475"


def test_a_change_that_rounds_to_nothing_reads_0_percent_not_minus_0():
    assert report._pct(-0.003, True) == "0%" and report._pct(0.004, True) == "0%" and report._pct(-0.02, True) == "-2%"


def test_the_checks_section_says_whether_the_adjustment_applies():              # 13
    from stock_research import investor_backtest, report
    investor_backtest.save({"years": [], "wins": 4, "judged": 9, "kept": False})
    sec = report._checks({"checklists": {"coffee_can": {"pass": None, "label": "too new", "rows": []}}})
    assert any("4 of 9" in l for l in sec["lines"])
