# Plan 21: Door 2 — "Find a trade" — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Find a trade" page. It shows **one** intraday or swing share with its full plan at a 1:3 target, works
out every number line by line, states each style's test verdict honestly, and has a "Log paper trade" button that
locks before the trade can start. The Scoreboard keeps 2R and 3R results apart.

**Architecture:**
- New intraday practice plans carry `plan["rr"] = config.PRACTICE_RR` (3.0). `intraday.plans` gains an `rr` argument,
  and `practice.settle` replays with the plan's `rr`. Every test and backtest keeps `intraday.RR` = 2.0.
- A pure module, `stock_research/door_trade.py`, builds the intraday and swing cards, the working-out lines, the
  verdict banners and the logging checks from existing records.
- `stock_research/trade_view.py` draws the page. It becomes the second page in `app.main()`'s navigation, and the
  home "Find a trade" door switches to it.

**Tech Stack:** Python 3.13, Streamlit 1.68, pandas, SQLite, pytest + AppTest.

**Spec:** `docs/superpowers/specs/2027-01-02-three-doors-mentor-design.md` (Door 2, decisions 1–8, 12)

## Global Constraints

- **`config.PRACTICE_RR = 3.0`.** It applies only to new plans of kind `"intraday"` made by `practice.plan_day`.
  - Experiments, the replay test, the course test, the picker test, the rules search and every swing backtest keep
    2.0.
  - Saved plans are never rewritten. A plan without `rr` is a 2R plan.
- **Intraday card:**
  - It uses today's saved plans (`practice.plans(day)` with `day = practice.next_session(now)`, kind `"intraday"`):
    the first symbol in `practice_days.shares["intraday"]`, then its first plan in the order pdh, nr7, pivot that has
    `level`/`stop`/`target`/`qty` and `no_setup` False.
  - That share's orb, gap and vwap plans are listed as "waiting for 09:30 / 10:00".
  - With no plans for the day, the page shows the existing "Plan today" action (`practice.plan_today(now,
    late_ok=True)`, behind the same ValueError messages).
- **Swing card:**
  - It uses the latest saved setups (`swing_jobs.picks()`), the first row in their saved order (leaders first).
  - The target is recomputed as `entry_ref + 3 × (entry_ref − stop)`, rounded to 2 decimals. Quantity and stop are
    unchanged (1% risk, from `swing_setups.plan`).
  - If the picks' `day` is older than the last finished session, the card says "These setups are from <day>" and
    offers the existing "Find today's setups" job (`swing_jobs.setups_backtest_start()`).
- **The working-out lines are all Python:**
  - risk per share = |entry − stop|
  - target = entry + 3 × risk
  - quantity = risk money ÷ risk per share, capped at the account (intraday: `intraday._qty`; swing: the saved
    quantity)
  - charges if the target is hit: intraday uses `intraday.costs(qty×entry, qty×target)`, swing uses
    `technicals.charges_rupees` as `paper.settle` does
  - net = qty × (target − entry) − charges, and the max loss = qty × risk + charges at the stop
- **The banner comes from saved verdicts, never typed text:**
  - Intraday uses `rules_search.record()["verdict"]`: "nothing passed" → *"This method lost money in testing — paper
    only"*; no record → *"Not tested on enough days yet — paper only"*.
  - Swing uses `swing_stats` key `setup:<strategy>|10` → `stats["edge"]`: False → *"Lost money in its 10-year test
    — paper only"*; True → *"Beat the Nifty in its 10-year test — still paper only"*; missing → *"Not tested yet —
    paper only"*.
- **Logging (anti-hindsight):**
  - **Intraday:** `practice.log_plan(plan_id, now)` sets `plan["logged"] = now.isoformat(timespec="seconds")` on the
    existing `practice_plans` row, only if `now < datetime.combine(plan_day, OPEN)` and it isn't already logged.
    Otherwise it raises ValueError("Logging closed at 09:15: the trade could already have started.") or
    ("Already logged.").
  - **Swing:** `door_trade.log_swing(pick, now)` calls `paper.record([pick with the 3R target], source="door", now=now)`,
    only if `now` is before 09:15 on the session after `pick["day"]` (`practice.next_session`). Otherwise it raises
    the same message.
  - One log per share, per style, per day.
- **Scoreboard:** `practice.scoreboard()` groups by `(kind, strategy, rr)` with `rr = plan.get("rr", 2.0)`. The view
  shows an "R:R" column and the caption *"2R and 3R results are kept apart: 3R targets began with Door 2."* A
  "Your logged trades" table lists the plans with `logged`.
- **Mentor:** an "Ask the mentor" button sends the card's facts (the working-out lines and the banner) as a subject
  into the existing question path (`app._question_answer` with a turn stored in
  `session_state["door2_turn_<style>"]`). The number check applies. There are no automatic model calls.
