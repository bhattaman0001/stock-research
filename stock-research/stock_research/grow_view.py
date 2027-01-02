"""Door 3's page, "Grow long-term": today's momentum picks for your money, why each is there, the next swap, the saved
10-year verdict and your paper momentum portfolio (Plan 22). Display only: never changes the paper book, never places orders."""

import pandas as pd
import streamlit as st

from stock_research import door_grow, tested


@st.cache_data(ttl=3600, show_spinner=False)
def _universe() -> dict:
    """The Nifty 200's saved prices, read once an hour (no download)."""
    return tested._saved_universe()


def _pct(x) -> str:
    return "—" if x is None else f"{x:+.1%}"


def _paper(frames: dict) -> None:
    from stock_research import market_data
    try:
        n = market_data.load_prices("^NSEI")
        status = tested.momentum_status(frames, n.set_axis(pd.to_datetime(n.index))["close"])
    except Exception:
        status = {}
    if not status:
        return
    st.markdown("#### Your paper momentum portfolio")
    st.caption(f"Started {status['started']} · {len(status['holdings'])} shares · value ₹{status['value']:,.0f} · "
               f"{_pct(status['ret'])} (Nifty {_pct(status.get('nifty_ret'))}) · next rebalance {status['next_rebalance']}")


def _mentor(out: dict, verdict: str, capital: float) -> None:
    about = f"{out['asof']}|{capital:.0f}"               # an answer belongs to one amount and one price day
    if (st.session_state.get("door3_turn") or {}).get("about", about) != about:
        del st.session_state["door3_turn"]
    if st.button("Ask the mentor", icon=":material/psychology:", key="door3_ask"):
        st.session_state["door3_turn"] = {"id": 0, "kind": "door3", "about": about, "question":
                                          "Explain these momentum picks in plain words: how momentum works, why these shares, and what to expect."}
    if t := st.session_state.get("door3_turn"):
        from stock_research import app
        notes = [verdict, f"Next swap {out['next_swap']}; scores use prices to {out['cutoff']}.",
                 (f"{out['n']} shares, ₹{out.get('used', 0):,.0f} used." if out.get("planner")
                  else f"{out['n']} shares, ₹{out['per_share']:,.0f} each.")] + ([out["note"]] if out.get("note") else []) + [
                    f"Rank {r['rank']}: {r['symbol']}, 6-month {_pct(r['ret6'])}, 12-month {_pct(r['ret12'])}, "
                    f"price ₹{r['price']:,.2f}, buy {r['qty']}" for r in out["rows"]]
        app._question_answer(t, app.chosen_model(),
                             {"symbol": None, "name": "Momentum picks", "sector": "", "kind": "stock", "notes": notes})


def page_grow() -> None:
    st.title("Grow long-term", icon=":material/trending_up:")
    verdict = door_grow.verdict_line()
    st.info(verdict, icon=":material/fact_check:")
    capital = st.number_input("Money to invest (₹)", min_value=10, step=100, value=100_000, key="door3_capital")
    frames = _universe()
    out = door_grow.picks(float(capital), frames)
    st.caption(f"If the swap were today (prices to {out['asof']}) · next swap {out['next_swap']} (scores use prices to "
               f"{out['cutoff']}). " + ("Whole shares, money as even as your amount allows, held until the next swap."
                                         if out.get("planner") else "Equal money in each share, held until the next swap."))
    if out["rows"]:
        st.dataframe(pd.DataFrame([{"Rank": r["rank"], "Share": r["symbol"], "6-month": r["ret6"], "12-month": r["ret12"],
                                    "Price": r["price"], "Shares": r["qty"], "Amount": r["amount"]} for r in out["rows"]]),
                     hide_index=True, width="stretch", placeholder="",
                     column_config={"6-month": st.column_config.NumberColumn(format="percent"),
                                    "12-month": st.column_config.NumberColumn(format="percent"),
                                    "Price": st.column_config.NumberColumn(format="₹%.2f"),
                                    "Amount": st.column_config.NumberColumn(format="₹%.0f")})
    if out["note"]:
        st.warning(out["note"], icon=":material/info:")
    _mentor(out, verdict, float(capital))
    _paper(frames)
    st.caption("A display of today's momentum list, not an instruction. The app never places orders. This is research, not "
               "advice: I am not a licensed advisor.")
