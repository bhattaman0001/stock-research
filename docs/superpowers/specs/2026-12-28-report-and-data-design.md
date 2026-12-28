# Full report, better NSE data and four new numbers: design

**Status:** approach, layout sketch, reading pipeline and price use decided by the user (2026-12-28). Shares first; the other five types follow in a later round.

## Why

The app answers: should I put money in this investment, for how long, and how much. Today a share's answer is a verdict box,
a scorecard and four collapsed bars (price, business, famous investors, news and filings) that the user must open one by
one. The user wants one page they can read in 45 to 60 seconds and decide from, with every number visible, in plain
words, on a quiet minimal theme. They also want sturdier NSE data and a few numbers the app lacks.

## Goals

1. **Sturdier NSE data.** One gateway for every NSE request, with a tested open-source library as a backup route and the
   last saved copy (with its date) as the final step. Official NSE end-of-day prices, cross-checked against Yahoo.
2. **New numbers for a share**, all computed in Python:
   - **Cash against profit**: operating cash flow divided by net profit, each year Yahoo gives (about 4), and the average.
   - **P/E history**: today's P/E against the P/E at each past year end (year-end price ÷ that year's EPS).
   - **Worth sensitivity**: likely worth at 3 growth rates × 3 discount rates around the base case.
   - **Delivery %**: of the shares traded, the share bought to keep (delivered) rather than squared off the same day;
     latest day and 20-day average, from NSE's daily bhavcopy with delivery data.
   - **FII / DII**: per share, FII (Foreign Institutional Investors: overseas funds, banks, insurers) and DII (Domestic
     Institutional Investors: Indian mutual funds, insurers such as LIC, banks, pension funds) holding from NSE's
     quarterly shareholding pattern, last 4 to 8 quarters. Market-wide, the latest day's FII and DII net buying or
     selling in ₹ crore from NSE, shown once in the market line.
3. **Management tone**: the model compares the latest concall transcript with the one before (both already downloaded
   from NSE filings): promises kept, promises dropped, new worries, tone change. Every point cites a page or says
   "not found". Shown as a reading of the transcripts, never as a signal.
4. **The report layout** for a share: no drop-downs; bold section headings each with ✅ / ⚠️ / ❌; two or three short
   lines plus one table or small chart per section; abbreviations spelled out once; about 150 to 220 words of prose.
5. **A subtle, minimal theme** for the whole app.

## Non-goals

- No change to how the calls are made (the 3-month, 6-month and long-run rules stay as they are). The new numbers are
  shown; none feeds a call in this round.
- No chart patterns, conviction scores, community MCP servers, or order placement.
- No Zerodha holdings import (optional, not chosen).
- Funds, ETFs, REITs and InvITs, bonds and schemes keep their current screens until the second round.

## Anti-goals

- The model doing arithmetic or inventing a figure. Every number comes from Python; the tone section quotes pages.
- A report that takes longer than about a minute to read.
- Hiding where data came from: a backup route or a saved copy is always named, with its date.
- Breaking existing behaviour: all current tests keep passing.

## Constraints

- Free data only; no account, token or paid plan. Personal research use, within NSE's terms.
- Python computes every number; the local Ollama model (`gemma4:12b`) only writes text.
- Test-first, one feature branch per piece, "Merge into main?" before each merge; after merging, push (the repo is public).
- `data/` and `secrets.toml` are never committed. Live checks clean up their `query_log` and `decisions` rows by exact id.
- Library versions are pinned in `requirements.txt`; updated only on purpose, after tests pass.
- Gentle on NSE: one shared rate limit for both routes, so a backup does not double the requests.

## Approaches considered

For the data layer:
1. **Replace the app's own NSE code with a library.** Less code, but every working call would depend on one outside
   author, and NSE changes break both anyway.
2. **Library for new data only.** Lowest risk, but existing calls get no backup.
3. **Own code first, library as backup, saved copy last; library also for new data; prices cross-checked.** (Chosen.)
   Two routes that fail for different reasons, one gateway so screens never know which route was used.

For the layout:
1. **Keep drop-downs, tidy them.** Least work, but still asks the user to open four sections.
2. **Tabs per topic.** Still hides content.
3. **One continuous report with bold headings and a mark per section.** (Chosen.)

