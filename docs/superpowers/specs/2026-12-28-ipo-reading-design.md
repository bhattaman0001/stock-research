# IPO reading scan — design

**Why:** an IPO has no price history and few filings. Its offer document (RHP) is the one place the company must state its own
risks, what the money is for, its litigation and its recent numbers. Today the IPO window shows only the RHP link.

**What it does:** a **"Read IPO documents"** button in the IPO window starts a background job (laptop only, no server) that,
for every **open and upcoming** IPO (mainboard and SME), reads the key parts of its RHP plus its recent news headlines with the
local model, and saves the same checked points used for shares: good, bad, notice, watch, tone — each with a verbatim quote and
its page. Each IPO's view then shows **"What the offer document and news say"**. Shown only; never used in the apply/skip call.

## Facts found (Oswal Cables RHP, live from NSE)
- NSE's `rhp` link is a zip (11 MB) holding the RHP (549 pages) and a generic "General Information Document" (GID) to ignore.
- The RHP has a table of contents with printed page numbers; PDF page = printed page + a fixed offset (4 here), found from the
  printed page number in the footer of the page where a section heading appears.
- No "offer document summary" in this RHP, so sections are found from the table of contents.
- Reading speed is about 155 tokens/s; ~3,500 characters a page.

## Approach (chosen: read capped key sections)
Considered: (a) every page — 549 pages ≈ 2½ hours per IPO, rejected; (b) only the offer-document summary — absent in this RHP,
rejected; (c) **the first pages of each key section, from the table of contents** — about 30 pages ≈ 8 minutes per IPO. Chosen.

| Section (as named in the contents) | Pages read |
|---|---|
| Risk factors (listed most important first) | first 12 |
| Objects of the offer | first 5 |
| Summary of financial information | first 4 |
| Outstanding litigation and material developments | first 3 |
| Our business | first 3 |
| Management's discussion and analysis | first 3 |

- Points cite the RHP's **printed** page number, so you can open the RHP and find it.
- If the contents page cannot be found or a section is missing, that section is skipped; if none is found the IPO says
  "Offer document layout not recognised" and nothing is saved.
- News: the existing Google News fetch by company name, last 30 days, read as one "news" document like shares.
- One model job at a time: the IPO job and the share job share one lock, so starting one while the other runs says it is busy.
- Downloaded text is saved once per IPO; readings saved per document like shares, so a second run only reads new headlines.

## Non-goals
No change to the apply/skip call. No reading of the GID, the full RHP, or the DRHP. No grey-market premium.

## Left to the builder
Exact heading-matching rules (tested on the live RHP), how the pages are stored, the busy message wording.
