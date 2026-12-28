from datetime import datetime
import pytest

from stock_research import sources


def test_a_fetch_that_works_is_recorded_as_ok(monkeypatch):
    monkeypatch.setattr(sources, "_last", {})
    f = sources.track("nse")(lambda x: x * 2)
    assert f(3) == 6
    s = {r["name"]: r for r in sources.status()}
    assert s["nse"]["ok"] is True and s["nse"]["error"] == "" and s["nse"]["when"]
    assert s["yahoo"]["ok"] is None                                   # never tried this session


def test_a_failed_fetch_is_recorded_and_still_raises(monkeypatch):
    monkeypatch.setattr(sources, "_last", {})

    @sources.track("agencies")
    def boom():
        raise TimeoutError("read timed out")
    with pytest.raises(TimeoutError):
        boom()
    s = {r["name"]: r for r in sources.status()}["agencies"]
    assert s["ok"] is False and "read timed out" in s["error"]


def test_every_outside_fetcher_is_tracked():
    from stock_research import agencies, bond_research, fundamentals, ipo, market_data, news, products
    for fn in (ipo._get, products._get, agencies._get, news._fetch, fundamentals.fetch_fundamentals, market_data._download, bond_research.web_search):
        assert getattr(fn, "source", None) in sources.SOURCES, fn.__name__


def test_the_status_reads_as_one_short_line_per_source(monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(sources, "_last", {"nse": (True, datetime(2026, 12, 25, 20, 5), ""),
                                           "web": (False, datetime(2026, 12, 25, 20, 7), "HTTPError: 403 bot check")})
    lines = sources.lines()
    assert ":green[●] **NSE**: worked at 20:05" in lines
    assert ":red[●] **Web search**: failed at 20:07 (HTTPError: 403 bot check)" in lines
    assert ":gray[●] **Yahoo Finance**: not used yet" in lines


def test_the_line_names_a_backup_route(monkeypatch):
    monkeypatch.setattr(sources, "_last", {"nse": (True, datetime(2026, 12, 28, 16, 30), "")})
    monkeypatch.setattr(sources, "_route", {})
    sources.record("nse", "library")
    assert "(backup: nselib)" in next(l for l in sources.lines() if "**NSE**" in l)


def test_the_line_names_a_saved_copy_and_its_date(monkeypatch):
    monkeypatch.setattr(sources, "_last", {"nse": (True, datetime(2026, 12, 28, 16, 30), "")})
    monkeypatch.setattr(sources, "_route", {})
    sources.record("nse", "saved", at="2026-12-26T18:00:00")
    assert "(saved copy from 26 Dec)" in next(l for l in sources.lines() if "**NSE**" in l)


def test_the_gateway_records_its_route(monkeypatch):
    from stock_research import nse_gateway
    monkeypatch.setattr(sources, "_route", {})
    nse_gateway.fetch("k", own=lambda: (_ for _ in ()).throw(RuntimeError("x")), library=lambda: [1])
    assert sources.status()[0]["route"] == "library"
