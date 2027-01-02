"""The More page: every tool that isn't one of the three doors, unchanged, one section at a time (Plan 23). The windows that
reopen themselves after a rerun (a scan, an IPO build, today's swing setups) come back here, in their own section."""

import streamlit as st

from stock_research.sidebar_tools import (_discover_dialog, _holdings_dialog, _ipo_dialog, _my_journal, _my_money,  # noqa: F401
                                          _practice_dialog, _reading_tool, _swing_dialog, _track_record)

SECTIONS = ("Your money", "Find investments", "Research lab")
REOPEN_SECTION = {"reopen_discover": "Find investments", "reopen_ipos": "Find investments", "reopen_swing": "Research lab",
                  "reopen_practice": "Research lab"}


def _reopen(flag: str) -> bool:
    return bool(st.session_state.pop(flag, False))


def page_more() -> None:
    st.title("More", icon=":material/more_horiz:")
    for flag, section in REOPEN_SECTION.items():         # a window reopening after a rerun lands on its own section
        if st.session_state.get(flag):
            st.session_state["more_section"] = section
    section = st.segmented_control("Section", list(SECTIONS), default="Your money", key="more_section",
                                   label_visibility="collapsed") or "Your money"
    if section == "Your money":
        if st.button("My holdings", icon=":material/account_balance_wallet:", key="open_holdings"):
            _holdings_dialog()
        _my_money()
        _my_journal()
        _track_record()
    elif section == "Find investments":
        if st.button("Find investments", icon=":material/travel_explore:", key="open_discover",
                     help="Every investment type in one window: Nifty shares, A to AAA bonds, mutual funds, ETFs, REITs and "
                          "InvITs, and government schemes") or _reopen("reopen_discover"):
            _discover_dialog()
        if st.button("IPOs: apply or skip?", icon=":material/rocket_launch:", key="open_ipos") or _reopen("reopen_ipos"):
            _ipo_dialog()
        _reading_tool()
    else:
        st.caption("Every test and its tables, including the strategies that failed. Practice plans and paper trades run here "
                   "as before.")
        if st.button("Practice: plan a trade", icon=":material/event_available:", key="open_practice",
                     help="Each morning: 3 intraday and 3 swing shares with every strategy's plan, paper-traded by the app, "
                          "scored over 20-30 days") or _reopen("reopen_practice"):
            _practice_dialog()
        if st.button("Swing setups and paper trading", icon=":material/swap_vert:", key="open_swing",
                     help="Today's famous swing setups among Nifty 500 leaders with the full trade plan, each strategy's "
                          "10-year record, and paper trades settled after each close") or _reopen("reopen_swing"):
            _swing_dialog()
    st.caption("Research and paper practice only: the app never places orders. This is research, not advice: I am not a "
               "licensed advisor.")
