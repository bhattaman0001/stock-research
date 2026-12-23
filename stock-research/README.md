# stock-research

A zero-cost research tool for Indian stocks (NSE/BSE). **Python computes every number; a small local model only chooses
which facts to show.** Personal use only: it is research and arithmetic on your own inputs, not investment advice, and
publicly sharing buy/sell calls needs SEBI registration.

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

**The one screen** (`app.py`): live IST clock, market hours and holidays (green while the market is open), a picker for every local Ollama
model, the saved history, and **one chat box for everything**. Each message goes through the intent router (`assistant.py`):

| You type | Intent | Handled by |
|---|---|---|
| A name: `ITC`, `Parag Parikh Flexi Cap`, `Navi Finserv NCD`, `SBI FD` | investment (rules, instant) | **Investment agent**: searches NSE/BSE listings and mutual funds at once, lists every match with its category (plus Bond, Fixed deposit, Government scheme, Something else); you pick, Python analyses |
| A question naming one: `Is ITC good for 5 years?` | investment_question (small local model, about 1 s) | Investment agent looks it up and analyses the closest match, then the **question agent** answers from that fact sheet |
| A follow-up: `What does it cost me in tax?` | followup (rules) | Question agent, with the fact sheet of what was analysed last |
| A general question: `FD or debt fund for 3 years?` | question | Question agent, with the comparison map of investment types |
| A comparison: `Compare MIS vs FD vs Navi Finserv NCD for 5 lakh` | compare (rules) | **Comparison agent** (`advisor.py`): finds and analyses each option with the same tools, one side-by-side table (return before and after the same tax, risk, getting money out), then the write-up |
| A plan: `Where should I put 20 lakh for 5 years for monthly income?` | plan (rules) | **Planner agent** (`advisor.py`): a form filled from your message (amount, years, goal, risk, slab, age 60+), a rule-based split across government schemes and an equity index fund (the rules are in the code and in the facts), each part worked out to the rupee, then the write-up |

**Live prices:** while the market is open the card shows the price now (Yahoo 1-minute bars, refreshed every minute, up to about a
minute behind), today's open, high and low; when it is closed it says "Last session: <date>" and shows that day's prices.

**Every share gets a decision panel** (`portfolio.share_setup`), intraday first: is today good for buying and selling the same day
(today's average price VWAP, the first 15 minutes' range, how much of a normal day's move is done, volume pace; never before 09:30 or
after 14:45), then a few days to 1 month, about 3 months and 1 year+, a rule-based signal (Strong buy zone /
Leans buy / Wait / Leans avoid / Avoid buying now) with its reasons; the buy zone, "don't chase above" level, stop-loss and target; how
many shares fit your money and risk level (sized so a stop-loss hit costs 0.5-2% of it, charges included); for shares you hold, how many
the rules would sell (half on a sell signal, a quarter when it leans); "when not to buy" and "when not to sell" lists; and a candle chart
with the zones, levels and every candle pattern of the last 3 months marked and explained. A rule-based reading, not advice.

Answers are short: **Bottom line** (the decision, highlighted), **Key numbers**, **Watch out**, and a line on what is not covered.
Python works out every number; the model only writes the answer up in a fixed format, citing fact ids. **Self-checking loop:** Python checks
every draft (numbers not in the fact sheet, missing sections, numbers without a fact id, buy/sell wording); if anything is wrong the model
gets its draft and the list of problems for one rewrite, the better of the two is kept, and the screen says what was fixed.
It never says buy or sell. Every query and answer is saved to `data/logs/queries.log` and the `query_log` table of `data/research.db`.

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
python -m stock_research.news                          # compare two local models on headlines (then --score after labelling)
python -m stock_research.finetune_data --n 400         # build a fine-tuning set: Python fact sheets, gemma4 answers, only checked ones kept
pytest
```

## Where things live (`stock_research/`, one flat folder: one file per job)
| File | Job |
|---|---|
| `config.py` | Paths, model names, constants. Change settings here only |
| `storage.py` | Research database (documents, chunks, embeddings, model call log, failure ledger), the query log, per-stock log files |
| `llm.py` | Ollama client and the task registry (fixed prompt, JSON schema, validator, cache, log); embeddings and retrieval (RAG) |
| `news.py` | Google News, your PDF filings, official NSE/AMFI/SEBI sources; comparing two local models on headlines |
| `market_data.py` | Market hours and holidays, price storage and Yahoo download with quality checks, finding anything listed on NSE/BSE |
| `fundamentals.py` | Statements, ratios and growth, bank and REIT metrics; the quality score and red flags |
| `technicals.py` | Indicators, candlestick patterns, support/resistance, snapshot; Groww transaction costs |
| `fixed_income.py` | Bond maths and questions, fixed deposits, government small-savings schemes (update the rates each quarter), bond terms from a bond platform, online bond lookup |
| `advisor.py` | The comparison and planner agents: parsing amounts, years, goals and risk; side-by-side facts; the rule-based plan |
| `products.py` | Mutual funds (AMFI NAVs via mfapi.in) and the finder that lists everything a typed name could be |
| `portfolio.py` | Position sizing; the decision panel (intraday first, then 1 month, 3 months, 1 year+; quantities; candle patterns) |
| `research.py` | The share card (prices, health, news, two paths, holding history, decision panel, official filings) and views of the stored data |
| `assistant.py` | Glossary and plain words, investment knowledge (types, tax rules, costs: update `TAX` after each Budget), the fact-sheet chat, the intent router and agents |
| `app.py` | The Streamlit screen and its charts |
| `finetune_data.py` | Builds the fine-tuning dataset |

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
- The local model's sentiment accuracy is unmeasured until you label `data/model_comparison.csv`.
