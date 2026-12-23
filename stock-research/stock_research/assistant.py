"""Assistant: glossary and plain words, Python's investment knowledge (types, tax, costs), and the fact-sheet chat.

Parts (each section below keeps its own notes):
  glossary: Plain-language glossary for the fundamentals table: friendly names, formatted values, an everyday example for each metric,
  plain: Everyday wording for the one-screen helper: no jargon, short sentences, a rupee example where it helps.
  knowledge: Everything the model needs to compare and judge, decided by Python: the map of investment types, tax rules, costs and who each one suits.
  chat: Chat with the local model about the project and its stocks.
"""

import json
import re
from datetime import date
from typing import TypedDict

from stock_research import config, fixed_income, llm, research, storage, technicals


# ====================================================================================================
# glossary
# Plain-language glossary for the fundamentals table: friendly names, formatted values, an everyday example for each metric,
# and readable periods ("Year ended Mar 2026") instead of internal labels.
# ====================================================================================================

# metric: (group, friendly name, how to format the value, plain explanation with an everyday example)
METRICS: dict[str, tuple[str, str, str, str]] = {
    # ---- profitability
    "roe": ("Profitability", "Return on equity", "pct",
            "Profit earned on the owners' own money. Put ₹100 into a tea stall that earns ₹20 a year and your return is 20%. Compare it with a bank FD (around 7%)."),
    "roce": ("Profitability", "Return on all capital used", "pct",
             "Profit earned on ALL the money in the business, owned and borrowed. A shop built with ₹50 of savings and a ₹50 loan that earns ₹15 a year returns 15%."),
    "roa": ("Profitability", "Return on assets", "pct",
            "Profit for every ₹100 of everything the bank owns. Earning ₹1.30 on each ₹100 of assets is 1.3%; above about 1% is considered good for a bank."),
    "operating_margin": ("Profitability", "Profit margin on sales", "pct",
                         "Out of every ₹100 of sales, how much is left after running costs. A tea stall selling ₹100 of tea and spending ₹60 on milk, rent and wages keeps 40%."),
    "operating_margin_change_2y": ("Profitability", "Margin change over 2 years", "pts",
                                   "Is the tea stall keeping more or less of each ₹100 than two years ago? Keeping ₹42 then and ₹38 now is a fall of 4 points: costs may be rising or prices under pressure."),
    # ---- debt and safety
    "debt_equity": ("Debt and safety", "Debt for every ₹1 of owner money", "num",
                    "Like a house bought with ₹50 lakh of your own money and a ₹25 lakh loan: 0.5. Above 1 means more is borrowed than owned."),
    "interest_coverage": ("Debt and safety", "Times profit covers loan interest", "x",
                          "If you earn ₹90,000 a month before interest and your loan interest is ₹30,000, you cover it 3 times. Below 3x is thin."),
    "interest_coverage_ebitda": ("Debt and safety", "Times operating cash earnings cover interest", "x",
                                 "Rent received (₹4 lakh a month) compared with the interest on the building's loan (₹1 lakh): covered 4 times. Higher is safer."),
    "net_debt_to_assets": ("Debt and safety", "Debt as a share of what it owns", "pct",
                           "A flat worth ₹1 crore with ₹30 lakh still owed, after setting aside cash, is 30%. Lower is safer."),
    "net_debt_to_ebitda": ("Debt and safety", "Years of earnings to repay the debt", "yrs",
                           "Owing ₹30 lakh while earning ₹10 lakh a year from operations means about 3 years to clear it. Under roughly 4 is comfortable for most businesses."),
    "reit_ltv": ("Debt and safety", "Loan as a share of property value", "pct",
                 "As the REIT itself reports it: a ₹1 crore flat with an ₹18 lakh loan is 18%. Lower means a bigger cushion if property prices fall."),
    "equity_to_assets": ("Debt and safety", "Bank's own cushion", "pct",
                         "₹15 of the bank's own money behind every ₹100 of assets means losses up to about 15% of assets fall on the owners before depositors."),
    # ---- growth
    "sales_cagr_3y": ("Growth", "Sales growth per year (3 years)", "pct",
                      "A shop that sold ₹10 lakh three years ago and ₹14.6 lakh now grew about 13% a year."),
    "sales_cagr_5y": ("Growth", "Sales growth per year (5 years)", "pct",
                      "The same idea over five years: a shop that sold ₹10 lakh five years ago and ₹16 lakh now grew about 10% a year. Harder to fluke than one good year."),
    "sales_cagr_10y": ("Growth", "Sales growth per year (10 years)", "pct",
                       "Over a decade: a shop whose sales went from ₹10 lakh to ₹26 lakh in ten years grew about 10% a year, through good and bad times."),
    "sales_cagr_all": ("Growth", "Sales growth per year", "pct",
                       "Average yearly growth in sales over the years of data available. ₹10 lakh growing to ₹14.6 lakh in 3 years is about 13% a year."),
    "profit_cagr_3y": ("Growth", "Profit growth per year (3 years)", "pct",
                       "If the stall's yearly profit went from ₹2 lakh to ₹3 lakh over four years, that is about 11% a year."),
    "profit_cagr_5y": ("Growth", "Profit growth per year (5 years)", "pct", "A tea stall whose yearly profit rose from ₹2 lakh to ₹3.2 lakh in five years grew about 10% a year. Five years avoids judging by one lucky season."),
    "profit_cagr_10y": ("Growth", "Profit growth per year (10 years)", "pct", "A stall's profit going from ₹2 lakh to ₹5.2 lakh over ten years is about 10% a year: a long record through good and bad seasons."),
    "profit_cagr_all": ("Growth", "Profit growth per year", "pct",
                        "Average yearly growth in profit over the years of data available: a stall's profit going from ₹2 lakh to ₹3 lakh in four years is about 11% a year. Negative means profits shrank."),
    "eps_cagr_3y": ("Growth", "Profit per share growth per year (3 years)", "pct",
                    "Your slice of the profit. ₹100 profit over 10 shares is ₹10 each; ₹150 over the same 10 shares is ₹15 each. New shares issued shrink your slice."),
    "eps_cagr_5y": ("Growth", "Profit per share growth per year (5 years)", "pct", "Your slice of the profit over five years: if each share's slice grew from ₹10 to ₹16, that is about 10% a year."),
    "eps_cagr_10y": ("Growth", "Profit per share growth per year (10 years)", "pct", "Your slice of the profit over a decade: a slice growing from ₹10 to ₹26 is about 10% a year."),
    "eps_cagr_all": ("Growth", "Profit per share growth per year", "pct",
                     "Growth in profit per share over the data available. It lags profit growth if new shares are issued, as when two companies merge: ₹100 of profit over 10 shares gives ₹10 each, over 20 shares only ₹5 each."),
    "loan_cagr_all": ("Growth", "Loan growth per year", "pct",
                      "How fast the bank's lending is growing: ₹100 crore of loans becoming ₹122 crore in a year is 22%."),
    "nii_cagr_all": ("Growth", "Growth in interest earned beyond interest paid", "pct",
                     "The gap between interest the bank earns on loans and pays on deposits. Earning ₹8 and paying ₹5 leaves ₹3; growing that to ₹3.60 is 20% growth."),
    "history_years": ("Growth", "Years of data behind these figures", "yrs",
                      "Growth figures from only 2 or 3 years can mislead. Think of judging a cricketer from two innings."),
    # ---- cash
    "free_cash_flow": ("Cash", "Spare cash after running costs and equipment", "cr",
                       "A taxi owner's cash after fuel, repairs and the new car's instalment: the money that is really theirs."),
    "operating_cash_flow": ("Cash", "Cash made by the business itself", "cr",
                            "The cash actually in the till from doing business, before any big purchases, not accounting profit."),
    "fcf_conversion": ("Cash", "Spare cash for every ₹1 of profit", "x",
                       "1.0x means each ₹1 of profit turned into ₹1 of spare cash. Well below 1x can mean profit is stuck in unpaid customer bills."),
    # ---- valuation
    "pe": ("Valuation", "Price compared with yearly profit (P/E)", "num",
           "Buying a tea stall for ₹20 lakh that earns ₹2 lakh a year is a P/E of 10: you pay ten years of profit. Higher means pricier, or higher expected growth."),
    "pb": ("Valuation", "Price compared with net assets (P/B)", "num",
           "A shop priced at ₹1.8 lakh whose fittings and stock are worth ₹1 lakh has a P/B of 1.8."),
    "ev_ebitda": ("Valuation", "Whole-business price per ₹1 of operating earnings", "num",
                  "Buying a shop together with its loan for ₹10 lakh when it earns ₹1 lakh a year before interest and tax is 10 times."),
    "pe_median_history": ("Valuation", "Its own usual P/E", "num",
                          "What the company has typically traded at in past years, its own normal. Like a shop that usually sells for about 10 times its yearly profit."),
    "pe_vs_own_history": ("Valuation", "Pricier or cheaper than usual", "pct",
                          "+10% means it costs 10% more than it usually does for each ₹1 of profit; -20% means it is cheaper than usual."),
    # ---- ownership
    "promoter_holding": ("Ownership", "Share held by founders and insiders", "pct",
                         "If the founding family owns 55% of the business, they win and lose alongside you. A bank with no promoter, like HDFC Bank, shows nearly 0."),
    "institutional_holding": ("Ownership", "Share held by big funds", "pct",
                              "Mutual funds, insurers and foreign investors combined: 35% means they hold ₹35 of every ₹100 of the shares. Many professionals holding a stock can be reassuring, though they can also sell together."),
    "promoter_pledge": ("Ownership", "Founders' shares mortgaged for loans", "pct",
                        "Like an owner borrowing against the shop's papers. A high pledge risks forced selling if the share price falls."),
    # ---- REIT payouts
    "distribution_yield": ("Payouts to unit holders", "Yearly payout per ₹100 invested", "pct",
                           "Like rent: a flat bought for ₹100 that pays ₹5.85 a year gives 5.85%. Compare it with a fixed deposit."),
    "distribution_ttm_per_unit": ("Payouts to unit holders", "Paid per unit in the last 12 months", "rs",
                                  "What one unit paid you over the past year, like a year of rent on one share of the building."),
    "distribution_growth_1y": ("Payouts to unit holders", "Payout growth on last year", "pct",
                               "Is the rent cheque rising? +9.7% means the last four payouts total 9.7% more than the four before."),
    "worst_qoq_cut": ("Payouts to unit holders", "Biggest drop between two payouts", "pct",
                      "The largest quarter-to-quarter fall in the last two years, like a tenant paying 9% less for one quarter. Smaller means steadier."),
    "worst_yoy_change": ("Payouts to unit holders", "Weakest payout against a year earlier", "pct",
                         "The poorest payout compared with the same quarter a year before: quarterly rent of ₹2.00 last year and ₹1.91 this year is -4.5%. Negative means that quarter paid less than a year earlier."),
    "distribution_payout_of_ocf": ("Payouts to unit holders", "Share of cash made that is paid out", "pct",
                                   "80% means ₹80 of every ₹100 the buildings generated is handed to unit holders; the rest is kept to run things."),
    "fcf_distribution_coverage": ("Payouts to unit holders", "Spare cash covering the payout", "x",
                                  "1.0x means the payout comes exactly from spare cash. Below 1x means paying out more than is spare, like topping up the family budget from savings."),
    "distribution_quarters_on_record": ("Payouts to unit holders", "Quarterly payouts on record", "int",
                                        "How many quarterly payouts exist in the data, like how many rent cheques have arrived so far. More history means more of a payout habit to judge."),
    # ---- REIT property
    "reit_occupancy": ("Property (REIT)", "Space that is rented out", "pct",
                       "A mall with 97 of its 100 shops let has 97% occupancy."),
    "trading_occupancy": ("Property (REIT)", "Space where tenants are open and trading", "pct",
                          "A little lower than rented space, because some tenants are still fitting out their shops."),
    "nav_per_unit": ("Property (REIT)", "Value of the buildings per unit", "rs",
                     "Net asset value: what the buildings are worth per unit after debt, as set by an independent valuer, for example ₹172 a unit. Like the resale value of your share of the building."),
    "price_vs_nav": ("Property (REIT)", "Market price against that value", "pct",
                     "-6% means you pay ₹94 for ₹100 of building value (a discount). A positive number is a premium."),
    "wale_years": ("Property (REIT)", "Average lease time left", "yrs",
                   "A landlord whose tenants have 4.5 years of agreements left can count on steadier rent."),
    "re_leasing_spread": ("Property (REIT)", "Rent rise when leases are renewed", "pct",
                          "+22% is like re-letting a flat for ₹12,200 that used to rent for ₹10,000."),
    # ---- price swings
    "volatility_1y": ("Price swings", "How bumpy the price has been (past year)", "pct",
                      "Around 14% is a calm bus ride; 30% or more is a roller coaster."),
    "max_drawdown_1y": ("Price swings", "Worst fall from a peak (past year)", "pct",
                        "-8% means that at its worst, ₹100 invested at the top would have become ₹92."),
    # ---- bank health
    "nii_to_assets": ("Bank health", "Interest earned beyond interest paid, per ₹100 of assets", "pct",
                      "Earning ₹2.85 from lending after paying depositors, for every ₹100 the bank owns. Higher means the balance sheet works harder."),
    "gross_npa": ("Bank health", "Loans where borrowers stopped paying", "pct",
                  "1 loan in every 100 gone bad is 1%: if a bank lent ₹100 crore, ₹1 crore not being repaid is 1%. Lower is better."),
    "net_npa": ("Bank health", "Bad loans after setting money aside", "pct",
                "What is left of the bad loans after the bank has set money aside: ₹1 crore of bad loans with ₹0.6 crore already set aside leaves ₹0.4 crore at risk."),
    "capital_adequacy": ("Bank health", "Cushion against losses", "pct",
                         "The bank's own money as a share of its risky loans. Regulators set a minimum; higher means a bigger cushion."),
}

