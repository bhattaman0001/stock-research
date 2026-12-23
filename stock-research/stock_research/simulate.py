"""Simulate: what a plan could be worth each year, as a range (bad, typical, good case), from real past returns.

How it works (Monte Carlo with a block bootstrap):
  - Fixed parts (government schemes, deposits) grow at their own after-tax rate: no range, the rate is known.
  - The equity part is invested in the chosen funds. Their real month-by-month returns (the same months for every fund, so they move
    together as they did) are cut into 12-month blocks; each simulated path strings random blocks together until it covers the years.
    Keeping whole years together keeps the streaks (a bad year often follows a bad year) that picking single months would break.
  - At the end, equity gains are taxed: long-term (held over 12 months) at 12.5% on gains above ₹1.25 lakh, short-term at 20%, plus cess.
  - Bad case = the 10th percentile (1 path in 10 did worse), typical = the median, good case = the 90th percentile.

It is the past replayed in a different order, not a forecast: a crash bigger than any in the funds' history is not in it.
"""

import numpy as np
import pandas as pd

from stock_research import assistant

PATHS = 5000
BLOCK = 12                 # months kept together in one draw
MAX_MONTHS = 120           # use at most the last 10 years of history
MIN_MONTHS = 36


def joint_returns(navs: dict[str, pd.Series]) -> pd.DataFrame:
    """Monthly returns of every fund, over the months they all have (last 10 years at most)."""
    m = pd.DataFrame({k: v.resample("ME").last() for k, v in navs.items()}).dropna()
    r = m.pct_change().dropna().tail(MAX_MONTHS)
    if len(r) < MIN_MONTHS:
        raise ValueError(f"The chosen funds share only {len(r)} months of history; at least {MIN_MONTHS} are needed.")
    return r


def equity_growth(returns: pd.DataFrame, weights: dict[str, float], months: int, paths: int = PATHS, seed: int = 7) -> np.ndarray:
    """Growth of ₹1 in the weighted funds for each path, at every month-end: shape (paths, months)."""
    rng = np.random.default_rng(seed)
    w = np.array([weights[c] for c in returns.columns])
    port = returns.to_numpy() @ (w / w.sum())                        # the mix's monthly return, rebalanced monthly
    n = len(port)
    blocks = -(-months // BLOCK)
    starts = rng.integers(0, n - BLOCK + 1, size=(paths, blocks)) if n >= BLOCK else np.zeros((paths, blocks), int)
    idx = (starts[:, :, None] + np.arange(BLOCK)[None, None, :]).reshape(paths, -1)[:, :months] % n
    return np.cumprod(1 + port[idx], axis=1)


def equity_tax(invested: float, value: np.ndarray, years: float) -> np.ndarray:
    gain = np.maximum(value - invested, 0)
    cess = 1 + assistant.TAX["cess"]
    if years > 1:
        return np.maximum(gain - assistant.TAX["equity_exempt"], 0) * assistant.TAX["equity_long"] * cess
    return gain * assistant.TAX["equity_short"] * cess


def fixed_rate(part: dict) -> float:
    """A fixed part's yearly growth after tax, from what it pays over its own term."""
    term = part.get("years") or 1
    total = part["amount"] + (part.get("after_tax_interest") or 0)
    return (total / part["amount"]) ** (1 / term) - 1 if part["amount"] > 0 else 0.0


def run(fixed_parts: list[dict], equity: float, returns: pd.DataFrame | None, weights: dict[str, float] | None, years: float,
        paths: int = PATHS) -> dict:
    """The plan's after-tax value at the end of each year: {'years': [...], 'p10', 'p50', 'p90' (lists), 'final': {...}}."""
    months = max(1, int(round(years * 12)))
    marks = sorted({min(months, 12 * k) for k in range(1, int(np.ceil(years)) + 1)})
    fixed_at = {m: sum(p["amount"] * (1 + fixed_rate(p)) ** (m / 12) for p in fixed_parts) for m in marks}
    if equity > 0 and returns is not None:
        growth = equity_growth(returns, weights, months, paths)
    else:
        growth = np.ones((paths, months))
    out = {"years": [], "p10": [], "p50": [], "p90": []}
    for m in marks:
        value = equity * growth[:, m - 1]
        total = fixed_at[m] + value - equity_tax(equity, value, m / 12)
        p10, p50, p90 = np.percentile(total, [10, 50, 90])
        out["years"].append(round(m / 12, 2))
        out["p10"].append(float(p10)); out["p50"].append(float(p50)); out["p90"].append(float(p90))
    put_in = sum(p["amount"] for p in fixed_parts) + equity
    final_value = fixed_at[marks[-1]] + equity * growth[:, -1] - equity_tax(equity, equity * growth[:, -1], years)
    worst_dip = float(np.percentile((growth / np.maximum.accumulate(growth, axis=1)).min(axis=1) - 1, 10)) if equity > 0 else 0.0
    safe_year = next((y for y, lo in zip(out["years"], out["p10"]) if lo >= put_in), None)
    out["final"] = {"put_in": put_in, "p10": out["p10"][-1], "p50": out["p50"][-1], "p90": out["p90"][-1],
                    "loss_chance": float((final_value < put_in).mean()), "safe_year": safe_year,
                    "equity_dip": worst_dip,                            # the equity part's fall from its high along the way, bad case
                    "yearly_p50": (out["p50"][-1] / put_in) ** (1 / years) - 1 if put_in > 0 else 0.0}
    return out
