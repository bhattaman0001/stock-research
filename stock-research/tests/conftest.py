import pytest

from stock_research import llm as _llm

LLM_CALLS = ("chat_json", "chat_stream", "embed", "_call")
REAL_LLM = {name: getattr(_llm, name) for name in LLM_CALLS}     # for the few tests of llm.py itself, with the network faked

from stock_research import config, storage


@pytest.fixture(autouse=True)
def isolated_stock_logs(tmp_path, monkeypatch):
    """Tests must never write into the real data/logs/stocks folder."""
    monkeypatch.setattr(storage, "log_dir", lambda: tmp_path / "stock-logs")


@pytest.fixture(autouse=True)
def isolated_query_log(tmp_path, monkeypatch):
    """Tests must never write into the real query log or research database."""
    monkeypatch.setattr(config, "BACKGROUND_ANSWERS", False)     # answers written in-line so AppTest sees them in one run
    monkeypatch.setattr(storage, "LOG_FILE", tmp_path / "queries.log")
    monkeypatch.setattr(config, "RESEARCH_DB", tmp_path / "research.db")
    monkeypatch.setattr(config, "BARS_DB", tmp_path / "bars.db")               # nor the real intraday history
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "prices.db")              # nor the real price store


@pytest.fixture(autouse=True)
def no_real_rewrites(monkeypatch):
    """The self-checking loop would call the real local model to rewrite a fake test answer: tests keep the draft instead."""
    from stock_research import assistant
    monkeypatch.setattr(assistant, "revise", lambda history, question, answer, problem, *a, **k: iter([answer]))


@pytest.fixture(autouse=True)
def no_live_prices(monkeypatch):
    """No test fetches live prices from Yahoo; a test that needs a quote sets one. The app's 60-second quote cache is cleared too."""
    from stock_research import app, market_data
    def offline(*a, **k):
        raise ConnectionError("tests do not fetch live prices")
    monkeypatch.setattr(market_data, "_yahoo_history", offline)
    app._quote.clear()
    yield
    app._quote.clear()


@pytest.fixture(autouse=True)
def isolated_vectors(tmp_path, monkeypatch):
    """Tests use their own vector store, never data/vectors."""
    monkeypatch.setattr(config, "VECTOR_DIR", tmp_path / "vectors")
    monkeypatch.setattr(config, "IMPORTS_DIR", tmp_path / "imports")           # nor the real downloaded history


@pytest.fixture(autouse=True)
def no_official_downloads(monkeypatch):
    """No test downloads from NSE, AMFI or SEBI; tests that need them pass fakes."""
    from stock_research import news
    def offline(*a, **k):
        raise ConnectionError("tests do not download official documents")
    monkeypatch.setattr(news, "_nse", offline)
    monkeypatch.setattr(news, "_amfi_cache", {"at": 1e18, "navs": {}})
    from stock_research import rhp
    monkeypatch.setattr(rhp, "_get", offline)


@pytest.fixture(autouse=True)
def no_model_warm_up(monkeypatch):
    """The screen loads the model in the background on start; tests never touch the real Ollama."""
    from stock_research import llm
    monkeypatch.setattr(llm, "warm_up", lambda model: None)


@pytest.fixture(autouse=True)
def no_fund_ranking(monkeypatch):
    """Looking up a fund would download its whole category to rank it: tests skip that unless they set it up."""
    from stock_research import fund_rank
    monkeypatch.setattr(fund_rank, "position", lambda *a, **k: None)
    def offline(*a, **k):
        raise ConnectionError("tests do not download fund histories")
    monkeypatch.setattr(fund_rank, "_navall_text", offline)          # so the planner's three-plan view falls back to the single plan


@pytest.fixture(autouse=True)
def no_market_mood(monkeypatch):
    """The market mood downloads Nifty and India VIX: tests get no mood unless they set one up."""
    from stock_research import market_mood
    monkeypatch.setattr(market_mood, "mood", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def no_nse_spacing(monkeypatch):
    """Tests never wait between fake NSE requests."""
    monkeypatch.setattr(config, "NSE_MIN_GAP", 0)


@pytest.fixture(autouse=True)
def fresh_source_routes(monkeypatch):
    """Which route a source last used is per test, never carried over from another test."""
    from stock_research import sources
    monkeypatch.setattr(sources, "_route", {})


@pytest.fixture(autouse=True)
def no_library_downloads(monkeypatch):
    """No test reaches NSE through the backup library either; a test that needs it passes a fake."""
    from stock_research import nse_data
    def offline(*a, **k):
        raise ConnectionError("tests do not download through the NSE library")
    monkeypatch.setattr(nse_data, "_library", offline)


@pytest.fixture(autouse=True)
def no_flows_library_downloads(monkeypatch):
    """The FII/DII backup route is blocked in tests too."""
    from stock_research import nse_data
    def offline(*a, **k):
        raise ConnectionError("tests do not download through the NSE library")
    monkeypatch.setattr(nse_data, "_flows_library", offline)


@pytest.fixture(autouse=True)
def no_pe_library_downloads(monkeypatch):
    """The P/E backup route is blocked in tests too."""
    from stock_research import nse_data
    def offline(*a, **k):
        raise ConnectionError("tests do not download through the NSE library")
    monkeypatch.setattr(nse_data, "_pe_library", offline, raising=False)


@pytest.fixture(autouse=True)
def no_model_calls(monkeypatch):
    """No test calls the local model for JSON answers; tests that need one pass a fake."""
    from stock_research import llm
    def offline(*a, **k):
        raise ConnectionError("tests do not call the local model")
    for name in LLM_CALLS:                                          # every way llm.py reaches Ollama, even when it is running
        monkeypatch.setattr(llm, name, offline, raising=False)


@pytest.fixture(autouse=True)
def no_background_reading(monkeypatch):
    """Building a card in a test never starts the model reading in the background."""
    from stock_research import research
    monkeypatch.setattr(research, "_start_reading", lambda symbols: False, raising=False)
    from stock_research import reading
    monkeypatch.setattr(reading, "ensure_auto", lambda: None)       # no automatic reading loop in tests
    from stock_research import practice
    monkeypatch.setattr(practice, "ensure_checker", lambda *a, **k: None)   # no practice checker loop in tests
    monkeypatch.setattr(practice, "_refresh", lambda symbol: None)          # no price downloads when settling in tests
    monkeypatch.setattr(practice, "_collect_daily", lambda now: None)       # no Nifty 100 downloads from the checker in tests
    monkeypatch.setattr(practice, "_options_tick", lambda now: None)        # no live option prices from the checker in tests
    from stock_research import options
    monkeypatch.setattr(options, "fetch_chain", lambda expiry: (_ for _ in ()).throw(ConnectionError("no NSE in tests")))


@pytest.fixture(autouse=True)
def fresh_streamlit_caches():
    """Each test starts with empty st.cache_data caches (the model list and the RSI(2) list are cached for minutes in the app)."""
    import streamlit as st
    st.cache_data.clear()
    yield
