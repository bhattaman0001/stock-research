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










