"""Tune: test other values of the decision panel's numbers (portfolio.RULES) on past prices, and keep a change only if it also works on
shares it was not tuned on.

How it works:
  - Shares: Nifty 100 members with 6+ years of prices, split in two by turns (1st, 3rd, 5th... to train; 2nd, 4th... to test).
  - Every 15th trading day of the last 5 years, each share's snapshot is worked out once (only prices up to that day).
  - For each combination of RULES values, the decision panel is run on all those days, and scored per time frame:
      edge  = how much more often the price was higher after a buy call than on any day
      avoid = how much less often it was higher after an avoid call than on any day
    The score is the average of both over 3 months and 1 year (the time frames this app is for), counting only time frames with at
    least 30 buy calls.
  - The best combination on the training shares is then scored on the test shares. It replaces the current values only if it beats
    them there by at least 1 point; otherwise the current values stay (a win on the training shares alone is likely luck).

Run: python -m stock_research.tune      (a few minutes; writes data/tune_report.json)
"""

import itertools
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from stock_research import config, market_data, portfolio, technicals

GRID = {"rsi_hot": [65, 70, 75, 80], "near_atr": [0.5, 1.0, 1.5], "momentum": [0.5, 1.0]}
STEP, YEARS, MIN_CALLS, MIN_GAIN = 15, 5, 30, 0.01
HORIZONS = {"medium": 63, "long": 252}
REPORT = config.DATA_DIR / "tune_report.json"


def samples(symbol: str) -> list[dict]:
    """For one share: every STEP-th trading day of the last YEARS years, the snapshot then and the returns that followed."""
    df = market_data.load_prices(symbol)
    if len(df) < 252 * (YEARS + 1):
        return []
    close = df["close"].to_numpy()
    out = []
    for t in range(len(df) - 252 * YEARS, len(df) - HORIZONS["medium"], STEP):
        past = df.iloc[: t + 1]
        try:
            snap = technicals.snapshot(past.tail(400))
        except Exception:
            continue
        if not snap.get("atr14"):
            continue
        out.append({"card": {"symbol": symbol, "snap": snap, "facts": {}, "quality": None, "flags": []}, "past": past,
                    "ret": {h: (close[t + d] / close[t] - 1) if t + d < len(df) else None for h, d in HORIZONS.items()}})
    return out


def score(data: list[dict], rules: dict) -> dict:
    """Run the panel with these RULES on every sample; edge and avoid gap per time frame, and the overall score."""
    saved = dict(portfolio.RULES)
    portfolio.RULES.update(rules)
    try:
        calls = {h: [] for h in HORIZONS}
        for s in data:
            setup = portfolio.share_setup(s["card"], df=s["past"])
            for h in HORIZONS:
                if s["ret"][h] is not None:
                    calls[h].append((setup["horizons"][h]["level"], s["ret"][h]))
    finally:
        portfolio.RULES.clear()
        portfolio.RULES.update(saved)
    per, parts = {}, []
    for h, rows in calls.items():
        lv, ret = np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
        up = ret > 0
        buy, avoid = lv >= 1, lv <= -1
        base = up.mean() if len(up) else 0.0
        edge = up[buy].mean() - base if buy.sum() >= MIN_CALLS else None
        gap = base - up[avoid].mean() if avoid.sum() >= MIN_CALLS else None
        per[h] = {"buy_calls": int(buy.sum()), "avoid_calls": int(avoid.sum()), "edge": edge, "avoid_gap": gap, "base": float(base)}
        parts += [x for x in (edge, gap) if x is not None]
    return {"per": per, "score": float(np.mean(parts)) if parts else None}


def run(symbols: list[str] | None = None, workers: int = 6, log=print) -> dict:
    if symbols is None:
        from stock_research import scanner
        symbols = [m["symbol"] for m in scanner.members("nifty100")]
    symbols = sorted(symbols)
    log(f"Preparing {len(symbols)} shares…")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        prepared = dict(zip(symbols, pool.map(samples, symbols)))
    usable = [s for s in symbols if prepared[s]]
    train = [x for s in usable[0::2] for x in prepared[s]]
    test = [x for s in usable[1::2] for x in prepared[s]]
    log(f"{len(usable)} shares with {YEARS + 1}+ years of prices: {len(train)} training days, {len(test)} test days.")
    current = {k: portfolio.RULES[k] for k in GRID}
    results = []
    combos = [dict(zip(GRID, vals)) for vals in itertools.product(*GRID.values())]
    for n, combo in enumerate(combos, 1):
        r = score(train, combo)
        results.append({"rules": combo, "train": r})
        log(f"{n}/{len(combos)} {combo} train score {r['score'] if r['score'] is None else round(r['score'], 4)}")
    best = max((r for r in results if r["train"]["score"] is not None), key=lambda r: r["train"]["score"])
    best_test, now_test = score(test, best["rules"]), score(test, current)
    now_train = next((r["train"] for r in results if r["rules"] == current), None) or score(train, current)   # current may be off the grid
    adopt = (best["rules"] != current and best_test["score"] is not None and now_test["score"] is not None
             and best_test["score"] >= now_test["score"] + MIN_GAIN)
    report = {"shares": len(usable), "train_days": len(train), "test_days": len(test), "current": current, "best": best["rules"],
              "current_train": now_train, "best_train": best["train"], "current_test": now_test, "best_test": best_test, "adopt": adopt,
              "all": [{"rules": r["rules"], "train_score": r["train"]["score"]} for r in results]}
    REPORT.write_text(json.dumps(report, indent=1, default=float))
    return report


if __name__ == "__main__":
    rep = run()
    f = lambda x: "n/a" if x is None else f"{x:+.1%}"
    print(f"\nCurrent {rep['current']}: train {f(rep['current_train']['score'])}, test {f(rep['current_test']['score'])}")
    print(f"Best    {rep['best']}: train {f(rep['best_train']['score'])}, test {f(rep['best_test']['score'])}")
    print("Adopt the best values." if rep["adopt"] else "Keep the current values: the best on training shares did not win clearly on the test shares.")
    sys.exit(0)
