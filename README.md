# Stock Helper

A personal research app for Indian investments. It helps answer three questions about any investment: **should I put money in, for how long, and how much?**

**Python works out every number.** A local language model (run with [Ollama](https://ollama.com)) only writes the explanation around them, so no figure is made up. Everything uses free data (NSE, BSE, AMFI, Yahoo Finance) and runs on your own machine.

![A share's analysis: the verdict, scorecard and worth ruler for ITC](docs/images/share-card.png)

> This is a personal tool, not investment advice. Its rules are simple, tested on past data, and can be wrong.

## What it covers

| Type | What you get |
|---|---|
| Shares | Calls for 3 months, 6 months and the long run, combined into one action (e.g. *Buy now*, *Buy in parts over 3 months*, *Avoid*); a scorecard of business health, profit growth, debt, return on equity and price against likely worth; how many shares to buy |
| Mutual funds | Rank within its category, returns, worst fall |
| ETFs | Tracking, premium over its real value (NAV), returns |
| REITs and InvITs | Payout yield against the government bond rate, debt, how much it trades |
| Bonds and NCDs | Rating, yield worked out from price and interest, return after your tax, compared with PPF |
| Government schemes | What each pays after your tax |

**Find investments** lists strong candidates for each type. Click a name to open its full analysis.

**My money** lets you set how many rupees go to each type and the most to put in one share, so every suggestion is sized from your own amounts.

**Track record** records every call the app makes and checks it once it falls due, so you can see how often it was right.

## Run it

You need Python 3.11+ and Ollama.

```bash
cd stock-research
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
ollama pull gemma4:12b && ollama pull nomic-embed-text
stock_research/run_dashboard.sh        # opens http://localhost:8501
```

To use other models, set `STOCK_ASK_MODEL` and `STOCK_EMBED_MODEL`.

## Tests

```bash
cd stock-research && .venv/bin/python -m pytest -q
```

## Layout

- `stock-research/stock_research/`: the app. `app.py` is the Streamlit entry point; `verdict.py`, `valuation.py` and `allocation.py` hold the decision rules.
- `stock-research/tests/`: the tests.
- `docs/`: design notes, plans and reviews.

Your searches, decisions and downloaded data are saved in `stock-research/data/`, which is never committed.