_UNITS = {"pct": lambda v: f"{v * 100:.1f}%", "x": lambda v: f"{v:.2f}x", "num": lambda v: f"{v:.2f}",
          "cr": lambda v: f"₹{v / 1e7:,.0f} crore", "rs": lambda v: f"₹{v:g}", "yrs": lambda v: f"{v:.1f} years",
          "int": lambda v: f"{v:.0f}", "pts": lambda v: f"{v * 100:+.1f} points"}


def format_value(value: float, kind: str) -> str:
    return _UNITS[kind](value)


def _day(s: str) -> str:
    d = date.fromisoformat(s[:10])
    return f"{d.day} {d.strftime('%b %Y')}"


def _month(s: str) -> str:
    return date.fromisoformat(s[:10]).strftime("%b %Y")


def friendly_period(basis: str, computed_at: str = "") -> str:
    """Turn the internal 'basis' label into plain words: 'FY2026-03-31' -> 'Year ended Mar 2026', and 'latest snapshot'
    -> 'As of 13 Dec 2026'."""
    b = (basis or "").strip()
    if m := re.fullmatch(r"FY(\d{4}-\d{2}-\d{2})", b):
        return f"Year ended {_month(m.group(1))}"
    if b == "latest snapshot":
        return f"As of {_day(computed_at)}" if computed_at else "Latest data"
    if m := re.fullmatch(r"(\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})", b):
        years = round((date.fromisoformat(m.group(2)) - date.fromisoformat(m.group(1))).days / 365.25)
        return f"{_month(m.group(1))} to {_month(m.group(2))} ({years} years)"
    if b == "last 252 trading days":
        return "Past year"
    if b == "latest vs median":
        return "Now against its usual level"
    if m := re.fullmatch(r"(\d+) fiscal year-ends", b):
        return f"Typical of the last {m.group(1)} years"
    if m := re.fullmatch(r"(\d+) quarterly payouts to (\d{4}-\d{2}-\d{2})", b):
        return f"Last {m.group(1)} quarterly payouts (to {_month(m.group(2))})"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", b):
        return f"As of {_day(b)}"
    return b


EXPLAINERS = [
    ("Direction (trend)", "Is the price generally going up, down or nowhere? Think of a car on a hill. It compares today's price with its average over the last 50 and 200 trading days."),
    ("Momentum (RSI)", "How fast the price has moved recently. A stock that jumped for days is Hot and often takes a breather; one that fell for days is Cold and often bounces. It says nothing about whether the company is good."),
    ("Business quality", "A health score out of 100 for the company itself: does it make good profits, avoid too much debt, grow, and turn profit into real cash? Banks and REITs get their own versions of the formula."),
    ("Warnings (red flags)", "A short list of specific problems, such as debt above the owners' money, profit shrinking, or a REIT paying out more than it earns in cash. 'None' means no problem was triggered, not that the stock is safe."),
]


