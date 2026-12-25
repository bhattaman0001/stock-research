# Verdict and amount for mutual funds and government schemes

Intent: every investment type answers "invest or not, for how long, how much", not only shares and bonds. Owner delegated the
policy judgement ("assume you did right judgements"); the calls below are mine, stated so they can be changed.

## Funds (from the existing category ranking in fund_rank: SIP return, Sortino, worst fall, consistency)
- Regular plan: "Don't invest (buy its Direct plan)": same fund, lower yearly fee.
- Category not ranked (sectoral, liquid, international, FoF): Not enough data. Under 3 years of returns: Wait (too new).
- Tested 25 Dec 2026 (the app's own ranking replayed at each year end 2019-2025, next 12 months, 74 category-years): top quarter vs
  category average -0.01%, beat the bottom half 55% of the time; debt categories held up (6 of 7 years, tiny margins), equity did not.
- So: Nifty 50 index fund Invest; active equity and hybrid funds Invest small whatever their rank (rank shown, not used); debt funds
  by rank: top quarter Invest, second quarter Invest small, bottom half Don't invest (names the best fund).
- Hold: equity 5+ years (small cap 7+), hybrid 3-5 years, short-duration debt 1-3 years, corporate bond 3+ years.
- Amount: large/flexi/large&mid/Nifty 50/ELSS, hybrid, debt up to 20%; mid cap and small cap 10%; Invest small halves it;
  counts what you already hold in the same fund.

## Schemes (rate, term, tax from fixed_income.SCHEMES)
- Invest when the after-tax return at your slab beats the 10-year government bond's after-tax yield; else Wait, naming it.
- Hold: the scheme's term and lock-in. Eligibility (SCSS 60+, SSY a daughter under 10) stated as a condition.
- Amount: at most the scheme's own limit, and at most 30% of your money in locked-in schemes.

## Approaches
1. Rules on the data the app already has (picked): instant, consistent with shares and bonds.
2. Fund ratings from outside (Value Research / Morningstar). Rejected: paid or scraped, and not the app's own reasoning.
