"""The report for funds, ETFs, REITs/InvITs, bonds and schemes."""
from streamlit.testing.v1 import AppTest

from stock_research import report


def _draw(script: str):
    return AppTest.from_string(script, default_timeout=30).run()


def test_any_list_of_sections_draws_with_no_drop_downs():
    at = _draw("from stock_research import report_view\n"
               "secs = [{'key': 'call', 'heading': 'Invest', 'mark': '', 'colour': 'green', 'lines': ['Hold 3+ years.'], 'tables': [], 'chart': None, 'note': None},\n"
               "        {'key': 'x', 'heading': 'Returns', 'mark': '✅', 'lines': ['Up'], 'tables': [{'title': 'T', 'rows': [{'a': 1}], 'alt': 'A table'}], 'chart': None, 'note': 'n'}]\n"
               "report_view.render_sections(secs, 'k')")
    text = " ".join(m.value for m in at.markdown)
    assert not at.exception and not at.expander and ":green[Invest]" in text and "✅ Returns" in text and len(at.table) == 1
