"""The Nifty 200 of any past date: today's list with NSE's announced changes undone backwards (reference/nifty200_changes.csv,
from NSE Indices press releases). Renamed shares are read under their current symbol."""

from datetime import date
from pathlib import Path

import pandas as pd

REF = Path(__file__).parent / "reference"
SIZE = (195, 205)


def changes() -> pd.DataFrame:
    return pd.read_csv(REF / "nifty200_changes.csv", dtype=str)


def renames() -> dict[str, str]:
    """Old symbol -> current symbol (chains followed to the end)."""
    df = pd.read_csv(REF / "renames.csv", dtype=str)
    m = dict(zip(df["old"], df["new"]))
    return {k: _follow(k, m) for k in m}


def _follow(s: str, m: dict) -> str:
    seen = set()
    while s in m and s not in seen:
        seen.add(s)
        s = m[s]
    return s


def members_on(day: date, today: set[str], ch: pd.DataFrame | None = None, ren: dict | None = None) -> set[str]:
    """The members on `day`: start from today's list and undo, newest first, every change effective after `day`."""
    ch = changes() if ch is None else ch
    ren = renames() if ren is None else ren
    out = set(today)
    later = ch[pd.to_datetime(ch["date"]).dt.date > day].sort_values("date", ascending=False)      # the same sort as before
    for sym, action in zip(later["symbol"], later["action"]):                  # plain loop: iterrows was most of the time
        sym = ren.get(sym, sym)
        (out.discard if action == "add" else out.add)(sym)
    return out


def check(today: set[str], dates: list[date], ch: pd.DataFrame | None = None, ren: dict | None = None,
          size: tuple = SIZE) -> list[dict]:
    """Problems in the rebuilt lists: a size outside `size` on any of `dates`, or a change the lists contradict (a removed share
    still a member right after its removal, or an added one missing right after its addition)."""
    ch = changes() if ch is None else ch
    ren = renames() if ren is None else ren
    memo: dict = {}

    def on(d):                                          # the same day always gives the same list within one check
        if d not in memo:
            memo[d] = members_on(d, today, ch, ren)
        return memo[d]
    out = []
    for d in dates:
        n = len(on(d))
        if not size[0] <= n <= size[1]:
            out.append({"date": d.isoformat(), "size": n, "problem": f"size {n}"})
    for _, r in ch.iterrows():
        d = pd.Timestamp(r["date"]).date()
        sym = ren.get(r["symbol"], r["symbol"])
        after = on(d)          # rebuilt from today, so only the state after a change can disagree
        if r["action"] == "remove" and sym in after:
            out.append({"date": d.isoformat(), "size": None, "problem": f"{sym} removed but still a member afterwards"})
        if r["action"] == "add" and sym not in after:
            out.append({"date": d.isoformat(), "size": None, "problem": f"{sym} added but not a member afterwards"})
    return out
