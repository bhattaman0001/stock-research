# AGENTS.md: stock-research

A brief for coding agents working on this repo. It is written to be read before every task: short on purpose, with
links to the detail.

## What it is

- A personal research app for the Indian stock market (NSE/BSE): Streamlit in the browser, SQLite on disk, running
  locally on `127.0.0.1:8501`.
- **Python computes every number. The local Ollama model only writes explanation text.** Drafts that quote numbers not
  found in the facts get one rewrite.
- It covers:
  - "should I invest" verdicts for shares, funds, bonds, government schemes, ETFs and REITs
  - reading filings
  - swing setups
  - daily paper-trading practice (intraday, RSI(2) swing, momentum, Nifty option buying)
  - research tests of trading ideas
- **Paper trading and research only. The app never places orders and never sells (writes) options.** It is not
  investment advice.

## Layout

```
stockHelper/                      git root (remote: github.com/bhattaman0001/stock-research, branch main)
├─ AGENTS.md                      this file
├─ docs/superpowers/specs/        designs: YYYY-MM-DD-<topic>-design.md
├─ docs/superpowers/plans/        plans:   YYYY-MM-DD-plan-N-<topic>.md (plan-1 … plan-18)
└─ stock-research/                the app
   ├─ stock_research/             package (57 modules + __init__)
   │  └─ reference/               committed CSVs: nifty200_changes.csv, renames.csv, momentum30_official.csv
   ├─ tests/                      pytest + Streamlit AppTest; tests/fixtures/ (golden files, saved NSE responses)
   ├─ data/                       git-ignored: prices.db, research.db, filings/, vectors/, logs/
   └─ README.md                   the human-facing description of every feature
```

## Run and test

```bash
cd stock-research
.venv/bin/python -m pytest -q          # about 1,060 tests, about 50 s; must be green before any commit
.venv/bin/streamlit run stock_research/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true
```

- Python 3.13, with the venv at `stock-research/.venv`. The pytest config is in `pyproject.toml` (`testpaths=["tests"]`,
  no cache folder).
- **Run pytest on its own.** Never pipe it into `&& git commit`: `pytest | tail` hides failures, and that once pushed a
  failing test.
- After changing the app, restart Streamlit. Background threads keep running the old code until the restart.

## Module map (the ones you will touch most)

