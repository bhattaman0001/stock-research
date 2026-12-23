import numpy as np
import pandas as pd

from stock_research import technicals


def make(n=300, seed=0):
    rng = np.random.default_rng(seed)
    close = 100 + np.cumsum(rng.normal(0, 1, n))
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.DataFrame({"open": close - 0.2, "high": close + 1, "low": close - 1,
                         "close": close, "volume": rng.integers(1_000, 5_000, n)}, index=idx)


def test_sma_known_value():
    assert technicals.sma(pd.Series([1, 2, 3, 4, 5.0]), 3).iloc[-1] == 4.0


def test_rsi_bounds_and_uptrend():
    r = technicals.rsi(pd.Series(np.arange(1, 100.0))).dropna()
    assert (r >= 0).all() and (r <= 100).all() and r.iloc[-1] > 99


def test_add_all_columns_and_atr_positive():
    d = technicals.add_all(make())
    for c in ("sma200", "macd", "rsi14", "atr14", "bb_upper", "obv", "vol_spike"):
        assert c in d.columns
    assert (d["atr14"].dropna() > 0).all()


def test_doji_and_bullish_engulfing():
    df = pd.DataFrame({"open": [10, 10.0], "high": [10.5, 11.0], "low": [9.5, 9.0],
                       "close": [10.02, 10.0]}, index=pd.bdate_range("2024-01-01", periods=2))
    assert technicals.doji(df).all()
    eng = pd.DataFrame({"open": [10.0, 9.0], "high": [10.2, 11.2], "low": [8.8, 8.9],
                        "close": [9.2, 11.0]}, index=pd.bdate_range("2024-01-01", periods=2))
    assert technicals.bullish_engulfing(eng).iloc[-1]


def test_levels_cluster_and_split():
    z = technicals.cluster(pd.Series([100, 101, 150]))
    assert len(z) == 2 and z[0]["touches"] == 2
    sr = technicals.support_resistance(make())
    assert set(sr) == {"support", "resistance"}


def test_cluster_does_not_chain():
    # 100,101,102.4,103.8,105.2 ... each within 1.5% of the previous but the run spans ~10%
    run = pd.Series([100 * 1.013 ** i for i in range(8)])
    zones = technicals.cluster(run)
    assert len(zones) > 1 and max(z["touches"] for z in zones) <= 2