## Decided by the user

- Build all of items 1 to 7 plus delivery % and FII/DII, with full forms and short plain explanations.
- Combine the app's own NSE calls with a library (own code first, library as backup).
- The report replaces the share layout first; then all five other types together.
- Theme: subtle and minimal.

## The report (share)

Order of sections, each a bold heading with its mark, then 2–3 short lines and one visual:

1. **Header**: name, symbol, sector, prices-as-of date.
2. **The call**: the action (e.g. "Wait: put in nothing for now"), what the three calls mean together, how many shares.
3. **The business**: health score, return on equity, debt, profit growth; **cash against profit** as a small bar per year.
4. **The price**: worth ruler (bad, likely, good) against price; **P/E today vs past years** as a small line or table;
   **what moves the worth** as a 3×3 table.
5. **Who is buying**: **delivery %** latest vs 20-day average; **FII / DII** holding by quarter as a small table or
   line; full names in brackets on first use, plus one line on what each means.
6. **What management said**: kept / dropped / new worries / tone, each with a page number or "not found".
7. **Price today**: latest price, day's change, 6-month move against Nifty 200.
8. **Famous investors' checks**: Graham, Lynch, Buffett as one line each with the score.
9. **Risks**: the red flags and "Watch out" lines.
10. **News and filings**: the 3 newest headlines and filings, one line each, with dates.
11. **Sources**: one quiet line listing each source and when it was fetched; backup routes named.

Kept on the page but out of the way: "Note my decision" and the explanation of the three calls stay available at the end.

## Theme

- Light: near-white background, near-black text; dark: near-black background, off-white text.
- One muted accent (slate blue) for links and the primary button; green, amber and red only on marks and up/down figures.
- No card borders; thin rules between sections. Generous spacing. One clean sans-serif (Inter or Geist).
- Tables plain: no zebra stripes, light header, right-aligned numbers.

## The data layer

- **Gateway**: one function for every NSE JSON or archive request. Today there are two (`ipo._get`, `news._nse`);
  both become callers of the gateway. Order: own route → library route (where the library covers that data) → saved copy.
- **Library**: `nselib` or `jugaad-data`, chosen by comparing each against NSE's own page for 5 shares on prices, delivery
  and shareholding. The one that matches with fewer gaps wins; ties go to the more widely used.
