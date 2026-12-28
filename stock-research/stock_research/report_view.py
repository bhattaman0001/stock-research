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
         "tooltip": {"trigger": "axis"},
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


def reading_state(card: dict) -> tuple[dict, bool]:
    """(the card with the latest saved reading, whether this share is being read right now), from the reading job itself,
    not from the card saved when the share was opened."""
    from stock_research import reading
    try:
        running = reading.status().get("current") == card["symbol"]
        return {**card, "reading": reading.latest(card["symbol"]) or card.get("reading"), "reading_running": running}, running
    except Exception:
        return card, False


def _reading_section(card: dict) -> None:
    """The news-and-filings section; while this share is being read it checks back every few seconds, and when the reading
    finishes it reloads the page once so it stops checking."""
    live, running = reading_state(card)

    @st.fragment(run_every=5 if running else None)
    def _live() -> None:
        now, still = reading_state(card)
        if running and not still:
            st.rerun(scope="app")
        sec = next((s for s in report.sections(now) if s["key"] == "reading"), None)
        if sec:
            _draw(sec)
    _live()


def render_sections(secs: list[dict], key: str, reading_card: dict | None = None) -> None:
    """Any report's sections, top to bottom, with a divider between them. A share's reading section checks back while it runs."""
    for sec in secs:
        if sec["key"] == "reading" and reading_card is not None:
            _reading_section(reading_card)
        else:
            _draw(sec)
        st.divider()


def render_report(card: dict, key: str) -> None:
    """The whole report for a company share, top to bottom, with a divider between sections."""
    from stock_research import verdict
    from stock_research.card_view import _call_box, _note_decision
    render_sections(report.sections(card), key, reading_card=card)
    act = verdict.action((card.get("short") or {}).get("call"), card["verdict"]["call"])["action"]
    _note_decision("share", card["symbol"], card["name"], (card.get("facts") or {}).get("close"), act, card["verdict"].get("hold", ""), key=f"r{key}")
    st.markdown("#### Why: the three calls")
    if card.get("three"):
        _call_box("Up to 3 months (weaker)", ":material/hourglass_bottom:", card["three"])
    if card.get("short"):
        _call_box("Up to 6 months", ":material/timer:", card["short"])
    _call_box("Long run", ":material/forest:", card["verdict"])