# ====================================================================================================
# plain
# Everyday wording for the one-screen helper: no jargon, short sentences, a rupee example where it helps.
# Hover text still comes from glossary.py (each metric already has an everyday example); these are the visible labels.
# ====================================================================================================

GROUPS_plain = {
    "Profitability": "Does it make money?",
    "Debt and safety": "Is it safe?",
    "Growth": "Is it growing?",
    "Cash": "Is there real cash?",
    "Valuation": "Is the price fair?",
    "Ownership": "Who owns it?",
    "Payouts to unit holders": "What does it pay you?",
    "Property (REIT)": "The buildings",
    "Price swings": "How bumpy is the price?",
    "Bank health": "Is the bank sound?",
    "Other": "Other",
}

LABELS = {
    "roe": "Profit made on the owners' money",
    "roce": "Profit made on all money in the business",
    "roa": "Profit made on everything the bank owns",
    "operating_margin": "Profit kept from every ₹100 of sales",
    "operating_margin_change_2y": "Profit kept now, compared with 2 years ago",
    "debt_equity": "Borrowed money for every ₹1 the owners put in",
    "interest_coverage": "How easily profit pays the loan interest",
    "interest_coverage_ebitda": "How easily earnings pay the loan interest",
    "net_debt_to_assets": "Share of what it owns that is still owed",
    "net_debt_to_ebitda": "Years of earnings needed to clear the debt",
    "sales_cagr_3y": "Sales growth each year (last 3 years)",
    "sales_cagr_5y": "Sales growth each year (last 5 years)",
    "sales_cagr_10y": "Sales growth each year (last 10 years)",
    "sales_cagr_all": "Sales growth each year",
    "profit_cagr_3y": "Profit growth each year (last 3 years)",
    "profit_cagr_5y": "Profit growth each year (last 5 years)",
    "profit_cagr_10y": "Profit growth each year (last 10 years)",
    "profit_cagr_all": "Profit growth each year",
    "eps_cagr_3y": "Profit per share, growth each year (last 3 years)",
    "eps_cagr_5y": "Profit per share, growth each year (last 5 years)",
    "eps_cagr_10y": "Profit per share, growth each year (last 10 years)",
    "eps_cagr_all": "Profit per share, growth each year",
    "fcf_conversion": "Real cash left from every ₹1 of profit",
    "pe": "Price you pay for every ₹1 of yearly profit",
    "pb": "Price compared with what the company owns",
    "ev_ebitda": "Price of the whole business per ₹1 it earns",
    "pe_median_history": "What people usually paid for ₹1 of its profit",
    "pe_vs_own_history": "Dearer or cheaper than it usually is",
    "promoter_holding": "Share held by the founders and insiders",
    "institutional_holding": "Share held by big funds",
    "distribution_yield": "Yearly payout for every ₹100 you put in",
    "volatility_1y": "How much the price jumps around (past year)",
    "max_drawdown_1y": "Worst fall from a high point (past year)",
}

FLAGS = {
    "operating margin fell 2+ points in 2 years": "It keeps less profit from each ₹100 of sales than it did two years ago.",
    "debt/equity above 1.0": "It has borrowed more money than the owners put in.",
    "operating cash flow negative": "The business itself is not bringing in cash.",
    "interest coverage below 3x": "Its profit only just covers the interest on its loans.",
    "promoter pledge above 20%": "The founders have borrowed against a large part of their own shares.",
    "profit shrank over the available history": "Its profit has shrunk over the years we have data for.",
    "a quarterly distribution fell more than 10%": "Its payout to unit holders dropped sharply in one quarter.",
    "free cash flow did not fully cover distributions": "It paid out more than the spare cash it made.",
    "net debt above 40% of assets": "A large part of what it owns is still owed to lenders.",
    "EBITDA covers interest less than 2.5x": "Its earnings only just cover the interest on its loans.",
    "occupancy below 90%": "Fewer than 9 in 10 of its spaces are rented out.",
    "gross NPA above 3%": "More than 3 in every 100 loans have stopped being repaid.",
    "capital adequacy below 14%": "The bank has a thinner cushion against losses than most.",
    "return on assets below 0.8%": "The bank earns little on what it owns.",
}


def flag(text: str) -> str:
    return FLAGS.get(text, text[:1].upper() + text[1:] + ".")


def verdict(frac: float | None) -> tuple[str, str]:
    """(word, colour) for a 0-1 bar: how this number compares with what is usually considered weak or good."""
    if frac is None:
        return "", ""
    return ("Strong", "green") if frac >= 0.67 else ("Okay", "orange") if frac >= 0.34 else ("Weak", "red")


TERM_HELP = {
    "trend": "Compares today's price with its average over the last 2 to 3 months and over the last year. Above both means it has been climbing, like a car going uphill.",
    "speed": "How fast the price moved in the last few weeks. A very fast rise often pauses, and a very fast fall often bounces, but neither is certain.",
    "range": "Over the last year the price went as low as one number and as high as another. This shows where today's price sits between them: 0% is the lowest, 100% the highest.",
    "swing": "How much the price usually moves in one day. 3% means about ₹3 up or down on every ₹100.",
    "year": "How much the price changed over the last year. It tells you what happened, not what will happen.",
    "fall": "The biggest drop from a high point to a later low in the past year: how much a holder had to sit through.",
    "health": "A 0 to 100 score built from reported profit, debt, growth and cash. 65 or more is strong, 45 to 65 okay, below 45 weak. A fixed formula, not a verdict.",
    "news": "Judged only from words in the headline, like 'surge' or 'probe', so it can miss the point. Read the headlines yourself.",
    "price_fair": "A price is only 'fair' compared with something. Here it is compared with the last year's prices and, where known, with what people usually paid for each ₹1 of the company's profit.",
    "cost": "Brokerage, government charges and a small allowance for the price moving while you trade, using the Groww cost table. Income tax on any profit is separate.",
    "bad": "Looking at every past starting day, this is what happened on the worst 1 in 10 of them.",
}


# ====================================================================================================
# knowledge
# Everything the model needs to compare and judge, decided by Python: the map of investment types, tax rules, costs and who each one suits.
#
# facts_for(kind, amount, slab) -> fact lines added to the fact sheet, so the model never reasons from memory.
# Kinds: share, etf, reit, index, fund_equity, fund_debt, bond, fd, scheme.
#
# Tax rules are for FY 2026-27 (Budget 2026 left capital-gains rates unchanged). UPDATE `TAX` after each Budget.
# ====================================================================================================

TAX = {
    "equity_short": 0.20,          # listed shares, equity funds, ETFs, REIT/InvIT units sold within 12 months
    "equity_long": 0.125,          # held more than 12 months, on gains above the yearly exemption
    "equity_exempt": 125000,       # long-term equity gains free of tax each financial year
    "cess": 0.04,
}
TAX_YEAR = "FY 2026-27"

