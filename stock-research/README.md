# stock-research

A free, local research tool for Indian investments (NSE/BSE). For any investment it answers three questions: **should I put money in, for how long, and how much?**

**Python works out every number.** A local model run with Ollama (`gemma4:12b` by default) only writes the explanation, citing the facts Python gave it. If a draft uses a number that isn't in the facts, Python sends it back for one rewrite.

![A share's analysis: the verdict, scorecard and worth ruler for ITC](../docs/images/share-card.png)

> A personal tool, not investment advice. The rules are simple, tested on past data, and can be wrong.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
ollama pull gemma4:12b && ollama pull nomic-embed-text
stock_research/run_dashboard.sh          # http://localhost:8501, local only
```

To use other models, set `STOCK_ASK_MODEL` and `STOCK_EMBED_MODEL`.

## Using it

Pick a type, type a name, and pick the match you mean. You get its full analysis.

| Type | Example | What you get |
|---|---|---|
| Share | `ITC` | The verdict, scorecard, likely worth, checklists, news and filings (below) |
| Mutual fund | `Parag Parikh Flexi Cap` | Rank in its AMFI category, returns, worst fall |
| ETF | `Nifty BeES` | What it tracks, premium over its real value (NAV, from NSE), returns |
| REIT or InvIT | `Embassy Office Parks` | Payout yield against the government bond rate, payout out of cash, debt |
| Bond, NCD or G-Sec | `Navi Finserv NCD May 2028` | Rating, yield worked out from price plus interest built up, return after your tax, compared with PPF |
| Government scheme | `PPF` | What it pays after your tax |

### A share's verdict

- **Three calls:**
  - **6 months:** from how the share ranks on the last 6 months' rise.
  - **3 months:** follows the same ranking and is labelled weaker. In testing it was ahead in 25 of 41 quarters.
  - **Long run:** from the business and the price.
- **One action** combines them, for example *Buy now*, *Buy in parts over 3 months*, *Short-term buy only* or *Avoid*. A line says what all three calls mean together.
- **Scorecard:** business health, profit growth, debt, return on equity, the last 6 months, and price against worth. Each row has a mark and what good looks like.
- **Worth:** a bad, likely and good case from cash flows, shown on a ruler against today's price, plus the growth today's price needs. Different businesses are valued differently:
  - cyclicals at mid-cycle;
  - lenders on their 5-year return on equity, with an equity-to-assets safety line;
  - insurers get "Not enough data".
- **How much:** a whole number of shares, sized from your money (below). One share may go up to 10% over the limit.

### Sidebar

- **Find investments:** strong candidates for shares (Nifty index scan), funds, ETFs, REITs & InvITs, bonds (AAA, AA and A series, one bond per borrower) and government schemes. Click a name to open its full analysis. *Scan again* refreshes a list. The REIT list is saved between visits.
- **My money:**
  - Set the rupees for each type; ₹0 means "not now". Each type is sized only from its own amount.
  - Set the most to put in one share for strong, medium and weak calls (8% / 5% / 2.5% by default).
  - Within a type there are further limits:
    - an A-rated bond 5% each and 25% together;
    - one REIT 25%.
- **My holdings:**
  - Each purchase is one lot, showing the exact tax if sold today.
  - It shows when waiting turns a gain long-term, and which gains to book tax-free before 31 March.
  - It warns of signs to exit.
- **My journal:** your own decisions, saved with the app's call at the time and scored 6 and 12 months later.
- **Track record:** every call the app shows is recorded once a day, checked when it falls due, and graded.
- **IPOs:** open, upcoming and recently listed IPOs from NSE.
  - **Apply or skip,** based on about 580 past mainboard IPOs.
  - **Read IPO documents:** a background scan that reads each open and upcoming IPO's offer document (every risk headline, what the money is for, finances, business, litigation) and recent news, about 5 minutes each. Points cite the RHP's printed page.
- **Swing setups and paper trading:** Nifty 500 leaders (Minervini trend template, top 30% by 12-month strength) with a famous setup today (52-week-high breakout, VCP, pocket pivot, pullback to the 20-day average, NR7, delivery surge), each with entry, stop, target (2:1), time limit and quantity from 1% risk, and each strategy's 10-year record after costs. Until 31 Dec 2026 every pick was saved as a paper trade, settled after each close (next-open fill with slippage, stop first, time exit, Indian charges) with a daily report against Nifty. New picks stopped being saved once the 10-year test showed these six lose money; open ones still settle. Ideas from Screeni-py, india-swing-trader, PKScreener, OpenAlgo and StoxSim; no code copied.
- **Tested strategies:** two published strategies with their exact rules and no tuning, RSI(2) pullback (Connors & Alvarez) and momentum (NSE's Nifty200 Momentum 30 method, equal weight), each tested once on 10 years of Nifty 200 prices with Indian charges against the Nifty in two periods (momentum with the index members of each date, rebuilt from NSE's change announcements, beside the official index's yearly returns), plus a 30-share momentum paper portfolio rebalanced every June and December. Research only; never places orders.
- **Experiments in daily practice:** the course ideas that lost money in their test (each intraday buy strategy with the volume filter, the trend filter or the skip under 1:1, and the six shorts on down-trend days) are planned and paper-traded live alongside, in their own table and scoreboard rows, without changing the main plans or scores.
- **Nifty options (Practice → Nifty options), buying only:** on the app's intraday signals run on the Nifty, buy one lot of the at-the-money call (up) or put (down), sold the same day; an estimated test (Black–Scholes with India VIX) first, and live paper trading with NSE's real option prices in a separate ₹1 lakh account only if it passes. Never sells options; never places orders.
- **Course-ideas test (Practice → Scoreboard):** four ideas from a beginner intraday course (volume above its 20-bar average, trading with the share's and Nifty's 50-day trend, skipping trades whose reward can't reach 1:1 before a known level, and mirror-image short selling) tested on Yahoo's last 60 days of 5-minute prices in seven runs, each judged against today's rules in both 30-day halves; a reminder appears when the last test is over 30 days old. Practice plans change only if you choose.
- **Picker test (Practice → Scoreboard, "Is the picker any good?"):** the 3 intraday shares picked each morning against 200 random draws of 3 Nifty 100 shares (one per sector, fixed seed), against all shares, and against the picker with each of its rules switched off, on the saved 5-minute prices with the 6 live long rules. Passes only with 40+ days and 100+ trades, above the median random draw in both halves and better than 80% of draws. The live picker does not change from it.
- **Home and Door 1, "Look up a share":** the home page opens with three doors (Look up a share, Find a trade, Grow long-term). Looking up a share shows one mentor card: the long-term verdict, how long and how much, today's momentum rank (if the swap were today), Financials and Technicals side by side, and "Explain this card" for the local model's plain-words reading of those numbers. Today's full card is one switch away (Summary | Full report). Find a trade and Grow long-term open today's Practice and Swing screens until their own pages ship.
- **Door 2, "Find a trade" (paper only):** one intraday share (today's first pick and its first plan with a fixed entry: yesterday's high, NR7 or the pivot) or one swing setup (the strongest saved one), with Entry, Stop, a 1:3 Target, Quantity and Max loss, and "How these were worked out" line by line (risk per share, target, quantity, charges and net). A banner states the style's saved test verdict. "Log paper trade" marks the plan as yours and closes at 09:15 on the trade's day, so hindsight can't pick winners. New intraday practice plans aim for 3R; the Scoreboard keeps 2R and 3R apart.
- **Door 3, "Grow long-term" (display only):** type the money to invest and see today's momentum picks (if the swap were today): the top N your money can hold (at most 30, equal money each, at least one share of every pick; a warning below 10), each with its rank, 6- and 12-month returns, price, shares and amount; the next swap (last trading day of June/December) and its scoring cutoff; the saved 10-year verdict (members of each date, the uncertain years marked) and your paper momentum portfolio. It never changes the paper book.
- **Small amounts on Grow long-term (₹10 to ₹20,000):** a planner finds the whole-share combination of today's top 30 closest to the tested portfolio: most different shares, then money even enough (every position 0.5–1.5× the average), then the best ranks, then the least left over. It shows the selling costs at that size (₹15 DP fee per share name plus charges) and is labelled "not the tested portfolio". Below the cheapest share it says nothing fits yet.
- **More:** every other tool on one page, one section at a time. Your money (My holdings, My money, My journal, Track record); Find investments (funds, ETFs, bonds, schemes, REITs, IPOs, reading filings); Research lab (Practice and all its tests, Swing setups and their tests, including the strategies that failed). The Look up page's sidebar keeps only History, Settings and My holdings.
- **Rules search (Practice → Scoreboard, "Can the intraday rules be fixed?"):** shows where today's 6 long intraday rules lose (before and after charges, by exit and entry time), then tests seven fixed changes (3R target, morning only, 30-minute range, breakeven stop, Nifty direction, quiet-day skip, best rules only), their combination, and four new strategies (Bollinger, RSI and candlestick reversals, six same-sector pair trades). Days are split in order: the first half chooses, the next quarter checks, the last quarter is the final check. Passes only with money made after charges on both later parts. Nothing live changes from it.
- **Intraday history (data/bars.db):** years of 1-minute bars from two public GitHub repos (technovusin: Nifty 50 from 2017; aeron7: about 100 F&O shares up to Feb 2023), turned into 5-minute bars, checked day by day against our daily prices (days that disagree are left out; raw prices before a split are scaled to our adjusted prices over steady stretches, which are reported) and joined into every intraday test. The app's own saved days win. Load with `python -m stock_research.history list|download|import nifty|shares`; `download` needs `--yes` after you've seen the list and its size. Never committed or shared.
- **Practice: plan a trade:** each morning before 9:15, one click picks 3 Nifty 100 shares for intraday (most traded, 1.5–4% daily range, a setup forming, one per sector) and every Nifty 200 share whose RSI(2) pullback fired on the last close, and locks every plan (6 intraday: opening range, yesterday's high, VWAP pullback, gap-and-go, NR7, pivot S1; swing: RSI(2) pullback, bought at the signal close with 10% of the account, sold at the first close above its 5-day average). The app paper-trades them from Yahoo's 1-minute prices every 10 seconds while open, or replays the day when reopened (same result either way), scores each in R after charges, and keeps a 30-day scoreboard and month review beside a 60-day 5-minute test. Practice only; never places orders.
- **Investor checks:** Buffett (two deal-breakers, then points; passes at 70/100) and Coffee Can (sales growth 10%+ and return on equity 15%+ every year for 10 years, from NSE's yearly filings). When both pass the long-run call goes up one step, when both fail it goes down one step.
  - **Listing day:** the likely range, and how long to hold.
  - **Lock-in** dates.

**Market mood** (top line): calm, nervous or fearful, from the Nifty trend, big down days and India VIX.

## Data sources

All free and fetched fresh. `sources.py` shows how each one's last fetch went.

| Source | What |
|---|---|
| NSE | Filings (results, concalls, presentations, ratings, annual report), ETF NAVs, bank NPA figures, bond and REIT prices and payouts, IPOs, index members |
| BSE | Finding listed names |
| AMFI (via mfapi.in) | Every mutual fund's NAV |
| Yahoo Finance | Prices and company statements |
| SEBI | Circulars and orders |
| Rating agencies | A bond borrower's rating documents |
| Your PDFs | Anything in `data/filings/<SYMBOL>/` |

How documents are stored and searched:
- The text goes into `data/research.db`, an SQLite file.
- Embeddings are made with `nomic-embed-text` and kept in LanceDB (`data/vectors/`).
- The passages closest to your question go into the fact sheet with their source and date.

## Code (`stock_research/`)

| File | Job |
|---|---|
| `app.py` | The Streamlit entry point |
| `card_view.py`, `product_views.py`, `sidebar_tools.py` | The share card, the other result screens, the sidebar tools |
| `verdict.py` | The 3-month, 6-month and long-run calls, the action and the scorecard |
| `valuation.py` | Worth from cash flows (bad / likely / good) and the growth the price needs |
| `allocation.py` | Your money per type, share limits, and how much to put in |
| `discover.py` | Find investments for every type |
| `fundamentals.py` | Statements, ratios, the quality score and red flags |
| `fund_rank.py` | Ranks every Direct-Growth fund in an AMFI category |
| `fixed_income.py`, `bond_research.py`, `agencies.py` | Bond maths, schemes, a bond's documents and its call |
| `products.py` | Mutual funds and the name finder |
| `market_data.py`, `technicals.py` | Prices, market hours, indicators, trading costs |
| `holdings.py`, `journal.py`, `ledger.py` | Your lots and tax, your decisions, the app's track record |
| `scanner.py`, `market_mood.py`, `checklists.py`, `annual_results.py`, `ipo.py` | Index scan, market mood, the Buffett and Coffee Can checks (NSE yearly results back to 2005), IPOs |
| `news.py`, `sources.py`, `llm.py`, `assistant.py` | News and filings, the source tracker, the Ollama client and search, the write-up and its self-check |
| `research.py`, `portfolio.py`, `storage.py`, `tune.py`, `config.py` | Share data, position sizing, the databases, rule tuning, settings |

## Your data

Everything personal stays in `data/`, which is never committed:
- your searches;
- your holdings and journal;
- the app's past calls;
- downloaded prices and filings.

Optional files:
- **`data/manual_fundamentals.csv`**, with columns `symbol,metric,value,as_of,source`. Use it for figures Yahoo lacks, such as `promoter_pledge`, `capital_adequacy` or a corrected `roe`. A figure typed here wins over Yahoo's.
- **`data/filings/<SYMBOL>/*.pdf`**: your own documents for a share. Name them like `concall_2026-11-03_Q2FY27.pdf`.

## Tests

```bash
.venv/bin/python -m pytest -q
```

## Known limits

- Yahoo gives about 4 years of statements, so long-run growth and worth are rough.
- Yahoo can misstate a lender's equity after a merger. The app warns when equity more than doubles in a year; type in the right return on equity in `manual_fundamentals.csv`.
- For funds, a high rank predicted future returns only for debt funds.
- The rules are tested on past data; that doesn't guarantee the future.
