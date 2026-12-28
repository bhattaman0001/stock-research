"""Drawing the share report: each section a bold heading with its mark, short lines, then a table or one small chart.
No drop-downs: the whole report is on the page. What to say comes from report.py."""

import pandas as pd
import streamlit as st

from stock_research import report


def _heading(sec: dict) -> None:
    mark = f"{sec['mark']} " if sec["mark"] else ""
    text = f":{sec['colour']}[{sec['heading']}]" if sec.get("colour") else sec["heading"]     # the call keeps its colour
    st.markdown(f"#### {mark}{text}")


def _lines(sec: dict) -> None:
    for line in sec["lines"]:
        st.markdown(line)


def _tables(sec: dict) -> None:
    for t in sec["tables"]:
        if not t["rows"]:
            continue
        st.markdown(f"**{t['title']}**")
        st.table(pd.DataFrame(t["rows"]), hide_index=True, border="horizontal", width="stretch", alt=t["alt"])
        if t.get("caption"):
            st.caption(t["caption"])


def _chart(sec: dict) -> None:
    c = sec.get("chart")
    if not c:
        return
    data = pd.DataFrame(c["rows"])
    st.echarts_chart(
        {"title": {"text": c["title"], "textStyle": {"fontSize": 13, "fontWeight": 500}},
         "dataset": {"source": data},
         "tooltip": {"trigger": "axis", "valueFormatter": "%.1f"},
         "legend": {"bottom": 0},
         "grid": {"left": 40, "right": 16, "top": 40, "bottom": 40},
         "xAxis": {"type": "category"},
         "yAxis": {"type": "value", "scale": True, "axisLabel": {"formatter": "{value}%"}},
         "series": [{"type": "line", "name": "FII", "encode": {"x": "Quarter", "y": "FII"}, "showSymbol": True},
                    {"type": "line", "name": "DII", "encode": {"x": "Quarter", "y": "DII"}, "showSymbol": True}]},
        height=240, alt=c["alt"])


def _draw(sec: dict) -> None:
    _heading(sec)
    _lines(sec)
    if sec.get("ruler"):
        st.code(sec["ruler"], language=None, wrap_lines=True)
    _tables(sec)
    _chart(sec)
    if sec.get("note"):
        st.caption(sec["note"])


def _reading_section(card: dict) -> None:
    """The news-and-filings section; while the model is reading, it checks back every few seconds and fills in when done."""
    from stock_research import reading

    @st.fragment(run_every=5 if card.get("reading_running") else None)
    def _live() -> None:
        c = card
        if card.get("reading_running"):
            status = reading.status()
            c = {**card, "reading": reading.latest(card["symbol"]), "reading_running": status.get("current") == card["symbol"]}
        sec = next((s for s in report.sections(c) if s["key"] == "reading"), None)
        if sec:
            _draw(sec)
    _live()


def render_report(card: dict, key: str) -> None:
    """The whole report for a company share, top to bottom, with a divider between sections."""
    from stock_research import verdict
    from stock_research.card_view import _call_box, _note_decision
    for sec in report.sections(card):
        if sec["key"] == "reading":
            _reading_section(card)
        else:
            _draw(sec)
        st.divider()
    act = verdict.action((card.get("short") or {}).get("call"), card["verdict"]["call"])["action"]
    _note_decision("share", card["symbol"], card["name"], (card.get("facts") or {}).get("close"), act, card["verdict"].get("hold", ""), key=f"r{key}")
    st.markdown("#### Why: the three calls")
    if card.get("three"):
        _call_box("Up to 3 months (weaker)", ":material/hourglass_bottom:", card["three"])
    if card.get("short"):
        _call_box("Up to 6 months", ":material/timer:", card["short"])
    _call_box("Long run", ":material/forest:", card["verdict"])