- `page_trade()` starts the same once-a-day swing paper settling as the Swing page (`swing_view._settle_daily()`), so a
  swing trade logged from Door 2 is filled and closed even if the Swing page is never opened.
- The card says: *"Results use the real fill price, which can differ slightly from the plan."* and the "not a
  licensed advisor" line.
- **Test data copies real shapes:**
  - intraday plans come from `intraday.plans(...)`
  - swing picks have the real keys `symbol, day, strategy, rs, entry_ref, stop, target, rr, quantity, at_risk, hold`
  - swing stats use the real `{"periods": {...}, "edge": bool, "shown": bool}`
  - the rules search record uses the real saved keys
- Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`.

## Review Focus

1. **A logging click at 09:14:59 succeeds; one at 09:15:00 is refused.** The same holds for swing, on the next
   session's date, including across a weekend.
2. **The replay settles a 3R plan at 3R and an old plan at 2R.** A plan without `rr` settles exactly as before (the
   golden replay test is unchanged).
3. **No fixed-entry plan today** (for example, pdh/nr7 have `no_setup` and pivot has no level): the intraday card
   says so and lists the waiting plans, with no crash and no made-up numbers.
4. **No saved swing picks, or stale ones,** show the "Find today's setups" action, never an empty card.
5. **Old scoreboard rows without `rr`** group as 2R, and the 2R and 3R averages are never combined.

---

### Task 1: 3R on new intraday practice plans, and a Scoreboard split by R:R

**Files:**
- Modify: `stock-research/stock_research/config.py` (`PRACTICE_RR = 3.0`), `intraday.py` (`plans(..., rr=RR)`: it
  stores `"rr": rr` and computes the target with it), `practice.py` (`plan_day` passes `rr=config.PRACTICE_RR` for
  kind "intraday" only; `settle` replays with `tweak={"rr": p["plan"].get("rr", intraday.RR)}`; `scoreboard` groups by
  rr and adds `"rr"` to each row), `practice_view.py` (the R:R column and the caption)
- Test: `tests/test_intraday.py`, `tests/test_practice.py`, `tests/test_practice_view.py`

- [ ] **Step 1: Write the failing tests:**
  - `test_plans_rr_sets_the_target`: `intraday.plans("ABC", daily, 1e6, rr=3.0)` pdh → `target == round(level + 3 *
    (level - stop), 2)` and `plan["rr"] == 3.0`. The default is still 2.0.
  - `test_plan_day_gives_intraday_plans_3r_and_experiments_2r`: after `_book()`, every kind "intraday" plan with a
    level has `rr == 3.0`, and experiment plans have no `rr`, or 2.0.
  - `test_settle_uses_the_plans_rr`: on the same breakout bars, a 3R plan's result `target` equals
    `entry + 3 × risk`, and a plan without `rr` gives `entry + 2 × risk`.
  - `test_scoreboard_keeps_2r_and_3r_apart`: one settled 2R pdh and one settled 3R pdh → two rows with `rr` 2.0 and
    3.0, each with `trades == 1`.
  - `test_scoreboard_shows_rr_and_the_divider_caption` (AppTest): the "R:R" column holds "2R"/"3R", and the caption
    text is present.
- [ ] **Step 2: Run** those files. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files, `tests/test_speed.py` (golden) and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Practice: new intraday plans aim for 3R; the Scoreboard keeps 2R and 3R apart"`.

### Task 2: The cards, the working-out, the banners and logging (pure)

**Files:**
- Create: `stock-research/stock_research/door_trade.py`
- Modify: `stock-research/stock_research/practice.py` (`log_plan`, `logged`)
- Test: `stock-research/tests/test_door_trade.py`

**Interfaces:**
- Consumes: `practice.plans/days/next_session/OPEN`, `swing_jobs.picks/stats_rows`, `rules_search.record`,
  `intraday.costs/_qty/NAMES`, `swing_setups.NAMES`, `technicals.charges_rupees`, `paper.record`, and `config.PRACTICE_RR`.
- Produces:
  - `intraday_card(now) -> dict | None`, which returns `{symbol, strategy, name, plan_id, entry, stop, target, qty,
    rr, logged, waiting: [name...], day}`. It returns None when the day isn't planned, and a dict with `entry=None`
    and `why` when no fixed-entry plan exists.
  - `swing_card(now) -> dict | None`, which returns `{symbol, strategy, name, day, entry, stop, target, qty, hold,
    stale: bool, pick}`, or None when there are no picks.
  - `working(card, style) -> list[str]`, the plain-words lines, where every number is computed here.
  - `banner(style, strategy) -> str`.
  - `can_log(style, card, now) -> tuple[bool, str]`.
  - `log_swing(card, now) -> int`.
  - `practice.log_plan(plan_id: int, now: datetime) -> None`, which raises ValueError on a refusal.
  - `practice.logged() -> list[dict]`, the logged plans (the `plans()` rows with `logged` set).