# One row per kind: (name, risk, how you earn, how fast you can get money out, how it is taxed, who it suits, who it does not suit)
INVESTMENT_TYPES = {
    "savings": ("Savings account", "very low", "interest (Post Office: 4% a year)", "any day",
                "interest taxed at your slab", "money you may need any day", "money you will not touch for years: it barely keeps up with prices"),
    "fd": ("Bank fixed deposit", "very low (insured up to ₹5 lakh per bank by DICGC)", "fixed interest", "any day, with a small cut in interest if closed early",
           "interest taxed at your slab every year", "known amount on a known date, 1 to 5 years away", "high tax slabs looking to beat rising prices"),
    "scheme": ("Government small-savings scheme", "lowest (backed by the Government of India)", "fixed interest set each quarter",
               "locked for years; some allow early exit with a charge", "depends on the scheme: PPF and Sukanya are tax-free, MIS, SCSS, NSC, KVP are taxed at your slab",
               "safety first, regular income (MIS, SCSS) or long-term tax-free saving (PPF)", "money needed soon"),
    "bond": ("Company bond or NCD", "low to high: depends on the credit rating", "fixed interest plus the repayment at the end",
             "sell on the exchange, but buyers can be few", "interest taxed at your slab; gains on listed bonds held over 12 months at 12.5%",
             "steady income above FD rates, if you accept the borrower's risk", "anyone who cannot afford a late or missed payment"),
    "gsec": ("Government bond (G-Sec, SDL)", "no default risk; price moves with interest rates", "fixed interest every 6 months",
             "sell on the exchange or hold to the end", "interest taxed at your slab", "the safest fixed income for years ahead", "money needed before maturity if rates rise"),
    "fund_debt": ("Debt mutual fund", "low to medium", "interest earned by the fund's bonds", "usually 1-2 working days",
                  "gains taxed at your slab (units bought from April 2023)", "parking money for months to a few years", "high slabs wanting tax efficiency"),
    "fund_equity": ("Equity mutual fund", "high in the short run", "rise in the value of the shares the fund holds", "usually 1-3 working days; some charge an exit fee in year 1",
                    "20% on gains within 12 months; after that 12.5% on yearly gains above ₹1,25,000", "goals 5+ years away, invested monthly (SIP)", "money needed within 3 years"),
    "share": ("Company share", "high: a single company can fall a lot", "price rise and dividends", "any trading day",
              "20% on gains within 12 months; after that 12.5% on yearly gains above ₹1,25,000; dividends at your slab",
              "long holding of strong businesses, with money you can leave for years", "money needed soon or anyone who cannot watch a 30-50% fall"),
    "etf": ("Exchange-traded fund", "same as what it holds (index, gold, bonds)", "follows its index or asset", "any trading day",
            "equity ETFs like shares; gold and debt ETFs: 12.5% after 12 months, slab within", "low-cost index or gold exposure", "anyone who will trade it often"),
    "reit": ("REIT or InvIT units", "medium", "rent or toll income paid out, plus price change", "any trading day, though volumes can be thin",
             "payouts are part interest (slab), part dividend, part repaid capital; unit gains like shares", "regular income from property or roads", "money needed on a set date"),
    "index": ("Market index", "it is a measure, not something you buy", "buy it through an index fund or ETF", "-", "-", "comparing how the market did", "-"),
}
KIND_ROW = {"stock": "share", "bank": "share", "share": "share", "etf": "etf", "bond_fund": "etf", "reit": "reit", "index": "index",
            "fund_equity": "fund_equity", "fund_debt": "fund_debt", "bond": "bond", "gsec": "gsec", "sdl": "gsec", "fd": "fd", "scheme": "scheme"}


def _type_line(key: str) -> str:
    n, risk, earn, out, tax, suits, not_suits = INVESTMENT_TYPES[key]
    return f"{n}: risk {risk}; you earn from {earn}; getting money out: {out}; tax: {tax}; suits {suits}; does not suit {not_suits}."


def share_costs(amount: float) -> tuple[float, float]:
    """(cost to buy, cost to sell) for a delivery trade of `amount` on Groww, from the project's own cost model (backtest.py)."""
    return technicals.side_costs("buy", amount), technicals.side_costs("sell", amount)


def map_lines() -> list[str]:
    """The comparison map: every type on one line each, plus the government scheme rates, so the model can compare without memory."""
    out = ["Comparison map of investment types in India (decided by the app, " + TAX_YEAR + " tax rules):"]
    out += [_type_line(k) for k in ("savings", "fd", "scheme", "gsec", "bond", "fund_debt", "fund_equity", "share", "etf", "reit")]
    out.append("Government scheme rates now: " + ", ".join(f"{s.name.split(' (')[0]} {s.rate}%" for s in fixed_income.SCHEMES.values()
                                                             if not s.key.startswith("td") or s.key == "td5") + f" ({fixed_income.RATES_AS_OF}).")
    return out


TYPE_WORDS = {"savings": ("saving",), "fd": ("fd", "fixed deposit", "deposit"),
              "scheme": ("ppf", "nsc", "scss", "mis", "post office", "kvp", "kisan", "sukanya", "ssy", "small saving", "scheme"),
              "gsec": ("g-sec", "gsec", "government bond", "treasury", "gilt", "t-bill"), "bond": ("bond", "ncd", "debenture"),
              "fund_debt": ("debt fund", "liquid fund", "mutual fund"), "fund_equity": ("equity fund", "mutual fund", "sip", "index fund", "elss", "flexi"),
              "share": ("share", "stock", "equity", "dividend", "nse", "bse", "p/e", "ipo", "intraday", "trading"), "etf": ("etf", "index"),
              "reit": ("reit", "invit")}


