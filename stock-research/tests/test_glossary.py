import pytest

from stock_research import assistant as g


# ---- readable periods ----
@pytest.mark.parametrize("basis, computed, expected", [
    ("FY2026-03-31", "", "Year ended Mar 2026"),
    ("latest snapshot", "2026-12-13", "As of 13 Dec 2026"),
    ("latest snapshot", "", "Latest data"),
    ("2023-03-31 to 2026-03-31", "", "Mar 2023 to Mar 2026 (3 years)"),
    ("2024-03-31 to 2026-03-31", "", "Mar 2024 to Mar 2026 (2 years)"),
    ("last 252 trading days", "", "Past year"),
    ("latest vs median", "", "Now against its usual level"),
    ("4 fiscal year-ends", "", "Typical of the last 4 years"),
    ("13 quarterly payouts to 2026-11-06", "", "Last 13 quarterly payouts (to Nov 2026)"),
    ("2026-09-30", "", "As of 30 Sep 2026"),
    ("something new", "", "something new"),
])
def test_friendly_period(basis, computed, expected):
    assert g.friendly_period(basis, computed) == expected


def test_snapshot_is_never_shown_with_the_internal_label():
    assert "snapshot" not in g.friendly_period("latest snapshot", "2026-12-13").lower()


# ---- formatted values ----
@pytest.mark.parametrize("value, kind, expected", [
    (0.316, "pct", "31.6%"), (0.98, "x", "0.98x"), (21.172, "num", "21.17"), (2.0505e11, "cr", "₹20,505 crore"),
    (172.0, "rs", "₹172"), (4.5, "yrs", "4.5 years"), (13.0, "int", "13"), (0.0346, "pts", "+3.5 points"), (-0.059, "pct", "-5.9%"),
])
def test_format_value(value, kind, expected):
    assert g.format_value(value, kind) == expected


# ---- the glossary covers every metric the system can store ----
STORED = """debt_equity distribution_growth_1y distribution_payout_of_ocf distribution_quarters_on_record distribution_ttm_per_unit distribution_yield
eps_cagr_3y eps_cagr_all equity_to_assets ev_ebitda fcf_conversion fcf_distribution_coverage free_cash_flow history_years institutional_holding
interest_coverage interest_coverage_ebitda loan_cagr_all max_drawdown_1y nav_per_unit net_debt_to_assets net_debt_to_ebitda nii_cagr_all
nii_to_assets operating_cash_flow operating_margin operating_margin_change_2y pb pe pe_median_history pe_vs_own_history price_vs_nav
profit_cagr_3y profit_cagr_all promoter_holding re_leasing_spread reit_ltv reit_occupancy roa roce roe sales_cagr_3y sales_cagr_all
trading_occupancy volatility_1y wale_years worst_qoq_cut worst_yoy_change promoter_pledge gross_npa net_npa capital_adequacy
sales_cagr_5y sales_cagr_10y profit_cagr_5y profit_cagr_10y eps_cagr_5y eps_cagr_10y""".split()


def test_every_metric_has_a_group_a_format_and_a_real_explanation():
    for name in STORED:
        assert name in g.METRICS, name
        group, label, kind, why = g.METRICS[name]
        assert group.strip() and kind in g._UNITS and len(label) > 3 and len(why) > 30, name


def test_explanations_use_everyday_examples_not_jargon_alone():
    everyday = ("tea stall", "shop", "flat", "mall", "FD", "fixed deposit", "taxi", "house", "family", "rent", "cricketer", "bus",
                "tenant", "₹", "roller coaster", "landlord", "Regulators")
    for name, (_, _, _, why) in g.METRICS.items():
        assert any(w in why for w in everyday), name


# ---- the table ----
