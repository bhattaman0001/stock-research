import time

import pytest

from stock_research import fixed_income as bl


@pytest.fixture(autouse=True)
def fresh_cache():
    bl._bench_cache.clear()
    yield
    bl._bench_cache.clear()

PAGE = ('{"description": "The yield on India 10Y Bond Yield eased to 7.22% in December", '
        '"alternateName": "India 10-Year Government Bond Yield - Historical Dataset (1994-04-28/2026-12-11)"}').encode()


def test_the_borrower_and_bond_type_are_read_from_what_was_typed():
    assert bl.parse_text("Jio Credit 8.5% NCD 2030") == ("Jio Credit", "corporate")
    assert bl.parse_text("Muthoot Finance bonds") == ("Muthoot Finance", "corporate")
    assert bl.parse_text("SGB 2031")[1] == "sgb" and bl.parse_text("7.26% G-Sec 2033")[1] == "gsec"
    assert bl.parse_text("tax free bond NHAI")[1] == "taxfree" and bl.parse_text("Karnataka SDL")[1] == "sdl"
    assert bl.parse_text("Navi Finserv Ltd. May '28") == ("Navi Finserv", "corporate")                 # company suffix, month and year are not the name


def test_the_government_yield_and_date_are_read_from_the_page():
    assert bl.gsec_yield(fetch=lambda u: PAGE) == (pytest.approx(0.0722), "2026-12-11")
    assert bl.gsec_yield(fetch=lambda u: b"<html>nothing here</html>") is None
    assert bl.gsec_yield(fetch=lambda u: PAGE.replace(b"7.22%", b"72.2%")) is None             # absurd numbers are not trusted


def test_cnbc_and_trading_economics_pages_are_read_and_a_dead_source_is_skipped():
    cnbc = b'{"FormattedQuote":[{"symbol":"IN10Y","last":"7.222%","last_time":"2026-12-18T06:29:09.000-0500"}]}'
    te = b"India 10Y Bond Yield rose to 7.24% on December 18, 2026, marking a rise"
    assert bl.gsec_yield(fetch=lambda u: cnbc) == (pytest.approx(0.07222), "2026-12-18")
    def first_dead(u):
        if "cnbc" in u:
            raise TimeoutError("timed out")
        return te
    assert bl.gsec_yield(fetch=first_dead) == (pytest.approx(0.0724), "2026-12-18")


def test_a_failed_benchmark_read_is_remembered_so_the_next_lookup_does_not_wait(monkeypatch):
    calls = []
    def slow(url):
        calls.append(url)
        raise TimeoutError("timed out")
    monkeypatch.setattr(bl, "_quick_get", slow)
    for _ in range(2):
        with pytest.raises(Exception):
            bl.gsec_yield()
    assert len(calls) == len(bl.BENCH_URLS)                          # each source tried once; the second call used the remembered failure
    bl._bench_cache.clear()
    monkeypatch.setattr(bl, "_quick_get", lambda u: PAGE)
    assert bl.gsec_yield()[0] == pytest.approx(0.0722) and bl.gsec_yield()[0] == pytest.approx(0.0722)


def items(*titles):
    return lambda url: [{"title": t, "source": "ET", "published": "2026-12-10", "url": "https://x.test/" + str(i)} for i, t in enumerate(titles)]


def test_rating_headlines_come_first_and_duplicates_are_dropped():
    got = bl.bond_news("Abc", items_fn=items("Abc raises funds - ET", "CRISIL upgrades Abc bonds - Mint", "Abc raises funds - Mint"))
    assert [n["title"] for n in got] == ["CRISIL upgrades Abc bonds", "Abc raises funds"] and got[0]["rating"] and not got[1]["rating"]


def test_lookup_runs_the_three_fetches_at_the_same_time_and_reports_each_from_the_calling_thread():
    import threading
    seen, started = [], []
    def slow_fetch(url):
        started.append(time.time()); time.sleep(0.3); return PAGE
    def slow_items(url):
        started.append(time.time()); time.sleep(0.3); return [{"title": "Jio Credit raises funds - ET", "source": "ET", "published": "2026-12-10", "url": ""}]
    def slow_search(q):
        started.append(time.time()); time.sleep(0.3); return [{"symbol": "JIOFIN.NS", "longname": "Jio Financial Services", "quoteType": "EQUITY"}]
    def slow_terms(url):
        started.append(time.time()); time.sleep(0.3); return "<html>no bonds</html>"
    t0 = time.time()
    r = bl.lookup("Jio Credit bonds", progress=lambda s: seen.append(threading.current_thread()), search_fn=slow_search, fetch=slow_fetch, items_fn=slow_items, exists=lambda s: False, terms_get=slow_terms)
    assert time.time() - t0 < 0.8 and max(started) - min(started) < 0.2          # four 0.3 s fetches took about 0.3 s, not 1.2 s
    assert set(seen) == {threading.current_thread()}
    assert r["benchmark"][0] == pytest.approx(0.0722) and [c["symbol"] for c in r["candidates"]] == ["JIOFIN"] and r["news"][0]["title"] == "Jio Credit raises funds"


def test_one_failed_source_is_reported_and_the_others_still_return():
    def boom(url):
        raise TimeoutError("timed out")
    r = bl.lookup("Jio Credit bonds", search_fn=lambda q: [], fetch=boom, items_fn=items("Jio Credit raises funds - ET"), exists=lambda s: False, terms_get=boom)
    assert r["benchmark"] is None and r["news"] and not [s for s in r["steps"] if s["step"] == "government bond yield"][0]["ok"]
    assert "TimeoutError" in [s for s in r["steps"] if not s["ok"]][0]["detail"]


def test_a_government_bond_skips_the_company_search_and_the_news():
    r = bl.lookup("SGB 2031", fetch=lambda u: PAGE)
    assert [s["step"] for s in r["steps"]] == ["government bond yield"] and r["candidates"] == [] and r["news"] is None


def test_a_company_bond_needs_a_borrower_name():
    with pytest.raises(ValueError, match="borrower"):
        bl.lookup("bonds ncd", fetch=lambda u: PAGE)
