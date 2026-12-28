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

## Approach (chosen: risk headlines plus short key sections, about 3 minutes per IPO)
Considered: (a) every page — 549 pages ≈ 2½ hours per IPO, rejected; (b) only the offer-document summary — absent in this RHP,
rejected; (c) the first pages of each key section — ~30 pages ≈ 8 minutes, replaced on request by (d) for speed.
(d) **Chosen.** Every risk factor in an RHP starts with a numbered bold headline that states the risk in one sentence; reading
only those headlines covers *all* risks (82 in Oswal Cables: 19,600 characters, against ~42,000 for the first 12 full pages).

| Part | What is read |
|---|---|
| Risk factors | every numbered bold headline (all risks), not the paragraphs |
| Objects of the offer | first 3 pages (the table of what the money is for) |
| Summary of financial information | first 2 pages |
| Outstanding litigation and material developments | first 2 pages (the summary table) |
| Our business | first 2 pages |

About 50,000 characters ≈ 24,000 tokens ≈ 3 minutes per IPO (was ~8). Management's discussion is dropped: the business
overview and risk headlines cover it. If fewer than 5 risk headlines are found (a PDF without bold fonts), the first 8 pages of
risk factors are read instead.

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