| Area | Logic (no Streamlit) | UI |
|---|---|---|
| Entry, home search | `app.py` (`main()` starts the background loops, then `st.navigation` over 4 pages; pages call `page_home()`, which tests run directly), `door_lookup.py` (Door 1's mentor card lines), `door_grow.py` + `grow_view.py` (Door 3, display only; shares `tested.today_scores` with Door 1), `door_trade.py` + `trade_view.py` (Door 2; `config.PRACTICE_RR`=3 applies only to new intraday practice plans, every test and backtest keeps 2R) | `app.py`, `card_view.py`, `product_views.py`, `report_view.py` |
| Dialogs and tools | — | `sidebar_tools.py` (every `@st.dialog` and inline tool), shown on the More page (`more_view.py`); the Look up sidebar keeps History, Settings, My holdings |
| Prices | `market_data.py` (download, `_glitches`, `ADJUSTMENTS`, `_clean`, `load_prices(_many)`) | — |
| Fundamentals, valuation | `fundamentals.py`, `valuation.py`, `annual_results.py`, `checklists.py` | `report.py` → `report_view.py` |
| NSE access | `nse_gateway.py` (NSE requests go through it; other sites such as Google News, mfapi and bond pages use `urllib` directly in their own modules), `nse_data.py`, `news.py` | — |
| Local model | `llm.py` (Ollama client + LanceDB RAG), `reading.py`, `assistant.py` | — |
| Swing | `swing.py`, `swing_setups.py`, `paper.py`, `tested.py` (10-year momentum / RSI(2)), `members.py` | `swing_view.py` |
| Daily practice | `practice.py` (plans, checker loop, settle, tests), `intraday.py` (rules, `replay`, `pick`) | `practice_view.py` |
| Research tests | `picker_test.py`, `rules_search.py`, `reversals.py`, `practice.course_test`, `options.estimated_test` | `practice_view.py` |
| Nifty options (paper) | `options.py` (Black–Scholes, NSE chain, plan/tick) | `practice_view._options_tab` |
| Background jobs | `swing_jobs.py` (`_start`, the `*_start()` functions) | — |
| Settings | `config.py`: **change tunable values here and nowhere else** | — |

For every other module, read the first lines: each has a one-paragraph docstring.

## Data

- `data/prices.db`: daily prices (`prices`) plus fundamentals (`statements`, `info`, `dividends`, `metrics`). It is
  opened via `market_data._connect` / `fundamentals._connect`.
- `data/bars.db`: years of outside 5-minute history (`history.py`; table `bars`, zlib JSON per symbol-day, plus
  `history_runs`). `intraday.load_5m` joins it with `bars_5m`, and the app's own day wins. Downloads go to `data/imports/`
  and only after the user approves the listed size (`history main download … --yes`).
- `data/research.db`: everything else, about 55 tables, opened via `storage.connect(*schemas)` or a module's
  `_connect`. Important tables:
  - **practice:** `practice_plans`, `practice_days`
  - **saved 5-minute bars:** `bars_5m` (Nifty 100 + `^NSEI`, one row per symbol per day, JSON), `bars_5m_runs`
  - **paper trading:** `paper_trades`, `momentum_book`, `option_trades`, `option_prices`
  - **test results:** `tested_stats`, `practice_course_test`, `picker_test`, `rules_search`, `options_stats`
  - **your history:** `query_log`, `decisions`, `journal`
- **Sources:**
  - Yahoo via `yfinance`, with `config.yahoo_ticker()` (`RELIANCE` → `RELIANCE.NS`) and 10 years of history
  - NSE archives and pages, through `nse_gateway`, at least `NSE_MIN_GAP` seconds apart
  - AMFI via mfapi.in
  - Ollama at `config.OLLAMA_URL`, models `gemma4:12b` and `nomic-embed-text` (set by env overrides in `config.py`)
- Yahoo gives only about 60 days of 5-minute bars. The app keeps its own history by saving them daily after 15:45.

## Background work (all daemon threads in the Streamlit process)

- **`practice-checker`** (`practice.ensure_checker`): runs every 10 s from 09:15 to 15:30 on weekdays, every 600 s
  otherwise. Each tick does three things:
  - saves the latest complete session's 5-minute bars once (after 15:45 that is today; earlier, it catches up the
    previous weekday)
  - runs `options.tick`
  - settles any unfinished practice plans
- **`auto-reading`** (`reading.ensure_auto`): every 180 s, reads new NSE filings for followed shares.
- **Button jobs:** `swing_jobs._start(kind, fn)` runs **one job at a time** (shared lock; returns False if busy; errors
  go to `status()["error"]`). The kinds are `backtest`, `tested`, `course`, `picker`, `search` and `options`.
  - **Work that can fail (network, member lists) belongs inside the job's lambda,** never on the Streamlit click
    thread.
- **Other one-off threads:** `scanner.start`, `ipo.start_build`, `fund_rank.rank_all_start`,
  `swing_view._start_settle`, and the model warm-up.
- **UI polling:** `@st.fragment(run_every=N if running else None)` reads `status()`.

## Hard rules (never break)

1. **Never place orders.** Never add broker order APIs (Kite or others) or code that moves money. Paper only.
2. **Never commit `stock-research/data/` or `.streamlit/secrets.toml`.** Never print, read aloud or ask for
   credentials or API keys; the user puts them in secrets themselves.
3. **Tests never touch the real databases or network.** `tests/conftest.py` (autouse) already redirects:
   - `DB_PATH`, `RESEARCH_DB` and `VECTOR_DIR` to `tmp_path`
   - Yahoo, NSE, `options.fetch_chain` and the model, which are blocked

   It also turns off the background loops and clears `st.cache_data`. **Any new network path (a new NSE page, a new
   site) needs its own offline patch in `tests/conftest.py`**, or tests will make real calls.
4. **No look-ahead.** Plans and indicators use only data before the decision point. A daily rule on day *t* enters at
   *t*+1's open. An intrabar fill may not use that bar's close, including other instruments' closes (the Nifty mask
   uses the previous bar).
5. **Rules are fixed before a test runs.** Never tune a strategy after seeing results. Judge on held-back days, split
   in day order. Report "nothing passed" plainly.
6. **Every results page says it is not advice:** "This is research, not advice: I am not a licensed advisor."
7. **Python computes numbers; the model only writes words.** Never let model output become a number the app uses.
8. **`query_log` ids are TEXT.** Never delete by numeric range. To remove test rows: select, list, back up, then delete
   by exact ids. Clean up `query_log` / `decisions` rows created by live checks.

## How work is done here

