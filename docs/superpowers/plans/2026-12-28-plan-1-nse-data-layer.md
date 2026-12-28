# Plan 1: NSE data layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One NSE gateway (own route → library backup → saved copy), official NSE closes shown next to Yahoo's, delivery %, and FII/DII (market-wide flows and per-share holding), all as data on the share card. No new screen yet: the report (Plan 4) shows them.

**Architecture:** A new `nse_gateway.py` owns every NSE request: a shared rate limit, the route order, a `nse_saved` table for last copies with their date, and the route used recorded through `sources`. `ipo._get` and `news._nse` keep their signatures and become thin callers of it. A new `nse_data.py` holds the parsers: the daily full bhavcopy (close and delivery for every share in one file, saved once per day into `nse_bhav`), FII/DII flows and per-share shareholding. `research.py` adds the results to the card dict; nothing feeds a call.

**Tech Stack:** Python 3.11+, sqlite3, pandas, pytest; one pinned NSE library (`nselib` or `jugaad-data`, chosen in Task 1).

**Spec:** `docs/superpowers/specs/2026-12-28-report-and-data-design.md` (sections: Goals 1–2, The data layer, Calls made while writing this up).

**Later plans** (each written when the previous one is merged): Plan 2 new numbers (cash vs profit, P/E history, worth sensitivity); Plan 3 news and filings reading; Plan 4 the share report and theme; Plan 5 the other five types.

## Global Constraints

- Free data only; no account, key or token.
- Python computes every number; no model in this plan.
- NSE prices are **display only**: the price history the calls use stays Yahoo's (`market_data.load_prices`). No call, rule or test outcome changes.
- Every NSE request goes through the gateway; at most one NSE request per 0.35 s across all routes.
- Saved copies are used only within their age limit: bhavcopy, delivery and market FII/DII 7 days; shareholding 120 days. A saved copy is always returned with its date and `route="saved"`.
- The library version is pinned exactly (`==`) in `requirements.txt`.
- Tests never touch the network: every fetch takes an injectable `get`/`library` function, as the code already does.
- All existing tests keep passing (426 today).
- Work on branch `plan-1-nse-data`; after the last task, ask "Merge into main?"; on yes, fast-forward merge, run tests, delete the branch, push.

## Review Focus

1. NSE answers with an HTML error page or empty JSON instead of raising: the gateway must treat a non-JSON or empty answer as a failure and move to the next route, not save it as a good copy.
2. A holiday or weekend: no bhavcopy for that day; the code steps back to the previous trading day (up to 7 days) instead of failing.
3. A symbol with `&` or `-` (e.g. `M&M`, `BAJAJ-AUTO`): URL-quoted in requests and matched exactly in bhavcopy rows (bhavcopy pads `SERIES` with spaces; only `EQ` rows count).
4. NSE close and Yahoo close on different dates (Yahoo a day behind): compare only matching dates; no warning when there is no overlap.
5. Both routes fail and no saved copy within its age: the card shows the figure as missing, and `sources` records the failure, with no exception reaching the screen.

---

### Task 1: Choose and pin the NSE library

**Files:**
- Create: `docs/superpowers/notes/2026-12-28-nse-library-choice.md`
- Modify: `stock-research/requirements.txt`

**Interfaces:**
- Produces: the chosen library name and exact version, and for each of the four data kinds (daily bhavcopy with delivery, market FII/DII flows, per-share shareholding with FII/DII, corporate announcements) the library function that returns it, or "not covered". Tasks 2, 5 and 6 use these.

