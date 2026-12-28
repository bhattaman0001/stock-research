from datetime import datetime

from stock_research import news, nse_gateway

_REAL_NSE = news._nse          # kept before the test fixtures swap it for an offline stand-in


def _boom():
    raise RuntimeError("403")


def test_the_own_route_is_tried_first_and_its_answer_saved():
    r = nse_gateway.fetch("etf", own=lambda: {"data": [1]}, library=lambda: {"data": [2]})
    assert r["route"] == "own" and r["data"] == {"data": [1]} and nse_gateway.saved("etf")[0] == {"data": [1]}


def test_the_library_steps_in_when_the_own_route_fails():
    r = nse_gateway.fetch("etf", own=_boom, library=lambda: [2])
    assert r["route"] == "library" and r["data"] == [2]


def test_an_empty_or_html_answer_counts_as_a_failure():
    r = nse_gateway.fetch("etf", own=lambda: "<html>Access Denied</html>", library=lambda: [])
    assert r["route"] == "none" and r["data"] is None and nse_gateway.saved("etf") is None


def test_the_saved_copy_is_used_only_within_its_age():
    nse_gateway.fetch("flows", own=lambda: [1], now=datetime(2026, 12, 20, 18))
    hit = nse_gateway.fetch("flows", own=_boom, max_age_days=7, now=datetime(2026, 12, 26, 18))
    assert hit["route"] == "saved" and hit["data"] == [1] and hit["at"].startswith("2026-12-20")
    assert nse_gateway.fetch("flows", own=_boom, max_age_days=7, now=datetime(2026, 12, 28, 18))["route"] == "none"


def test_requests_are_spaced_out(monkeypatch):
    waits = []
    monkeypatch.setattr(nse_gateway, "_sleep", waits.append)
    monkeypatch.setattr(nse_gateway, "_clock", iter([0.0, 0.1, 0.1, 0.5]).__next__)
    monkeypatch.setattr(nse_gateway, "_last_call", None)
    monkeypatch.setattr(nse_gateway.config, "NSE_MIN_GAP", 0.35)
    nse_gateway.space()
    nse_gateway.space()
    assert len(waits) == 1 and abs(waits[0] - 0.25) < 1e-9


def test_every_own_nse_request_is_spaced_through_the_gateway(monkeypatch):
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b'{"ok": 1}'

    class Opener:
        def open(self, req, timeout): return Resp()

    calls = []
    monkeypatch.setattr(news, "_nse_opener", Opener())
    monkeypatch.setattr(nse_gateway, "space", lambda: calls.append(1))
    assert _REAL_NSE(news.NSE + "/api/etf") == b'{"ok": 1}' and calls == [1]


def test_ipo_get_goes_through_the_gateway(monkeypatch):
    from stock_research import ipo
    seen = []
    monkeypatch.setattr(nse_gateway, "get_json", lambda path, get=None: seen.append(path) or {"data": []})
    assert ipo._get("/api/ipo-current-issue") == {"data": []} and seen == ["/api/ipo-current-issue"]


def test_an_error_object_from_nse_does_not_replace_a_good_saved_copy():
    nse_gateway.fetch("shp:ITC", own=lambda: [{"xbrl": "a"}], valid=lambda d: isinstance(d, list))
    r = nse_gateway.fetch("shp:ITC", own=lambda: {"msg": "No data"}, valid=lambda d: isinstance(d, list))
    assert r["route"] == "saved" and r["data"] == [{"xbrl": "a"}] and nse_gateway.saved("shp:ITC")[0] == [{"xbrl": "a"}]
