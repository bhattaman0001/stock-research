# stock-research

A zero-cost research tool for Indian stocks (NSE/BSE). **Python computes every number; a small local model only chooses
which facts to show.** For my own decisions: it says plainly what its rules decide (buy, wait or avoid; how much; for how long).

## Setup
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
ollama pull qwen2.5:7b-instruct && ollama pull nomic-embed-text      # local models
```

## Daily use
| Command | What it does |
|---|---|
| `stock_research/run_dashboard.sh` | The app at http://localhost:8501 (local only) |

**The one screen** (`app.py`): a one-line market status (IST time, open or closed, next holiday; green while open), a picker for every local Ollama
model, the saved history, and **one box: pick a type, type a name, get its full analysis**. Nothing is guessed from the words:

| Type | Example | What runs |
|---|---|---|
| Share, ETF or REIT | `ITC`, `Nifty BeES` | NSE/BSE matches to pick from, then the share card: decision panel, business health, fair price, checklists, news |
| Mutual fund | `Parag Parikh Flexi Cap` | AMFI matches to pick from, then returns, worst fall, rank in its category |
| Bond, NCD or G-Sec | `Navi Finserv NCD May 2028` | `bond_research.py`: web search for rating rationales and offer documents, read into the RAG store, a buy / small part / do not buy call by fixed rules, and a short write-up |
| Government scheme | `Post Office Monthly Income Scheme` | The scheme's form and what it pays after tax |

**Live prices:** while the market is open the card shows the price now (Yahoo 1-minute bars, refreshed every minute, up to about a
minute behind), today's open, high and low; when it is closed it says "Last session: <date>" and shows that day's prices.

**Every share gets a decision panel** (`portfolio.share_setup`) for a few days to 1 month, about 3 months and 1 year+: a rule-based signal (Strong buy zone /
Leans buy / Wait / Leans avoid / Avoid buying now) with its reasons; the buy zone, "don't chase above" level, stop-loss and target; how
many shares fit your money and risk level (sized so a stop-loss hit costs 0.5-2% of it, charges included); for shares you hold, how many
the rules would sell (half on a sell signal, a quarter when it leans); "when not to buy" and "when not to sell" lists; and a 3-month chart
with the zones and levels marked.

Answers are short: **Bottom line** (the decision, highlighted), **Key numbers**, **Watch out**, and a line on what is not covered.
Python works out every number; the model only writes the answer up in a fixed format, citing fact ids. **Self-checking loop:** Python checks
every draft (numbers not in the fact sheet, missing sections, numbers without a fact id); if anything is wrong the model
gets its draft and the list of problems for one rewrite, the better of the two is kept, and the screen says what was fixed.
Every query and answer is saved to `data/logs/queries.log` and the `query_log` table of `data/research.db`.

**Track record** (`ledger`): each share card shows how often the same price rules were followed by a rise on this share in the past,
against any day; the sidebar's Track record shows how often the app's own calls turned out right once they fell due.
`python -m stock_research.fund_rank "Mid Cap"` prints a category's ranking.

**Is the price fair?** (`valuation`): each share card shows a bear, base and bull value per share from its free cash flow (10 years of
growth fading to 5%, 12% discount rate) and the growth today's price assumes. With 4-5 years of statements it is a rough guide; the
reverse DCF ("the price assumes 12% growth a year; it has grown 2.5%") is usually the most useful line. It nudges only the 1-year call.

**My holdings** and **Find shares** (sidebar, owner only): add each purchase; see the tax if sold today, which lots turn long-term soon
and how much waiting saves, which gains to book tax-free before 31 March, and warning signs (down 20% from cost, downtrend, weaker
business, stretched price, fund in the bottom half of its category). Find shares scans a Nifty index and opens any result as a card.
`python -m stock_research.scanner nifty100` and `python -m stock_research.tune` run from the terminal.

**Market mood** (top line): replayed on 2017-2026, Nifty was higher 3 months later 59% of the time after calm
readings, 68% after nervous and 81% after fearful ones. **What would famous investors say?** on each share card: Graham, Lynch and Buffett's
checklists as fixed rules, with the number behind each.

**IPOs: apply or skip?** (sidebar): open, upcoming and recently listed IPOs from NSE's public pages. For the one picked: subscription by
investor type, fresh money vs owners selling, and a call from the history of ~580 past mainboard IPOs grouped by how many times the
institutions' part was subscribed: apply / optional / skip for the listing, the listing-day range (median, 1 in 10 worse, 1 in 10
better), how long to hold (most IPOs trailed Nifty in the year after listing, so the default is to sell on listing day), and the
anchor lock-in dates (30 and 90 days from allotment). A "Closed, listing soon" tab covers IPOs whose bidding is over: the final
call, the expected allotment, demat and listing dates (SEBI's T+3), and a listing-day plan (expected open, sell at the open or by the
close, the stop if it opens below the issue price). Holdings of a recent IPO warn before each lock-in date and at 10% below the issue price.
The history is built once from the IPOs window (about 15-20 minutes in the background) or with `python -m stock_research.ipo`.

## Official sources and retrieval (RAG)
| Source | What | How often |
|---|---|---|
| **NSE** (the exchange) | A share's newest important filings: quarterly results, investor presentations, concall transcripts, ratings, annual report (first 40 pages) | Once a day per share, up to 4 files; `USE_NSE_FILINGS` in config.py turns it off |
| **AMFI** (mutual fund industry body) | The official NAV of every scheme | Every 6 hours |
| **SEBI** (the regulator) | Latest circulars, orders and press releases | Once a day, for general questions |
| Your PDFs | Anything in `data/filings/<SYMBOL>/` | When you analyse that share |

Text is stored in `data/research.db` (SQLite: documents and chunks); each chunk's embedding (`nomic-embed-text`, local) is stored in
**LanceDB** (`data/vectors/`), a free embedded vector database. When you ask about a share, the passages closest to your question are
retrieved (meaning plus a keyword bonus) and go into the fact sheet with their source and date, so the answer can quote the filing.

## Other commands
```
pytest
```

## Where things live (`stock_research/`, one flat folder: one file per job)
| File | Job |
|---|---|
| `config.py` | Paths, model names, constants. Change settings here only |
| `storage.py` | Research database (documents, chunks, embeddings, model call log, failure ledger), the query log, per-stock log files |
| `llm.py` | Ollama client and the task registry (fixed prompt, JSON schema, validator, cache, log); embeddings and retrieval (RAG) |
| `news.py` | Google News, your PDF filings, official NSE/AMFI/SEBI sources; a keyword news-tone label |
| `market_data.py` | Market hours and holidays, price storage and Yahoo download with quality checks, finding anything listed on NSE/BSE |
| `fundamentals.py` | Statements, ratios and growth, bank and REIT metrics; the quality score and red flags |
| `technicals.py` | Indicators, support/resistance, snapshot; Groww transaction costs |
| `fixed_income.py` | Government small-savings schemes (update the rates each quarter), the government bond yield, bond yield maths, and bond terms from a bond platform and NSE |
| `bond_research.py` | A bond's documents found online, read into the RAG store, and the buy / skip call |
| `products.py` | Mutual funds (AMFI NAVs via mfapi.in) and the finder that lists everything a typed name could be |
| `fund_rank.py` | Ranks every Direct-Growth fund in an AMFI category (3-yr SIP XIRR 35%, Sortino 25%, worst fall 20%, beating the median 20%); NAVs cached weekly |
| `valuation.py` | Fair value from cash flows (DCF: bear / base / bull) and the growth today's price assumes (reverse DCF); lenders skipped |
| `holdings.py` | Your lots: value, exact tax if sold today, days (and rupees) to long-term, tax-free gain booking, warning signs to exit |
| `scanner.py` | Nifty 100/200/500 checked for a strong business, a fair price and a rising trend; kept for the day |
| `tune.py` | Tests other values of the decision rules on past prices; a change is kept only if it also wins on shares it was not tuned on |
| `market_mood.py` | Nifty trend, days of 1%+ falls and India VIX → calm / nervous / fearful |
| `checklists.py` | Graham, Lynch and Buffett's rules on the stored numbers: pass, fail or n/a per rule |
| `ipo.py` | Open and upcoming IPOs from NSE; the history of every listed mainboard IPO since 2016; apply or skip, the listing-day range, how long to hold, lock-in dates |
| `ledger.py` | Every share decision written down and checked when due; the price rules backtested on each share's last 5 years |
| `portfolio.py` | Position sizing; the decision panel (1 month, 3 months, 1 year+; quantities) |
| `research.py` | The share card (prices, health, news, two paths, holding history, decision panel, official filings) and views of the stored data |
| `assistant.py` | Glossary and plain words, investment knowledge (types, tax rules, costs: update `TAX` after each Budget), and the fact-sheet write-up with its self-check |
| `app.py` | The Streamlit screen and its charts |

## Files
- **One tool for everyone:** nothing personal is stored. The decision panel starts from defaults in `config.py` (`MODEL_CAPITAL`
  ₹1,00,000, moderate risk: 1% risked per trade, at most 15% in one share); enter your own budget in shares on screen and press Analyse.
- Optional `data/manual_fundamentals.csv` (columns `symbol,metric,value,as_of,source`): figures yfinance lacks, such as `promoter_pledge`, `gross_npa`, `net_npa`, `capital_adequacy`, `reit_occupancy`, `nav_per_unit`. Not needed: without it those figures are simply left out.
- Optional `data/filings/<SYMBOL>/*.pdf`: your own PDFs for a share, read when you analyse it. Name them like `concall_2026-11-03_Q2FY27.pdf` (results, concall, presentation, annual, rating) to set the type and date. NSE filings are fetched automatically.

## Known limits
- yfinance gives about 4 fiscal years, so 5- and 10-year growth needs a Screener.in export.
- Promoter holding is a proxy (insider holding); there is no FII/DII split or pledge data unless you add it.
- Scoring thresholds and the decision panel's rules are starting guesses, not calibrated. Earlier backtests found no simple technical rule that beat Nifty after costs, so treat chart-based signals with care.
- Sizing ignores your other holdings; it sizes each share on its own.