def map_lines_for(question: str) -> list[str]:
    """Only the rows of the comparison map that the question is about (a shorter prompt answers faster). A question naming no type gets
    none: the model explains it in general words, and any number still needs a fact."""
    q = f" {question.lower()} "
    kinds = [k for k, words in TYPE_WORDS.items() if any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", q) for w in words)]
    if not kinds:
        return []
    out = ["Comparison map of investment types in India (decided by the app, " + TAX_YEAR + " tax rules):"] + [_type_line(k) for k in kinds]
    if "scheme" in kinds:
        out.append("Government scheme terms: " + "; ".join(
            f"{x.name.split(' (')[0]} runs {x.years:g} years" + (", tax-free" if x.tax_free else "") + (", counts under section 80C" if x.sec80c else "")
            for x in fixed_income.SCHEMES.values() if not x.key.startswith("td") or x.key == "td5") + ".")
        out.append("Government scheme rates now: " + ", ".join(f"{s.name.split(' (')[0]} {s.rate}%" for s in fixed_income.SCHEMES.values()
                                                                 if not s.key.startswith("td") or s.key == "td5") + f" ({fixed_income.RATES_AS_OF}).")
    return out


def facts_for(kind: str, amount: float = 100000.0, slab_pct: float = 30.0) -> list[str]:
    """Cost, tax and suitability lines for one investment, worked out for `amount` and the given income-tax slab."""
    key = KIND_ROW.get(kind, kind)
    out = [f"What kind of investment this is: {_type_line(key)}"] if key in INVESTMENT_TYPES else []
    slab = slab_pct / 100 * (1 + TAX["cess"])
    if key in ("share", "etf", "reit"):
        buy, sell = share_costs(amount)
        gain = amount * 0.10
        short = gain * TAX["equity_short"] * (1 + TAX["cess"])
        long_ = max(0.0, gain - TAX["equity_exempt"]) * TAX["equity_long"] * (1 + TAX["cess"])
        out += [f"Cost to buy ₹{amount:,.0f} and later sell it (brokerage, STT, exchange fees, stamp duty, GST, DP charge): ₹{buy:,.0f} + ₹{sell:,.0f} = ₹{buy + sell:,.0f} "
                f"({(buy + sell) / amount:.2%} of the amount).",
                f"Tax on a ₹{gain:,.0f} gain (10% of ₹{amount:,.0f}): ₹{short:,.0f} if sold within 12 months; ₹{long_:,.0f} if held longer "
                f"(the first ₹{TAX['equity_exempt']:,} of long-term gains each year is tax-free)."]
    elif key in ("fd", "bond", "gsec", "fund_debt"):
        interest = amount * 0.07
        out.append(f"Tax: every ₹{interest:,.0f} of interest (7% of ₹{amount:,.0f}) loses ₹{interest * slab:,.0f} at a {slab_pct:g}% slab plus 4% cess, "
                   f"leaving ₹{interest * (1 - slab):,.0f}; at this slab a 7% rate is really {0.07 * (1 - slab):.2%} after tax.")
    elif key == "fund_equity":
        out.append(f"Yearly fee: a fund charging 1% a year costs ₹{amount * 0.01:,.0f} on ₹{amount:,.0f}; a Direct plan is usually 0.5-1 point a year cheaper than "
                   f"the Regular plan of the same fund (₹{amount * 0.005:,.0f}-₹{amount * 0.01:,.0f} a year here).")
    return out


def kind_of_fund(category: str) -> str:
    low = (category or "").lower()
    return "fund_debt" if any(w in low for w in ("debt", "liquid", "gilt", "money market", "overnight", "bond")) else "fund_equity"


# ====================================================================================================
# chat
# Chat with the local model about the project and its stocks.
#
# The model explains; it does not calculate. Every answer is grounded in a CONTEXT block that Python builds from the stored data
# (prices, indicators, fundamentals scores, the latest report, matching news) plus the dashboard's own definitions. The rules in SYSTEM
# tell it to use only those numbers, to say so when a figure is missing, and never to give buy/sell/quantity advice or price forecasts.
# ====================================================================================================

last_context = ""                                    # the context of the latest question, for the number check
HISTORY_TURNS = 8                                    # earlier messages sent along; keeps the prompt inside the context window

SYSTEM = """You are the writer inside a personal research tool for Indian investments. Python has already done ALL the work: it fetched every price,
worked out every number, cost and tax, decided what kind of investment this is, who it suits and who it does not suit, and mapped it against
the other choices. All of that is in the FACT SHEET below, one fact per line, each with an id like [F3].

Your only job: turn the fact sheet into a clear answer to the question, in the ANSWER FORMAT. Do not add analysis of your own.

RULES:
- Use ONLY facts from the FACT SHEET. Copy numbers exactly and put the fact id after each one, e.g. "₹3,083 a month [F3]".
- No new arithmetic, no figures from memory, no outside facts. If the question needs something the fact sheet does not have, say
  "not worked out here" and name what is missing.
- Suggestions must come from the fact sheet's own "suits" / "does not suit" lines, costs, taxes and comparison map. Phrase them as
  "this suits someone who..." / "this does not suit someone who...", never as "buy", "sell" or "hold", and never give target prices.
- Scores and warnings are signals from fixed formulas, not verdicts.

{answer_format}

Today is {today}. Prices are daily closes, not live."""

ANSWER_FORMAT = """ANSWER FORMAT: short and clear, plain words, Indian number style, jargon explained in brackets. Exactly these headings:
**Bottom line:** one or two sentences that answer the question. If the fact sheet has decisions for this investment (lines starting
  "Intraday", "A few days to 1 month", "About 3 months" or "1 year or more"), write one bullet per time frame instead, each ONE short
  sentence (at most 20 words): the time frame and decision in bold, then the share count, then the fact id. No reasons, stop-losses,
  targets or worst cases here (those go in Key numbers and Watch out). Example:
  - **About 3 months: Better not to buy yet.** Buy nothing now; about 37 shares if it turns good [F34].
  If the question names a time frame, give only that one; otherwise intraday first, then the longer ones in order.
**Key numbers:** 3 to 5 bullets, the facts that matter most for the decision (for a share: buy zone, how many shares, stop-loss, target;
  otherwise: return, after-tax return, costs, who it suits). Each with fact ids. Bold the single most important number.
**Watch out:** 1 to 3 bullets: when not to act, the biggest risk, limits or lock-ins. Each with fact ids.
**Who it suits:** one line from the fact sheet's "suits" / "does not suit" lines: who this investment suits most, and who it does not
  suit (e.g. "someone who can hold for years and sit through a 30% fall · not for money needed within a year").
**Not covered:** one line on what is missing that would matter (leave this heading out if nothing)."""
GENERAL_FORMAT = """ANSWER FORMAT (a general question): answer it directly, the way a friend who knows finance would. Plain words, no headings.
At most {limit} words in all. Start with 2 to 4 short sentences that answer the question itself. Then, only if it helps, up to 4 short bullets with the points that matter
most (costs, tax, risk, who it suits). You may explain in general words what a term or practice means and how it works; but every NUMBER
(rate, tax, cost, time) must come from the FACT SHEET with its id, and never say buy or sell. If something important is not in the fact
sheet, end with one short line saying so.
If the question is about an investment or a type of investment, always end with one line in this form, built from the fact sheet's
"suits" and "does not suit" lines: **Who it suits:** <who it suits most> · **Not for:** <who should avoid it>."""
PROMPT_VERSION = 8          # raise when the instructions or answer formats change: older saved answers are then written again
REQUIRED = ["**Bottom line:**", "**Key numbers:**", "**Watch out:**"]
ADVICE = re.compile(r"\byou should (buy|sell|invest|hold)\b|\bi (would )?recommend\b|\b(buy|sell) (it|this) now\b|\btarget price\b", re.I)

FORMULAS = {
    "share": "Price change % = (close - previous close) / previous close. Health score 0-100 = weighted points from return on equity, debt, margins, "
             "growth and cash flow against fixed cut-offs. Holding history = for every past buying day, the share of holds of that length that ended in profit.",
    "fund": "Yearly return over N years = (NAV today / NAV N years ago)^(1/N) - 1, after the fund's own fees. Worst fall = the biggest drop from a "
            "previous high NAV to a later low, over the fund's whole history.",
    "bond": "Yield to maturity = the yearly return that makes all future interest plus the repayment, discounted, equal today's price. "
            "After-tax return = yield with interest taxed at the slab. Duration = roughly the % the price moves when interest rates move 1 point.",
    "deposit": "Maturity = amount x (1 + rate / periods)^(periods x years). After tax = amount + interest x (1 - slab). "
               "After inflation = (1 + yearly growth after tax) / (1 + inflation) - 1.",
    "scheme": "Payout schemes (MIS, SCSS): interest each period = amount x rate / payouts a year, the deposit comes back at the end. "
              "NSC and Time Deposits compound (once a year / every quarter). PPF and SSY: yearly deposits compounding once a year. KVP doubles in 115 months.",
}


def _formula_for(sector: str) -> str:
    low = (sector or "").lower()
    if low in ("comparison", "plan"):
        return " ".join(FORMULAS[k] for k in ("scheme", "deposit", "bond", "fund"))
    key = next((k for k, w in (("fund", "mutual fund"), ("scheme", "small-savings"), ("deposit", "deposit"), ("bond", "bond")) if w in low), "share")
    return FORMULAS[key]


OFFICIAL_SOURCE_NAMES = {"results": "quarterly results", "presentation": "investor presentation", "transcript": "concall transcript",
                         "rating": "credit rating filing", "announcement": "exchange filing", "annual_report": "annual report", "filing": "filing",
                         "regulator": "SEBI release"}


def official_passages(question: str, symbol: str, k: int = 4, min_score: float = 0.45) -> list[str]:
    """The passages of official documents (NSE filings, PDFs you dropped in data/filings, SEBI releases) closest to the question,
    retrieved from the vector store, each as one fact line with its source and date. Empty if nothing is stored or Ollama is down."""
    from stock_research import news
    try:
        hits = llm.search(question, symbol, k=k, doc_types=news.OFFICIAL_KINDS + ("regulator",))
    except Exception:
        return []
    return [f"From the official {OFFICIAL_SOURCE_NAMES.get(h['doc_type'], h['doc_type'])} ({h['source']}, {h['published'] or 'undated'}): "
            + " ".join(h["text"].split())[:600] for h in hits
            if h.get("doc_type") in OFFICIAL_SOURCE_NAMES and h.get("score", 0) >= min_score]


LEARNED = "LEARNED"            # the 'symbol' under which approved answers to general questions are stored for retrieval
APPROVED_FILE = config.DATA_DIR / "finetune" / "approved.jsonl"


def learn(question: str, answer: str, context: str, embed=None) -> bool:
    """You approved this answer to a general question (thumbs up). Two things happen:
    1. it is stored as a 'learned' note in the research database and the vector store, so the next similar question gets it in its fact
       sheet (retrieval: the model sees it right away, no training needed);
    2. it is added to data/finetune/approved.jsonl in the fine-tuning format, to train the model on later (finetune_data.py).
    Only answers whose numbers all checked out against their fact sheet are kept."""
    if unsupported_numbers(answer, context):
        return False
    plain = re.sub(r"\s*\[F\d+(?:\s*,\s*F\d+)*\]", "", answer).strip()
    storage.add_document(LEARNED, "learned", question.strip()[:200], date.today().isoformat(), "", "an answer you approved", f"Q: {question}\nA: {plain}")
    try:
        llm.embed_pending(embed=embed) if embed else llm.embed_pending()
    except Exception:
        pass                                                   # stored anyway; it is embedded the next time Ollama is up
    APPROVED_FILE.parent.mkdir(parents=True, exist_ok=True)
    system = SYSTEM.format(today=date.today().isoformat(), answer_format=GENERAL_FORMAT.replace("{limit}", str(target_words(question)))) \
        + "\n\nCONTEXT\n" + context
    with APPROVED_FILE.open("a") as f:
        f.write(json.dumps({"messages": [{"role": "system", "content": system}, {"role": "user", "content": question},
                                         {"role": "assistant", "content": answer}]}, ensure_ascii=False) + "\n")
    return True


WANTS_DETAIL = re.compile(r"\b(in detail|detailed|in depth|in-depth|elaborate|everything about|all about|complete guide|full guide|"
                          r"comprehensive|step[- ]by[- ]step|a to z|from scratch|explain fully|long answer|tell me everything|deep dive)\b", re.I)


def wants_long_answer(question: str) -> bool:
    """True when a general question asks for more than a short answer can give: it asks for detail outright, asks several things at
    once, or is itself very long. Then the answer carries a note that this app is built for short, checked answers."""
    return bool(WANTS_DETAIL.search(question)) or question.count("?") >= 3 or len(question.split()) > config.LONG_QUESTION_WORDS


def target_words(question: str) -> int:
    """The length the model is asked for: below the check's limit, so a slightly long answer still passes."""
    return config.GENERAL_LONG_MAX_WORDS - 30 if wants_long_answer(question) else config.GENERAL_TARGET_WORDS


def max_words(question: str) -> int:
    """How long a general answer may be: short by default, fuller when the question asks for detail."""
    return config.GENERAL_LONG_MAX_WORDS if wants_long_answer(question) else config.GENERAL_MAX_WORDS


def learned_passages(question: str, k: int = 2, min_score: float = 0.6) -> list[str]:
    """Earlier approved answers closest to this question, as fact lines (empty if none, or if Ollama is down)."""
    try:
        hits = llm.search(question, LEARNED, k=k, doc_types=("learned",))
    except Exception:
        return []
    return [f"An earlier answer you approved, to “{h['title']}” ({h['published']}): " + " ".join(h["text"].split())[:700]
            for h in hits if h.get("score", 0) >= min_score]


def _extra(subject: dict) -> list[str]:
    """Python's cost, tax, suitability and comparison lines for this kind of investment."""
    kind = subject.get("kind") or "share"
    return facts_for(kind, subject.get("amount", 100000.0), subject.get("slab", 30.0)) + map_lines()


def number_facts(lines: list[str]) -> str:
    """'[F1] ...' lines: the ids let the model cite each number and let the reader check it."""
    return "\n".join(f"[F{i}] {line}" for i, line in enumerate(lines, 1))


_NUM = re.compile(r"(?<![\w.])(?:₹\s?)?\d[\d,]*(?:\.\d+)?%?")


def _norm(n: str) -> str:
    return n.replace("₹", "").replace(",", "").replace(" ", "").rstrip("%").rstrip("0").rstrip(".") or "0"


def unsupported_numbers(answer: str, context: str) -> list[str]:
    """Numbers in the answer that do not appear in the fact sheet: a Python check on the model, shown under its answer.
    Fact ids ([F3]), list numbering and small counts (1 to 10, years like 'two') are ignored."""
    known = {_norm(m) for m in _NUM.findall(context)}
    text = re.sub(r"\[F\d+\]", " ", answer)
    out = []
    for m in _NUM.findall(text):
        v = _norm(m)
        if v in known or (v.isdigit() and int(v) <= 10) or m in out:
            continue
        out.append(m.strip())
    return out


PROJECT_TERMS = "\n".join(f"- {name}: {text}" for name, text in EXPLAINERS)


def _fact_lines(symbol: str, name: str, sector: str) -> list[str]:
    out: list[str] = []
    px = research.price_row(symbol)
    if px:
        out.append(f"{symbol} ({name}, sector {sector}): open ₹{px['open']:,.2f}, close ₹{px['close']:,.2f} on {px['as_of']}, {px['change_pct']:+.2f}% on the day.")
    snap = research.technical_snapshot(symbol)
    if snap:
        lv = snap.get("levels", {})
        sup = ", ".join(f"₹{s['level']:.0f}" for s in lv.get("support", [])[:3]) or "none"
        res = ", ".join(f"₹{r['level']:.0f}" for r in lv.get("resistance", [])[:3]) or "none"
        out.append(f"Technicals: trend {snap['trend']}, momentum bias {snap['momentum_bias']}, strength {snap['strength']}, RSI(14) {snap['rsi14']}, "
                   f"daily swing (ATR) ₹{snap['atr14']}, volatility {snap['volatility_pct']}%. Support zones: {sup}. Resistance zones: {res}.")
    fv = research.fundamentals_view(symbol, sector)
    if fv.get("rows"):
        q = fv["quality"].get("score")
        out.append(f"Business quality score: {'n/a' if q is None else round(q)}/100 ({fv['kind']} formula). Warnings: {'; '.join(fv['red_flags']) or 'none'}.")
        for r in fv["rows"]:
            meta = METRICS.get(r["metric"])
            if meta and r.get("value") is not None:
                out.append(f"{meta[1]}: {format_value(r['value'], meta[2])} ({friendly_period(r['basis'], r['computed_at'])}).")
    return out


METRIC_ALIASES = {"pe": ["p/e", "pe ratio", "price to earnings", "price-to-earnings", "price earnings"], "pb": ["p/b", "pb ratio", "price to book"],
                  "roe": ["roe"], "roce": ["roce"], "roa": ["roa"], "debt_equity": ["debt to equity", "debt-to-equity", "d/e"],
                  "ev_ebitda": ["ev/ebitda", "ev to ebitda"], "free_cash_flow": ["free cash flow", "fcf"], "promoter_pledge": ["pledge"],
                  "promoter_holding": ["promoter"], "operating_margin": ["margin"], "interest_coverage": ["interest coverage"],
                  "distribution_yield": ["dividend yield", "distribution yield"], "eps_cagr_all": ["eps", "earnings per share"]}


DEFINE_RE = re.compile(r"^\s*(?:what\s+(?:is|are|'s)|whats|what\s+does|meaning\s+of|define|explain|tell\s+me\s+about)\s+(?:an?\s+|the\s+)?"
                       r"(.{1,40}?)(?:\s+means?|\s+stand\s+for)?\s*[?.!]*\s*$", re.I)
TYPE_TERMS = {"savings account": "savings", "fd": "fd", "fixed deposit": "fd", "bank fd": "fd", "bond": "bond", "ncd": "bond", "debenture": "bond",
              "g-sec": "gsec", "gsec": "gsec", "government bond": "gsec", "government security": "gsec", "debt fund": "fund_debt",
              "liquid fund": "fund_debt", "equity fund": "fund_equity", "index fund": "fund_equity",
              "share": "share", "stock": "share", "equity share": "share", "etf": "etf", "exchange traded fund": "etf", "reit": "reit", "invit": "reit"}


def _names_of(key: str, m) -> list[str]:
    short = re.search(r"\(([^)]+)\)", m[1])
    return [m[1].lower(), key.replace("_", " ")] + ([short.group(1).lower()] if short else []) + METRIC_ALIASES.get(key, [])


def instant_answer(question: str) -> str | None:
    """'What is P/E?', 'What is PPF?', 'What does NAV mean?': when the question only asks what one term the app already explains is,
    answer from the app's own written explanations at once, with no model (under a second, and nothing made up). None otherwise."""
    hit = DEFINE_RE.match(question)
    if not hit:
        return None
    term = re.sub(r"\s+", " ", hit.group(1).lower()).strip(" ?.")
    term = re.sub(r"s$", "", term) if term.endswith("s") and term[:-1] in TYPE_TERMS else term
    for key, m in METRICS.items():
        if term in _names_of(key, m) or term.removesuffix(" ratio") in _names_of(key, m):
            return f"**{m[1]}** is one of the numbers this app shows ({m[0].lower()}).\n\n{m[3]}"
    for sch in fixed_income.SCHEMES.values():
        names = {sch.key, sch.name.lower(), sch.name.split(" (")[0].lower()} | {a.lower() for a in sch.aliases}
        short = re.search(r"\(([^)]+)\)", sch.name)
        if short:
            names.add(short.group(1).lower())
        if term in names:
            return (f"**{sch.name}** is a government small-savings scheme. It pays {sch.rate}% a year now ({fixed_income.RATES_AS_OF}). "
                    f"{sch.note}\n\nWho can open it: {sch.who}\n**Who it suits:** safety first, with money you can leave for "
                    f"{sch.years:g} years · **Not for:** money you may need before then")
    if term in TYPE_TERMS:
        n, risk, earn, out, tax, suits, not_suits = INVESTMENT_TYPES[TYPE_TERMS[term]]
        return (f"**{n}**: risk {risk}; you earn from {earn}; getting your money out: {out}; tax: {tax}.\n"
                f"**Who it suits:** {suits} · **Not for:** {not_suits}")
    return None


def _metric_help(question: str) -> list[str]:
    """Definitions for the measures a question names, by label, key, short form (P/E, ROE) or common alias."""
    q = question.lower()
    hits = []
    for key, m in METRICS.items():
        short = re.search(r"\(([^)]+)\)", m[1])
        names = [m[1].lower(), key.replace("_", " ")] + ([short.group(1).lower()] if short else []) + METRIC_ALIASES.get(key, [])
        if any(re.search(rf"(?<![a-z]){re.escape(n)}(?![a-z])", q) for n in names):
            hits.append(f"- {m[1]}: {m[3]}")
    return hits[:6]


def _topic_lines(question: str) -> list[str]:
    """Extra facts for general questions on a topic the investment-type map does not cover. Numbers come from the project's own rules."""
    q = question.lower().replace("-", " ")
    out = []
    if "intraday" in q or "intra day" in q or "day trad" in q:
        from stock_research import portfolio, technicals
        out += [
            "Intraday trading: buying and selling the same share on the same day; every position is closed (squared off) before the market shuts, so nothing is held overnight.",
            "Market hours: pre-open 09:00 to 09:15, trading 09:15 to 15:30 IST, Monday to Friday except exchange holidays.",
            "Brokers square off open intraday positions automatically at about 15:15 to 15:20 if you have not closed them yourself.",
            f"Intraday charges: securities transaction tax {technicals.STT_INTRADAY_SELL * 100:g}% on the sell side only, stamp duty {technicals.STAMP_DUTY_INTRADAY * 100:g}% on the buy side; "
            f"delivery trades pay {technicals.STT * 100:g}% tax on both sides.",
            "Intraday profit is taxed as speculative business income, at your income-tax slab rate.",
            f"This app's intraday rules: wait for the first 15 minutes (the opening range, 09:15 to 09:30); no new trade after {portfolio.INTRADAY_LAST_ENTRY}; "
            f"aim for a target at least {portfolio.INTRADAY_REWARD_RISK:g} times the distance to the stop-loss; read the price against VWAP (the day's average price weighted by volume).",
            "Risk: most of the move can happen in minutes, so a stop-loss is needed on every trade; charges are paid on every trade, win or lose.",
        ]
    return out


def build_context(question: str, symbol: str | None = None, subject: dict | None = None) -> str:
    """`subject` ({'name','sector','notes'}) describes a name that is not on the watchlist, e.g. one just analysed on the Ask page."""
    if not symbol and not subject:                         # a general question: a short, mostly fixed fact sheet, the parts that vary last
        parts = ["FACT SHEET: general (nothing particular is selected)\n" + number_facts(map_lines_for(question) + _topic_lines(question) + learned_passages(question)
                                                                                    + official_passages(question, "SEBI", k=2, min_score=0.6)) or "nothing particular"]
        if extra := _metric_help(question):
            parts.append("METRIC DEFINITIONS:\n" + "\n".join(extra))
        return "\n\n".join(parts)
    parts = ["PROJECT TERMS (what the dashboard's columns mean):\n" + PROJECT_TERMS]
    sector = (subject or {}).get("sector", "")
    parts.append("FORMULAS (how Python made the numbers below):\n" + _formula_for(sector))
    if extra := _metric_help(question):
        parts.append("METRIC DEFINITIONS:\n" + "\n".join(extra))
    if symbol:
        subject = subject or {"name": symbol, "sector": ""}
        facts = _fact_lines(symbol, subject["name"], subject.get("sector", "")) + list(subject.get("notes", [])) + official_passages(question, symbol) + _extra(subject)
        parts.append(f"FACT SHEET: {symbol} (computed by Python from stored data)\n" + (number_facts(facts) or "no data stored yet"))
        try:
            news = llm.search(question, symbol, k=3, doc_types=("news",))
        except Exception:                                  # embeddings or Ollama unavailable: answer without news
            news = []
        if news:
            parts.append("RECENT NEWS (headlines only, not verified facts):\n" + "\n".join(f"- {n['published']} {n['title']} ({n['source']})" for n in news))
    elif subject:                                          # a mutual fund or deposit: no ticker, only the facts worked out on screen
        parts.append(f"FACT SHEET: {subject['name']} ({subject.get('sector', '')}, computed by Python)\n" + number_facts(list(subject.get("notes", [])) + _extra(subject)))
    else:
        parts.append("FACT SHEET: general (nothing particular is selected)\n" + number_facts(map_lines() + _topic_lines(question) + learned_passages(question)
                                                                                      + official_passages(question, "SEBI", k=2, min_score=0.6)))
    return "\n\n".join(parts)


def build_messages(history: list[dict], question: str, symbol: str | None = None, subject: dict | None = None) -> list[dict]:
    global last_context
    last_context = build_context(question, symbol, subject)
    general = GENERAL_FORMAT.replace("{limit}", str(target_words(question))).replace(
        "up to 4 short bullets", "up to 8 short bullets" if wants_long_answer(question) else "up to 4 short bullets")
    system = SYSTEM.format(today=date.today().isoformat(), answer_format=(subject or {}).get("format") or (ANSWER_FORMAT if subject or symbol else general)) + "\n\nCONTEXT\n" + last_context
    recent = [{"role": m["role"], "content": m["content"]} for m in history[-HISTORY_TURNS:] if m["role"] in ("user", "assistant")]
    return [{"role": "system", "content": system}, *recent, {"role": "user", "content": question}]


def reply(history: list[dict], question: str, symbol: str | None = None, model: str | None = None, stream=None, subject: dict | None = None):
    """Yield the answer piece by piece. `history` is the earlier messages, not including `question`.
    No hidden reasoning: Python did the analysis, the model only writes it up, so it answers in seconds."""
    model = model or config.ASK_MODEL
    msgs = build_messages(history, question, symbol, subject)
    general = not symbol and not subject
    yield from (stream(model, msgs) if stream else llm.chat_stream(model, msgs, temperature=0.1, think=False, num_predict=(int(max_words(question) * 2.2) if general else None)))


def check_answer(answer: str, context: str, required: list[str] | None = None, limit: int | None = None) -> str:
    """'' when the answer is sound, otherwise what is wrong: numbers not in the fact sheet, missing sections, buy/sell wording,
    or bullets with numbers but no fact id. Used by the self-checking loop and by finetune_data."""
    if bad := unsupported_numbers(answer, context):
        return "numbers not in the fact sheet: " + ", ".join(bad[:5])
    if missing := [h for h in (REQUIRED if required is None else required) if h.lower() not in answer.lower()]:
        return "missing sections: " + ", ".join(missing)
    if ADVICE.search(answer):
        return "buy/sell wording"
    bottom = "" if "**Bottom line:**" not in answer else re.split(r"\*\*(?:Key numbers|Watch out|Not covered):\*\*", answer.split("**Bottom line:**", 1)[-1])[0]
    if long := [b for b in re.split(r"\n\s*[-•]\s+|(?<=\.)\s+(?=\*\*)", bottom.strip()) if len(re.sub(r"\[F\d+\]", "", b).split()) > 35]:
        return f"the Bottom line has {len(long)} part(s) longer than one short sentence: keep it to one sentence per time frame"
    cap = limit or config.GENERAL_MAX_WORDS
    if required == [] and len(re.sub(r"\[F\d+(?:\s*,\s*F\d+)*\]", "", answer).split()) > cap:
        return f"longer than {cap} words: say the same in fewer words"
    bullets = [line for line in answer.splitlines() if line.strip().startswith(("-", "*", "•"))]
    uncited = [b for b in bullets if not re.search(r"\[F\d+", b) and re.search(r"\d", b)]
    if uncited:
        return f"{len(uncited)} bullet(s) with numbers but no fact id"
    return ""


def revise(history: list[dict], question: str, answer: str, problem: str, symbol: str | None = None, model: str | None = None,
           stream=None, subject: dict | None = None):
    """The self-checking loop's second pass: the same fact sheet, the first answer, and Python's list of what was wrong with it."""
    model = model or config.ASK_MODEL
    msgs = build_messages(history, question, symbol, subject) + [
        {"role": "assistant", "content": answer},
        {"role": "user", "content": f"A Python check found a problem in that answer: {problem}. Rewrite the whole answer in the same format. "
                                    "Use only numbers copied exactly from the FACT SHEET, each followed by its fact id; leave out anything you cannot cite."}]
    yield from (stream(model, msgs) if stream else llm.chat_stream(model, msgs, temperature=0.0, think=False))


def chat_models() -> list[str]:
    """Installed models that can chat (embedding models are left out)."""
    return [m for m in llm.available_models() if "embed" not in m.lower()]


# ====================================================================================================
# intent router and agents
# One chat box for everything. Each message goes through a small LangGraph graph (free, local):
#
#   classify ──► investment            : a name to look up             ──► find   (investment agent: finder tools)
#            ├─► investment_question   : a question about a named one  ──► find   (then the UI analyses the clear match and answers)
#            ├─► followup              : about what was just analysed  ──► answer (question agent, that fact sheet)
#            └─► question              : a general investing question  ──► answer (question agent, the comparison map)
#
# Rules decide first (instant, no model). Only a question that names something new goes to the small local model, which returns
# JSON {intent, name}. Python still does every number: the agents only pick which tools run and in what order.
# ====================================================================================================

QUESTION_START = ("what", "how", "why", "when", "which", "who", "is", "are", "should", "can", "could", "would", "will", "do", "does",
                  "explain", "tell", "compare", "difference", "vs", "help", "give", "show", "suggest", "list")
FOLLOW_WORDS = re.compile(r"\b(it|its|this|that|these|those|above|same|the (fund|bond|scheme|stock|share|deposit|fd|plan|company|one))\b", re.I)
INTENT_SCHEMA = {"type": "object", "properties": {"intent": {"type": "string", "enum": ["question", "investment_question"]},
                                                   "name": {"type": "string"}}, "required": ["intent", "name"]}
INTENT_SYSTEM = ("You sort messages for an Indian investment research tool. Reply in JSON. intent='investment_question' when the message asks "
                 "about one specific, named investment (a company, fund, bond, scheme, ETF or index: e.g. 'Is ITC good for 5 years?', "
                 "'How safe is Navi Finserv NCD?'); put that name in 'name', as short as possible. intent='question' for general questions "
                 "about investing, terms or types (e.g. 'What is a P/E ratio?', 'FD or mutual fund for 3 years?'); then name=''.")


def _classify_with_model(text: str, model: str | None = None) -> dict:
    out = json.loads(llm.chat_json(model or config.CHAT_MODEL, INTENT_SYSTEM, text, INTENT_SCHEMA))
    return {"intent": out.get("intent", "question"), "name": (out.get("name") or "").strip()}


COMPARE_RE = re.compile(r"\b(vs\.?|versus|compare|comparison)\b|\bbetter\b.*\bor\b|\bor\b.*\bbetter\b", re.I)
PLAN_RE = re.compile(r"\b(plan|planning|allocate|allocation|split|diversify)\b|\bwhere (should|can|do) i (put|invest|park)\b|"
                     r"\bhow (should|do|can) i invest\b|\binvest(ing)? (my |about |around )?(₹|rs\.?|inr|\d)", re.I)


GENERIC_TERMS = {"p/e", "pe", "p/b", "pb", "ppf", "fd", "fds", "rd", "sip", "sips", "swp", "stp", "nav", "etf", "etfs", "reit", "reits", "invit",
                 "sebi", "nse", "bse", "rbi", "amfi", "gst", "tds", "ltcg", "stcg", "epf", "vpf", "nps", "elss", "ipo", "ipos", "mis", "nsc",
                 "scss", "kvp", "ssy", "sgb", "ncd", "ncds", "g-sec", "gsec", "t-bill", "roe", "roce", "eps", "ebitda", "cagr", "xirr", "kyc",
                 "demat", "nifty", "sensex", "india", "indian", "i", "post", "office", "government", "equity", "index", "fund", "funds",
                 "mutual", "debt", "gold", "silver", "bank", "banks", "income", "tax", "section", "huf", "uan", "fixed", "deposit"}
ASKS_ABOUT_A_NAME = re.compile(r"\b(share|shares|stock|stocks|price of|scrip|ltd|limited|company|buy|sell)\b", re.I)


def clearly_general(text: str) -> bool:
    """A question that names no particular investment: apart from its first word, no capitalised word the app does not know as a general
    term, and no 'share / stock / price of / buy / sell' (which usually come with a company name, capitalised or not)."""
    if ASKS_ABOUT_A_NAME.search(text):
        return False
    words = re.findall(r"[A-Za-z][\w/&'.-]*", text)
    return all(not w[0].isupper() or w.lower().strip(".'") in GENERIC_TERMS for w in words[1:])


def detect_intent(text: str, has_subject: bool = False, classify=None) -> dict:
    """{'intent', 'name', 'how'}: how = 'rules' or 'model'. Never raises: if the model is down, a question is treated as general.
    Comparisons ('MIS vs FD for 5 lakh') and plans ('Where should I put 10 lakh for 5 years?') are recognised by rules alone."""
    t = text.strip()
    if COMPARE_RE.search(t):
        from stock_research import advisor
        names = advisor.split_names(t)
        if len(names) >= 2:
            return {"intent": "compare", "name": "", "names": names, "how": "rules"}
    if PLAN_RE.search(t):
        return {"intent": "plan", "name": "", "how": "rules"}
    words = re.findall(r"[\w&'.%-]+", t.lower())
    first = words[0] if words else ""
    is_question = t.endswith("?") or first in QUESTION_START
    if not is_question:
        return {"intent": "investment", "name": t, "how": "rules"}
    if has_subject and FOLLOW_WORDS.search(t):
        return {"intent": "followup", "name": "", "how": "rules"}
    if instant_answer(t) or clearly_general(t):             # names no investment: no model call needed (saves 1-3 s and its prompt cache)
        return {"intent": "question", "name": "", "how": "rules"}
    try:
        out = (classify or _classify_with_model)(t)
    except Exception:
        return {"intent": "question", "name": "", "how": "rules (the model is not running)"}
    if out["intent"] == "investment_question" and out["name"]:
        return {"intent": "investment_question", "name": out["name"], "how": "model"}
    return {"intent": "followup" if has_subject and FOLLOW_WORDS.search(t) else "question", "name": "", "how": "model"}


class RouteState(TypedDict, total=False):
    text: str
    has_subject: bool
    intent: str
    name: str
    how: str
    names: list
    found: dict
    agent: str


def build_router(classify=None, find=None):
    """The routing graph. Its result says which agent handles the message and, for the investment agent, what the finder found."""
    from langgraph.graph import END, StateGraph
    from stock_research import products

    def classify_node(s: RouteState) -> RouteState:
        return detect_intent(s["text"], s.get("has_subject", False), classify)

    def find_node(s: RouteState) -> RouteState:
        try:
            return {"found": (find or products.find)(s["name"]), "agent": "investment"}
        except ValueError as exc:
            return {"found": {"matches": [], "errors": [], "notice": str(exc)}, "agent": "investment"}

    def answer_node(s: RouteState) -> RouteState:
        return {"agent": "question"}

    def advise_node(s: RouteState) -> RouteState:
        return {"agent": s["intent"]}                 # 'compare' or 'plan': the advisor agents (advisor.py), run by the app with progress

    g = StateGraph(RouteState)
    g.add_node("classify", classify_node)
    g.add_node("find", find_node)
    g.add_node("answer", answer_node)
    g.add_node("advise", advise_node)
    g.set_entry_point("classify")
    g.add_conditional_edges("classify", lambda s: "find" if s["intent"] in ("investment", "investment_question")
                            else "advise" if s["intent"] in ("compare", "plan") else "answer", {"find": "find", "answer": "answer", "advise": "advise"})
    g.add_edge("advise", END)
    g.add_edge("find", END)
    g.add_edge("answer", END)
    return g.compile()


def route(text: str, has_subject: bool = False, classify=None, find=None) -> dict:
    return dict(build_router(classify, find).invoke({"text": text, "has_subject": has_subject}))