1. **Design** in `docs/superpowers/specs/`: plain words, the approaches considered, the limits. Commit it, push it, and
   wait for approval.
2. **Plan** in `docs/superpowers/plans/`: tasks with interfaces, test names, a Review Focus list. Commit and push it,
   then ask "Shall I build it?".
3. **Build** on a feature branch, **test-first** (watch each new test fail first). Commit once per task.
4. **Check:**
   - run the real thing on real data and show the results **before merging**
   - live-check the page
   - have fresh reviewers look for problems, and fix Critical/Important findings test-first
5. **Merge on request:**
   - `git checkout main && git merge --ff-only <branch>`
   - run pytest on its own
   - `git branch -d <branch>`
   - `git push origin main`
   - restart the app
6. When the user says **"first explain"**, explain only and wait for the go-ahead.
7. Commit messages are plain sentences that say what changed (see `git log`).

## Conventions

- Logic modules have no Streamlit. UI lives in `*_view.py`, `app.py` and `sidebar_tools.py`.
- Every `st.dataframe` gets `placeholder=""`. Use `width="stretch"` (never `use_container_width`), Material icons
  (`:material/...:`), and sentence case.
- `st.cache_data(..., show_spinner=False)` with a `ttl`. Slow sections use a fragment plus a background job.
- Constants sit at the top of their module with a comment on why. Rules "fixed before the test" say which plan fixed
  them.
- A comment starting `ponytail:` marks a deliberate shortcut and says when to upgrade it.
- Keep it simple: reuse existing helpers, such as:
  - `practice._before` (daily rows before a day)
  - `intraday.costs` (charges)
  - `intraday.replay`
  - `picker_test._load` (parallel loader)
  - `market_data.load_prices_many`

## Numbers that matter

- **Intraday:**
  - `SLIPPAGE 0.0005`, `RISK 0.005` of capital per trade, `RR 2.0`, `MIN_STOP 0.005`
  - entries stop at 15:15 (`EXIT`), and the opening range is 09:15–09:30
  - strategies: `orb, pdh, vwap, gap, nr7, pivot` plus mirrored shorts
- **Paper account:** ₹1,00,000. A saved paper trade is never edited or deleted.
- **Options** (`options.SETTINGS`):
  - lot 65, Tuesday expiry, at least 2 days left
  - at most ₹15,000 premium and at most 2 trades a day
  - buy-only, closed the same day
- **Prices:**
  - `market_data.GLITCH 0.4` drops 1–3-day spikes that snap back
  - `ADJUSTMENTS` is the hand-kept list of split, bonus and demerger breaks: add a line when a new break is found

## Gotchas (mistakes already made once)

- Piping `pytest | tail` into a commit chain let a failing test get pushed.
- Tests once wrote 301 "TEST" rows into the real `prices.db`, which is why the conftest isolation exists. Keep it.
- **Look-ahead slips in quietly.** Same-bar Nifty closes, RSI warm-up values (NaN must stay NaN, not 100) and today's
  half-finished daily bar (`swing_setups.finished`) have all caused false signals.
- **Shared trade maths must match.** New simulators must apply the same `MIN_STOP`, slippage and `intraday.costs` as
  `replay`, or results are not comparable.
- **Golden tests guard speed refactors** (`tests/fixtures/replay_golden.json`, `members_golden.json`). A new output
  field needs `pop` in the golden compare, never a re-record.
- **The index "members of each date" come from `members.py` plus `reference/`.** Yahoo lacks prices for about 29 old
  Nifty 200 members, so 2016–2022 momentum results are marked "unreliable".
- Yahoo sometimes revises history. `update_prices` reloads it in full and never deletes before a successful download.
- `tests/test_speed.py` has timing asserts that can fail on a busy machine. Rerun before suspecting the code.

## Current state (snapshot, 2027-01-02: check the app before trusting these numbers)

| Idea | Result |
|---|---|
| Momentum, Nifty 200 members of each date | Beats the Nifty (2023–today 9.3% vs 8.7% a year); 2016–2022 unreliable |
| Nifty option buying, estimated prices | Passed barely (+0.05 R, 63 trades), so live paper trading is on |
| RSI(2) swing | Fails (−0.2% a trade) |
| Intraday rules, the picker, course ideas, the rules search (7 changes and 4 new strategies) | A small edge before charges, a loss after. Nothing passed |

More detail: `stock-research/README.md` (features), `docs/superpowers/specs/` and `plans/` (why and how each part was
built).