- **Prices** (user's choice: display only): NSE bhavcopy (official end-of-day) is fetched alongside Yahoo. The report shows
  NSE's close; if it differs from Yahoo's by more than 1% on a day, the report warns. The price history the calls use stays
  Yahoo's, so the calls, the tested 6-month rule and the track record are unchanged.
- **`sources.py`** records the route used for each fetch, so the Sources line can say "NSE (backup: jugaad-data)".

## Reading the news and filings (model, held tightly)

Replaces the word-counted news mood and item #6 (management tone); it is their larger form.

- **What is read:** every kept headline's text (Google News, last 30 days; repeats of one story merged first) and every
  official NSE filing the app holds for the share (results, presentation, concall transcripts, rating, announcements,
  annual report pages already stored), in full, page by page.
- **How:** chunks of a few pages that fit the model's context (`config.NUM_CTX`); each chunk gives notes; a document's
  chunk notes are combined into one document summary; the documents are combined into one summary for the share.
- **Fixed output** (Ollama structured output with a JSON schema, temperature 0): `good`, `bad`, `notice`, `watch`
  (what this could change for the business: sales, margins, debt, risk) each at most 3 points, and `tone` (one of
  confident / steady / cautious / defensive / unclear, plus one line). Each point: one line, a verbatim quote, the
  document and page. Missing → "nothing found".
- **Held tightly:** Python drops any point whose quote is not on the cited page, any field outside the schema, any
  number not inside its quote, and any wording of advice or prediction (buy, sell, invest, target, "will rise/fall").
  Headlines are labelled "news, not verified"; filings "official filing".
- **Saved per document** with the model name; a document is never read twice unless the model changes on purpose.
- **When it runs (user's choice):** no schedule (there is no always-on server, only the laptop). The report shows
  everything else at once and fills this section in as the reading finishes when a share is opened. A **"Read news
  and filings" scan button** reads, one share after another, the shares the user follows (My holdings, My journal,
  recent searches) while the laptop is left running, with progress shown and safe to stop and resume.
- **Not used in any call.**

## Calls made while writing this up (marked as mine, for the user to check)

- **Page numbers for the tone section.** Transcripts are stored with a page marker per page (e.g. `[p. 4]`) so the model
  can cite pages and Python can reject any claim whose page is missing or does not contain the quoted words. Existing
  transcripts are fetched again once.
- **Two transcripts.** The NSE filings fetch looks further back for concall transcripts until it has the latest two.
  If only one exists, the section says "Only one call found; the comparison starts next quarter" and lists the latest
  call's points with pages.
- **Saved copies.** Every NSE fetch (old and new data) falls back to its last saved copy, always shown with its date.
  A copy is not used if it is too old to mean anything: prices and delivery older than 7 days, market-wide FII/DII older
  than 7 days, shareholding older than 120 days.
- **New data's route.** For data the app does not fetch today (delivery, shareholding, market-wide FII/DII) the library is
  the main route and the saved copy the backup; no own fetcher is written twice. "Own code first" applies to data the app
  already fetches itself.
- **Marks on sections built on new numbers.** Marks stay as plain rules of thumb, labelled as such, and none feeds a call:
  cash against profit 80%+ ✅, 50–80% ⚠️, under 50% ❌ (average of the years shown). P/E history, delivery, FII/DII and
  management tone get no mark: they show the numbers and an up/down arrow, so no untested cut-off acts as a signal.
  The section heading's mark comes from the existing scorecard rows only.

## Left to the builder

- Exact NSE endpoints and archive file names; the gateway's function name and signature.
- How the saved copy is stored (the existing `discover_saved`-style JSON table is a reasonable pattern).
- Chart choice per visual (Streamlit native charts, Altair, or text bars), as long as each is small and readable.
- The tone prompt's wording, as long as it returns JSON with page citations and the app rejects any claim without one.

## Additions (2026-12-28, after Plan 1)

Asked for by the user: insider trades, the holding-period range, and the effect of FII and DII on the investment, in the report.

- **Insider trades** ("Who is buying"): from NSE's insider-trading disclosures (SEBI's PIT rules, `/api/corporates-pit`) for the
  last 12 months: promoters, directors and key managers, open-market buys and sells only (gifts, ESOPs and transfers left out),
  as counts and ₹ value per side; pledges listed separately. Large holders crossing 5%/2% steps (SEBI's takeover rules, SAST
  Reg 29, `/api/corporate-sast-reg29`): the latest 3, e.g. "GQG Partners sold 0.32%, now 3.17% (Oct 2026)". No mark (untested here).
- **Holding-period range** ("The price"): from the share's own Yahoo price history (the same history the calls use), every past
  window of the call's length (3 months, 6 months, 1 year, and 3 years when there are 6+ years of history): the 1-in-10 worst,
  the middle, the 1-in-10 best return, and how often it ended in a loss. Labelled "what happened before, not a forecast";
  windows overlap, said in the help text. No mark.
- **Effect of FII and DII** ("Who is buying", my reading of the request, for the user to correct): (1) a fixed plain explanation
  of why it matters (large, research-led buyers; foreign money can leave fast in a market fall; Indian funds' steady monthly SIP
  money often buys when foreigners sell); (2) this share's own past: over the shareholding filings available (up to 12 quarters),
  the quarters when FII+DII holding rose against those when it fell, and the share's average price change in the following
  quarter for each group, with the count. Labelled "this share's past, n quarters, not tested as a rule". No mark, not in any call.
  Market-wide flows stay one line in the market strip.
- **Cash against profit**: not shown for lenders and REITs/InvITs (their cash flows mix in deposits, loans or payouts).
- **What moves the worth**: the 3×3 grid is growth (the base case's ×0.5, ×1.0, ×1.3, as in the bear/base/bull cases)
  against discount rate (11%, 12%, 13%), per share, with today's price for reference. Not shown for lenders (valued on
  book value) or where no cash-flow value exists.
- **P/E history**: today's P/E from NSE's daily P/E file (nselib `pe_ratio`, own route the NSE archive file) against the P/E at
  each of the last 4 year ends (year-end price ÷ that year's EPS from the statements); shown as numbers, no mark.
