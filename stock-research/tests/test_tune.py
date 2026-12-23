import numpy as np
import pandas as pd

from stock_research import market_data, portfolio, tune


def walk(seed, n=252 * 7):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n)))
    idx = pd.bdate_range(end="2026-12-22", periods=n)
    return pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e6}, index=idx)


def test_tuning_scores_combinations_and_restores_the_rules(monkeypatch, tmp_path):
    data = {f"S{i}": walk(i) for i in range(4)}
    monkeypatch.setattr(market_data, "load_prices", lambda s: data[s])
    monkeypatch.setattr(tune, "GRID", {"rsi_hot": [70, 80], "near_atr": [1.0], "momentum": [0.5]})
    monkeypatch.setattr(tune, "STEP", 40)
    monkeypatch.setattr(tune, "MIN_CALLS", 1)
    monkeypatch.setattr(tune, "REPORT", tmp_path / "report.json")
    before = dict(portfolio.RULES)
    rep = tune.run(list(data), workers=2, log=lambda *a: None)
    assert portfolio.RULES == before                                  # tuning never leaves other values behind
    assert rep["shares"] == 4 and rep["train_days"] > 0 and rep["test_days"] > 0 and len(rep["all"]) == 2
    assert rep["best"] in ({"rsi_hot": 70, "near_atr": 1.0, "momentum": 0.5}, {"rsi_hot": 80, "near_atr": 1.0, "momentum": 0.5})
    assert isinstance(rep["adopt"], bool) and (tmp_path / "report.json").exists()
