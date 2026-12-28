"""What happened before: every past stretch of a holding period in the share's own price history, as a range.

For each length (3 months, 6 months, 1 year, 3 years) it looks at the return from every trading day to the same day that many
trading days later: the 1-in-10 worst, the middle and the 1-in-10 best, and how often it ended in a loss. Stretches overlap, so
the count of stretches overstates how much independent evidence there is. Shown, never used in a call.
"""

import pandas as pd

HORIZONS = {"3 months": 63, "6 months": 126, "1 year": 252, "3 years": 756}
MIN_WINDOWS = 60
RANGE_HELP = ("Every past stretch of this length in the share's own history, so stretches overlap. "
              "What happened before, not a forecast.")


def holding_range(close: pd.Series) -> list[dict]:
    """[{'horizon', 'worst_10', 'middle', 'best_10', 'loss_share', 'windows'}] for each length with at least 60 stretches."""
    close = close.dropna() if close is not None else pd.Series(dtype=float)
    out = []
    for name, n in HORIZONS.items():
        ret = (close.shift(-n) / close - 1).dropna()
        if len(ret) < MIN_WINDOWS:
            continue
        out.append({"horizon": name, "worst_10": float(ret.quantile(0.10)), "middle": float(ret.quantile(0.50)),
                    "best_10": float(ret.quantile(0.90)), "loss_share": float((ret < 0).mean()), "windows": int(len(ret))})
    return out
