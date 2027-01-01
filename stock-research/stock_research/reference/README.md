# Reference data (public, from NSE)

- `nifty200_changes.csv`: every Nifty 200 addition and removal found since Sep 2016, with the NSE Indices press release it came
  from. Built by research agents (one per half-year, each checked by a second), then checked in code: the Nifty 200 rebuilt
  backwards from the 31 Dec 2026 list must have 195-205 members on every June and December date (tests/test_members.py).
  The two 2018 releases (ind_prs08012018, ind_prs21022018) were read by hand. Demerger placeholder symbols (DUMMY*) are left out.
  Known unresolved: QUESS and FRETAIL each miss one re-entry between 2017 and 2020.
- `renames.csv`: old NSE symbol -> new symbol for the same company (ZOMATO -> ETERNAL, LTI -> LTIM -> LTM, ...).
- `momentum30_official.csv`: Nifty200 Momentum 30 calendar-year total returns from NSE's December index dashboards.