- [ ] **Step 1: Write the failing tests** (real shapes, with the DB isolated by conftest):
  - `test_intraday_card_picks_the_first_share_and_first_fixed_entry_plan`: `_book()` with a narrow day for I1 →
    the card is I1's pdh (or nr7), with orb/gap/vwap in `waiting`.
  - `test_intraday_card_with_no_fixed_entry_says_why`.
  - `test_intraday_card_is_none_before_planning`.
  - `test_swing_card_uses_the_first_pick_with_a_3r_target`: a saved pick `{entry_ref: 4100, stop: 3990.5, …}` →
    `target == 4428.5`, and `qty` and `stop` are unchanged.
  - `test_swing_card_marks_stale_picks`.
  - `test_working_lines_compute_risk_target_qty_charges_and_net`: an intraday pdh at level 102, stop 100, rr 3 →
    the lines contain "₹2.00 a share", "₹108.00", the qty from `_qty`, and the charges equal to
    `intraday.costs(qty*102, qty*108)`.
  - `test_banner_reads_the_saved_verdicts`: the rules search record "nothing passed" → the "lost money" text; swing
    stats `edge` False/True/missing → the three texts.
  - `test_log_plan_before_0915_only_and_once`: at 09:14:59 → it's logged; a second log → "Already logged."; at 09:15 →
    "Logging closed…".
  - `test_log_swing_window_crosses_a_weekend`: a pick from Friday → allowed Saturday and at Monday 09:14, refused at
    Monday 09:15; a second log the same day is refused (`paper.record` returns 0 → "Already logged.").
  - `test_logged_lists_only_logged_plans`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Door 2: the trade cards, the working-out, honest banners and anti-hindsight logging"`.

### Task 3: The "Find a trade" page and navigation

**Files:**
- Create: `stock-research/stock_research/trade_view.py` (`page_trade()`)
- Modify: `stock-research/stock_research/app.py` (`main()` adds the page; the "Find a trade" door switches to it when
  pages are registered, and falls back to `reopen_practice` when `page_home()` runs alone, as in tests),
  `stock-research/README.md`, `AGENTS.md`
- Test: `stock-research/tests/test_trade_view.py`, `stock-research/tests/test_home.py`

**Interfaces:**
- Consumes: Task 2's functions and `app._question_answer`.
- Produces: `page_trade() -> None`. From top to bottom:
  1. `st.segmented_control("Style", ["Intraday", "Swing"], key="door2_style")`
  2. the banner (`st.warning`)
  3. the card: share, strategy name, then Entry / Stop / Target (1:3) / Qty / Max loss as `st.metric` in one
     horizontal container
  4. an `st.expander("How these were worked out")` with the `working` lines
  5. the fill-price note
  6. "Log paper trade" (key `door2_log_<style>`), which is disabled with the reason from `can_log`, or "Logged ✓"
     when logged
  7. "Ask the mentor" (key `door2_ask_<style>`)
  8. an `st.expander("Other candidates")` listing the other plans or picks
  9. the disclaimer caption

  The pages list is `[Look up a share, Find a trade]`. `session_state["_pages"]` holds the Page objects for the door
  buttons.

- [ ] **Step 1: Write the failing AppTest tests** (the script is `from stock_research import trade_view\ntrade_view.page_trade()`;
  records are saved through the real functions):
  - `test_intraday_shows_one_share_with_plan_banner_and_log_button`.
  - `test_working_out_expander_holds_the_lines`.
  - `test_log_button_logs_before_0915_and_then_shows_logged` (the clock is patched via `door_trade._now`).
  - `test_log_button_is_disabled_after_0915_with_the_reason`.
  - `test_swing_shows_the_3r_target_and_stale_notice`.
  - `test_not_planned_yet_offers_plan_today`.
  - `test_no_swing_picks_offers_find_todays_setups`.
  - `test_the_page_starts_the_daily_swing_settling` (patch `swing_view._settle_daily` and assert it is called).
  - `test_main_has_look_up_and_find_a_trade_pages` (in test_home, same style as Door 1's).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement,** and add the README and AGENTS.md lines.
- [ ] **Step 4: Run** the new file, `test_home.py` and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Door 2: the Find a trade page, with logging, the mentor and the working-out"`.

### Final checks (no code)

- Live-check:
  - before 09:15 on a trading day, or with the clock reasoning shown: log one intraday plan and one swing pick
  - after 09:15: confirm the button refuses
  - the Scoreboard's R:R split

  Show the user screenshots before merging.
- Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately.
