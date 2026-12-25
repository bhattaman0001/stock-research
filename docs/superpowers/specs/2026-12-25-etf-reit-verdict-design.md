# Verdict and amount for ETFs, debt ETFs and REITs/InvITs

Intent: the last types still on the old 1-month/3-month/1-year view get the same answer as everything else: invest or not, how
long, how much. Owner delegated the policy judgement; these are my calls.

## ETFs (type read from the name; kind etf or bond_fund)
- Average traded value under ₹1 crore a day (last 60 sessions): Don't invest (no fair price to trade at).
- Broad index (Nifty 50/Next 50/100/200/500, Midcap 150, Sensex): Invest, 5+ years, up to 25%.
- Gold: Invest, 3+ years, up to 10%. Silver: Invest small, 3+ years, up to 5%.
- Debt (gilt, Bharat Bond, liquid, kind bond_fund): Invest, to maturity or 1-3 years, up to 20%.
- Sector or theme: Invest small for 6 months only when its last 6 months beat 80% of Nifty 200 shares; else Wait; up to 5%.
- International (Nasdaq, S&P, Hang Seng): Invest small, 5+ years, up to 5%.

## REITs and InvITs (REIT health score and metrics)
- Payouts more than its operating cash (over 100%; not cash after construction, which REITs fund with loans), or debt over 49% of assets: Don't invest.
- Payout yield under the 10-year government bond: Wait.
- Health 65+ and yield at least 1 point above the bond: Invest, 5+ years; otherwise Invest small. Up to 10% each.

## Approaches
1. Rules on name, volume and the REIT metrics already computed (picked).
2. Tracking error and premium to iNAV from NSE. Deferred: needs a new data source; noted as missing.
