# NSE library choice (Plan 1, Task 1), 28 Dec 2026

Tested in a throwaway venv: `nselib 2.5.1` and `jugaad-data 0.37.4`, on RELIANCE, ITC, M&M, HDFCBANK, BAJAJ-AUTO, trade date 24 Dec 2026.

| Data | nselib | jugaad-data | NSE itself |
|---|---|---|---|
| Full bhavcopy (close + delivery, every share) | `capital_market.bhav_copy_with_delivery("24-12-2026")`: worked; ITC close 296.50, delivery 47.57% | archives module, not tried | `nsearchives.nseindia.com/products/content/sec_bhavdata_full_24122026.csv` (same file nselib reads) |
| One share's delivery history | `price_volume_and_deliverable_position_data("ITC", period="1W")`: worked; matched the bhavcopy (296.50, 47.57%) | — | same |
| Market FII/DII flows | `capital_market.capital_market_data.fii_dii_trading_activity()` (not exported from `capital_market`; import the submodule): worked; 24 Dec FII/FPI net −1,855.15 cr, DII net +2,211.20 cr | not covered | `/api/fiidiiTradeReact` (what nselib calls) |
| Shareholding with FII/DII | not covered | `NSELive().shareholding_pattern(symbol=)` lists 48 quarterly filings for RELIANCE, each with an `xbrl` URL; the XBRL holds `ShareholdingAsAPercentageOfTotalNumberOfShares` per context | `/api/corporate-share-holdings-master?index=equities&symbol=` + the XBRL file |
| Daily P/E of every share (bonus, Plan 2) | `pe_ratio("24-12-2026")`: worked (ITC 19.81) | — | `nsearchives.../content/equities/peDetail/PE_24122026.csv` |

XBRL contexts that matter (`ShareholdingAsAPercentageOfTotalNumberOfShares`, value is a fraction):
`InstitutionsForeign_ContextI` (FII, includes FDI), `InstitutionsDomestic_ContextI` (DII), `ShareholdingOfPromoterAndPromoterGroup_ContextI` (promoter).
ITC Sep 2026: FII 33.22%, DII 49.82%, promoter none. RELIANCE Sep 2026: promoter 50.44%.

ITC's NSE close (296.50) vs Yahoo's last price the app showed (295.90): 0.2% apart, within the 1% warning line.

## Choice

**nselib 2.5.1**, pinned. It covers three of the four kinds, matches NSE exactly (it reads NSE's own files), and is the one
the app will call as the backup route for bhavcopy, delivery and FII/DII flows.

Ruling: shareholding has no backup library. jugaad-data covers it, but it only wraps two NSE requests the app can make
itself through the gateway; adding a second library for one backup is not worth the dependency. Shareholding goes:
own route → saved copy (120 days). Cost if wrong: when NSE blocks that endpoint, FII/DII holding shows the saved copy or nothing.

Note: jugaad-data now calls `www.nseindia.in` (NSE's newer domain); the app's `www.nseindia.com` still answers.
Licence: nselib is Apache-2.0 on GitHub (RuchiTanmay/nselib, 184 stars, last push Jul 2026); fine for personal use.