- [ ] **Step 1:** In a throwaway venv in the scratchpad (not the project's `.venv`), install `nselib` and `jugaad-data`. Read each package's source for how it calls NSE before running it.
- [ ] **Step 2:** For RELIANCE, ITC, M&M, HDFCBANK, BAJAJ-AUTO, fetch with each library: the last 5 trading days' close and delivery %; the latest market FII/DII flows; the latest shareholding (FII %, DII %). Fetch the same from NSE directly through the app's existing `news._nse` and from the NSE website pages in the browser pane.
- [ ] **Step 3:** Write the note: a table per data kind of library A / library B / NSE, mismatches, failures, and the winner by the spec's rule (matches NSE with fewer gaps; tie → more widely used). Record the exact functions for the Interfaces above.
- [ ] **Step 4:** Add the winner pinned exactly to `requirements.txt`, install into `.venv`, run `.venv/bin/python -m pytest -q`.
Expected: 426 passed.
- [ ] **Step 5: Commit**
```bash
git add docs/superpowers/notes/2026-12-28-nse-library-choice.md stock-research/requirements.txt
git commit -m "Choose and pin the NSE library"
```

### Task 2: The NSE gateway

**Files:**
- Create: `stock-research/stock_research/nse_gateway.py`
- Modify: `stock-research/stock_research/news.py` (`_nse` delegates its request to the gateway's own route), `stock-research/stock_research/ipo.py` (`_get` calls `nse_gateway.get_json`)
- Test: `stock-research/tests/test_nse_gateway.py`

**Interfaces:**
- Consumes: Task 1's library functions.
- Produces:
  - `fetch(key: str, own=None, library=None, max_age_days: float = 7, now: datetime | None = None) -> dict` returning `{"data": object | None, "route": "own" | "library" | "saved" | "none", "at": str}` (`at` = ISO time the data was fetched). `own`/`library` are zero-argument callables; either may be None.
  - `get_json(path: str, get=None) -> object`: the own route for an NSE API path, used by `ipo._get` (same result as today).
  - `saved(key: str) -> tuple[object, str] | None`.
  - Table `nse_saved (key TEXT PRIMARY KEY, at TEXT, data TEXT)` in the research database.

- [ ] **Step 1: Write the failing tests**
```python
def test_the_own_route_is_tried_first_and_its_answer_saved():
    r = nse_gateway.fetch("etf", own=lambda: {"data": [1]}, library=lambda: {"data": [2]})
    assert r["route"] == "own" and r["data"] == {"data": [1]} and nse_gateway.saved("etf")[0] == {"data": [1]}

def test_the_library_steps_in_when_the_own_route_fails():
    r = nse_gateway.fetch("etf", own=lambda: (_ for _ in ()).throw(RuntimeError("403")), library=lambda: [2])
    assert r["route"] == "library" and r["data"] == [2]

def test_an_empty_or_html_answer_counts_as_a_failure():
    r = nse_gateway.fetch("etf", own=lambda: "<html>Access Denied</html>", library=lambda: [])
    assert r["route"] == "none" and r["data"] is None

def test_the_saved_copy_is_used_only_within_its_age():
    nse_gateway.fetch("flows", own=lambda: [1], now=datetime(2026, 12, 20, 18))
    boom = lambda: (_ for _ in ()).throw(RuntimeError("down"))
    assert nse_gateway.fetch("flows", own=boom, max_age_days=7, now=datetime(2026, 12, 26, 18))["route"] == "saved"
    assert nse_gateway.fetch("flows", own=boom, max_age_days=7, now=datetime(2026, 12, 28, 18))["route"] == "none"

def test_requests_are_spaced_out(monkeypatch):
    waits = []
    monkeypatch.setattr(nse_gateway, "_sleep", waits.append)
    monkeypatch.setattr(nse_gateway, "_clock", iter([0.0, 0.1, 0.1]).__next__)
    nse_gateway.fetch("a", own=lambda: [1]); nse_gateway.fetch("b", own=lambda: [1])
    assert waits and abs(waits[0] - 0.25) < 1e-9
```
- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_nse_gateway.py -v`.
Expected: FAIL (no module `nse_gateway`).
- [ ] **Step 3:** Implement `nse_gateway.py` with the interfaces above. A failure is an exception, `None`, an empty list/dict, or a string. `_sleep`/`_clock` wrap `time.sleep`/`time.monotonic` for the spacing (0.35 s, new `config.NSE_MIN_GAP`). The gateway keeps the last route used in `nse_gateway.last_route` (Task 3 reports it). Then make `news._nse` space its requests through the gateway and `ipo._get` call `nse_gateway.get_json`.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q`.
Expected: all pass (426 + the new ones).
- [ ] **Step 5: Commit** `git commit -am "One NSE gateway: own route, library backup, saved copy"` (add the new files first).

### Task 3: Sources say which route worked

**Files:**
- Modify: `stock-research/stock_research/sources.py`
- Test: `stock-research/tests/test_sources.py`

**Interfaces:**
- Produces: `record(name: str, route: str) -> None`; `status()` rows gain `"route"`; `lines()` shows e.g. `worked at 16:30 (backup: nselib)` for `library`, `(saved copy from 26 Dec)` for `saved`, nothing extra for `own`.

- [ ] **Step 1:** Write the failing test:
```python
def test_the_line_names_a_backup_route(monkeypatch):
    monkeypatch.setattr(sources, "_last", {"nse": (True, datetime(2026, 12, 28, 16, 30), "")})
    sources.record("nse", "library")
    assert "backup:" in next(l for l in sources.lines() if "NSE" in l)
```
- [ ] **Step 2:** Run it. Expected: FAIL (`record` missing).
- [ ] **Step 3:** Implement, and have `nse_gateway.fetch` call `sources.record("nse", route)` after each success. The library's name is a new `config.NSE_LIBRARY`, set to Task 1's choice.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest tests/test_sources.py -q`. Expected: pass.
- [ ] **Step 5: Commit** `"Sources name the route that worked"`.

### Task 4: Official NSE closes, shown next to Yahoo's

**Files:**
- Create: `stock-research/stock_research/nse_data.py`
- Test: `stock-research/tests/test_nse_data.py`

**Interfaces:**
- Consumes: `nse_gateway.fetch`.
- Produces:
  - `bhavcopy(day: date, get=None) -> list[dict] | None`: rows `{"symbol", "series", "close", "traded_qty", "deliv_qty", "deliv_pct"}` from NSE's full bhavcopy CSV (`https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv`), `EQ` series only, spaces stripped. Saved once per day into table `nse_bhav (day TEXT, symbol TEXT, close REAL, traded_qty REAL, deliv_qty REAL, deliv_pct REAL, PRIMARY KEY (day, symbol))`.
  - `latest_days(n: int, today: date | None = None, get=None) -> list[date]`: the last `n` days with a bhavcopy, stepping back over holidays (at most `n + 15` calendar days tried).
  - `price_check(symbol: str, yahoo_close: pd.Series, days: int = 5, ...) -> dict`: `{"nse_close": float | None, "date": str | None, "differences": [{"date", "nse", "yahoo", "gap"}]}` listing only matching dates where |gap| > 1%.

- [ ] **Step 1:** Write failing tests with a 3-row CSV fixture (one `EQ` row for `M&M`, one `BE` row, padded `SERIES`), covering: parsing; a holiday (fake `get` raising 404 for 26 Dec → steps back to 24 Dec); a 2% gap on a matching date listed; no overlap → no differences.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_nse_data.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement; the archive request goes through the gateway (own route `news._fetch`, library route from Task 1 if it covers bhavcopy).
- [ ] **Step 4:** Run the file's tests, then the whole suite. Expected: all pass.
- [ ] **Step 5: Commit** `"Official NSE closes from the daily bhavcopy, checked against Yahoo"`.

### Task 5: Delivery %

**Files:**
- Modify: `stock-research/stock_research/nse_data.py`
- Test: `stock-research/tests/test_nse_data.py`

**Interfaces:**
- Produces: `delivery(symbol: str, days: int = 20, ...) -> dict | None`: `{"latest": float, "date": str, "average": float, "days": int}` from `nse_bhav` (fetching missing days through `bhavcopy`); `None` with fewer than 5 days found.
- Plain-language text (used by Plan 4, kept here as constants): `DELIVERY_NAME = "Delivery %"`, `DELIVERY_HELP = "Of the shares traded, the part bought to keep rather than sold again the same day. Higher than usual often means buyers are holding, not just trading."`

- [ ] **Step 1:** Failing tests: 20 stored days with delivery 40% except the latest 55% → `latest 55`, `average` the mean of all 20; 3 days only → `None`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the file's tests and the suite. Expected: pass.
- [ ] **Step 5: Commit** `"Delivery % from the bhavcopy: latest and 20-day average"`.

### Task 6: FII / DII

**Files:**
- Modify: `stock-research/stock_research/nse_data.py`
- Test: `stock-research/tests/test_nse_data.py`

**Interfaces:**
- Produces:
  - `market_flows(get=None) -> dict | None`: `{"date", "fii_net": float, "dii_net": float}` in ₹ crore for the latest day (NSE API `/api/fiidiiTradeReact` via the gateway; library backup per Task 1). Max age 7 days.
  - `holding(symbol: str, quarters: int = 8, get=None) -> list[dict]`: newest first, `{"quarter": "Sep 2026", "fii": float | None, "dii": float | None, "promoter": float | None}` in % of shares (route per Task 1's finding). Max age 120 days.
  - Constants: `FII_NAME = "FII (Foreign Institutional Investors)"`, `FII_HELP = "Overseas funds, banks and insurers investing in Indian shares."`, `DII_NAME = "DII (Domestic Institutional Investors)"`, `DII_HELP = "Indian mutual funds, insurers such as LIC, banks and pension funds."`

- [ ] **Step 1:** Failing tests from saved JSON fixtures captured in Task 1 (stored under `tests/fixtures/nse/`): market flows parsed with buy − sell = net; holding returns quarters newest first; a quarter missing FII → `None`, not 0.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. If Task 1 found no route for per-share FII/DII, `holding` returns `[]` and the note says so; the tests for it are then the empty case only.
- [ ] **Step 4:** Run the file's tests and the suite. Expected: pass.
- [ ] **Step 5: Commit** `"FII and DII: market-wide flows and per-share holding by quarter"`.

### Task 7: The new data on the share card

**Files:**
- Modify: `stock-research/stock_research/research.py` (where the card dict is built, near `card["industry"]`)
- Test: `stock-research/tests/test_nse_data.py`

**Interfaces:**
- Consumes: `nse_data.price_check`, `delivery`, `holding`, `market_flows`.
- Produces: card keys `card["nse"] = {"price": price_check(...), "delivery": delivery(...), "holding": holding(...)}` and `card["market_flows"]`, each `None`/`[]` on failure, each wrapped so an exception never reaches the screen. `card["verdict"]` and `card["short"]` are computed exactly as before.

- [ ] **Step 1:** Failing test: build a card with fake NSE functions; assert the keys exist, and that the verdict equals the verdict built with NSE functions raising (NSE never changes the call).
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `"Put NSE closes, delivery and FII/DII on the share card"`.

### Task 8: Live check and clean-up

- [ ] **Step 1:** Start the app (`stock-helper-check` preview), open ITC, and confirm through `research` that `card["nse"]` holds a close, delivery and holding, and the Settings sources line shows NSE's route.
- [ ] **Step 2:** Delete the check's `query_log` and `decisions` rows by exact id (back up `data/research.db` first; list the rows; check the counts).
- [ ] **Step 3:** Ask "Merge into main?".
