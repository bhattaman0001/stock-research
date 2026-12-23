import urllib.error

import pytest

from stock_research import news, storage


def test_lines_are_appended_with_time_status_action_and_detail():
    storage.write("abc", "prices", "OK", "+3 rows")
    storage.write("ABC", "news", "FAIL", "HTTPError\n503")
    lines = storage.read("ABC")
    assert len(lines) == 2 and lines[0].endswith("| OK   | prices | +3 rows") and lines[1].endswith("| FAIL | news | HTTPError 503")


def test_attempt_logs_the_result_or_the_error_and_reraises():
    assert storage.attempt("ABC", "step", lambda: 7) == 7
    with pytest.raises(KeyError):
        storage.attempt("ABC", "boom", lambda: {}["x"])
    text = "\n".join(storage.read("ABC"))
    assert "OK   | step | 7" in text and "FAIL | boom | KeyError" in text


def test_a_bad_status_is_rejected_and_odd_symbols_are_safe_file_names():
    with pytest.raises(ValueError):
        storage.write("ABC", "x", "MAYBE")
    assert storage.path("../evil/NAME").parent == storage.log_dir()


def test_a_log_that_cannot_be_written_never_breaks_the_caller(monkeypatch, tmp_path):
    (tmp_path / "afile").write_text("not a folder")
    monkeypatch.setattr(storage, "log_dir", lambda: tmp_path / "afile" / "stocks")      # a folder cannot be made inside a file
    storage.write("ABC", "x", "OK", "fine")             # must not raise


class _Resp:
    def __init__(self, body): self.body = body
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return self.body


def test_news_retries_a_temporary_503_then_succeeds(monkeypatch):
    calls = []
    def fake(req, timeout, context):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError("u", 503, "Service Unavailable", {}, None)
        return _Resp(b"<rss><channel><item><title>T</title></item></channel></rss>")
    monkeypatch.setattr(news.urllib.request, "urlopen", fake)
    monkeypatch.setattr(news, "RETRY_WAITS", (0, 0))
    assert len(news._items("https://news.google.com/x")) == 1 and len(calls) == 3


def test_news_names_the_status_code_when_it_keeps_failing(monkeypatch):
    def fake(req, timeout, context): raise urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
    monkeypatch.setattr(news.urllib.request, "urlopen", fake)
    monkeypatch.setattr(news, "RETRY_WAITS", (0, 0))
    with pytest.raises(RuntimeError, match="HTTP 429 Too Many Requests from news.google.com"):
        news._items("https://news.google.com/x")
