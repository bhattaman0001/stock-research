# Plan 23: The "More" page — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything that isn't one of the three doors moves to one "More" page, shown one section at a time, so the
Look up page's sidebar keeps only History, Settings and My holdings. The tools themselves are unchanged.

**Architecture:**
- A new `stock_research/more_view.py` holds `page_more()`: a segmented control with three sections, each with today's
  tools, called as they are.
  - **Your money:** My holdings, My money, My journal, Track record.
  - **Find investments:** Find investments, IPOs, Reading filings.
  - **Research lab:** Practice and its tests, Swing setups and their tests.
- The dialogs' "reopen after a rerun" handling moves with their buttons.
- `app._history_sidebar` loses the moved tools.
- `app.main()` adds More as the fourth page.

**Tech Stack:** Python 3.13, Streamlit 1.68, pytest + AppTest.

**Spec:** `docs/superpowers/specs/2027-01-02-three-doors-mentor-design.md` (More, the layout rules, decision 10)

## Global Constraints

- **No tool changes behaviour.** The same functions are called:
  - the dialogs `_holdings_dialog`, `_discover_dialog`, `_ipo_dialog`, `_practice_dialog` and `_swing_dialog`
  - the inline tools `_my_money`, `_my_journal`, `_track_record` and `_reading_tool` from `sidebar_tools`
- **Sections:** `st.segmented_control("Section", ["Your money", "Find investments", "Research lab"], default="Your money",
  key="more_section")`. Only the chosen section is drawn: one at a time, as the layout rules require.
- **Buttons keep their keys:** `open_holdings`, `open_discover`, `open_ipos`, `open_swing` and `open_practice`, with
  the same labels, icons and help texts as today's sidebar buttons.
  - A dialog opens on its button **or** on its reopen flag (`reopen_discover`, `reopen_ipos`, `reopen_swing`,
    `reopen_practice`), popped exactly as today.
  - A reopen flag also selects its section, so a rerun from inside a dialog lands back on the right section.
- **The Look up page's sidebar keeps only** History (with Clear and the history items), Settings and "My holdings"
  (key `open_holdings`, with the `reopen_holdings` flag if one exists). My holdings stays reachable from the Look up
  page and from More.
- **Home door cards:** with the pages registered, they link to the Find a trade and Grow long-term pages as now.
  When `page_home()` runs alone, they show no button, and the old Practice/Swing fallback is removed.
- **Research lab wording:** a one-line caption, *"Every test and its tables, including the strategies that failed.
  Practice plans and paper trades run here as before."*
- The "not a licensed advisor" line goes in the page caption.
- Tests run on their own: `cd stock-research && .venv/bin/python -m pytest -q`.

## Review Focus

1. **A dialog that reruns itself** (Find investments during a scan, IPOs after a build, Swing after "Find today's
   setups") reopens on the More page, in the right section, and never on the Look up page.
2. **The Look up page's sidebar** no longer shows the moved tools, and History, Settings and My holdings still work
   (the existing home and history tests still pass).
3. **Background loops** (the practice checker, auto-reading) still start from the entry page whichever page opens
   first. Opening More first must not leave them stopped.
4. **Every existing tool test** still passes unchanged, because they call the tool functions directly.
5. **Door 2/3 cards** still link to their pages, and the practice checker and the paper settling still run.

---

### Task 1: The More page

**Files:**
- Create: `stock-research/stock_research/more_view.py` (`page_more()`)
- Test: `stock-research/tests/test_more_view.py`

**Interfaces:**
- Consumes: the `sidebar_tools` dialogs and inline tools, unchanged.
- Produces: `page_more() -> None`, with `SECTIONS = {"Your money": [...], "Find investments": [...], "Research lab": [...]}`
  and `REOPEN_SECTION = {"reopen_discover": "Find investments", "reopen_ipos": "Find investments", "reopen_swing":
  "Research lab", "reopen_practice": "Research lab"}`.

- [ ] **Step 1: Write the failing AppTest tests** (script `from stock_research import more_view\nmore_view.page_more()`;
  the dialogs are patched on `more_view` to record calls):
  - `test_more_shows_one_section_at_a_time`: by default "Your money" shows the `open_holdings` button and the My money
    / Journal / Track record text, and `open_ipos` is absent.
  - `test_each_section_has_its_tools`: switching to "Find investments" shows `open_discover` and `open_ipos`;
    "Research lab" shows `open_practice`, `open_swing` and the caption.
  - `test_buttons_open_their_dialogs`: each `open_*` click calls its dialog once.
  - `test_a_reopen_flag_opens_its_dialog_in_its_section`: with `session_state["reopen_swing"] = True` before the run
    → "Research lab" is selected, `_swing_dialog` is called, and the flag is popped.
  - `test_more_caption_has_the_disclaimer`.
- [ ] **Step 2: Run.** Expected: FAIL (no module).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"More: every other tool on one page, one section at a time"`.

### Task 2: A lighter Look up sidebar, and the fourth page

**Files:**
- Modify: `stock-research/stock_research/app.py` (`_history_sidebar` keeps History, Clear, the history items and My
  holdings; `door_cards` drops the fallback buttons; `main()` adds `st.Page(more_view.page_more, title="More",
  icon=":material/more_horiz:")`; **`main()` starts `storage.enable_wal()`, `reading.ensure_auto()` and
  `practice.ensure_checker()` before running the pages**, because today they start only inside `page_home()`, so
  opening Find a trade, Grow long-term or More first leaves them stopped. `page_home()` keeps its calls, which are
  once-per-process and harmless), `stock-research/README.md`, `AGENTS.md`
- Test: `stock-research/tests/test_home.py`

- [ ] **Step 1: Write the failing tests:**
  - `test_look_up_sidebar_keeps_only_history_settings_and_holdings`: after `page_home()`, the sidebar buttons include
    `open_holdings` and `clear_history` (when there are rows), and none of `open_discover`, `open_ipos`, `open_swing`
    or `open_practice`.
  - `test_door_cards_without_pages_show_no_buttons`: `door_trade` and `door_grow` are absent when `page_home()` runs
    alone, and the three titles are still present.
  - `test_main_has_four_pages`: Look up a share, Find a trade, Grow long-term, More.
  - `test_main_starts_the_background_loops_whichever_page_opens`: with `ensure_checker`, `ensure_auto` and
    `enable_wal` patched to record calls and `st.navigation` stubbed, `app.main()` calls all three before `.run()`.
  - Update `test_find_a_trade_door_opens_practice_and_grow_opens_swing` (its fallback is removed): replace it with
    `test_door_cards_link_to_their_pages`, where `session_state["_pages"]` is set to real-shaped stand-ins and the
    cards render `page_link`s.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement,** and add the README and AGENTS.md lines (the four pages; More holds every other tool).
- [ ] **Step 4: Run** `test_home.py`, `test_querylog.py`, the tool tests and the suite. Expected: PASS.
- [ ] **Step 5: Commit** `"Look up keeps a light sidebar; More is the fourth page"`.

### Final checks (no code)

- Live-check each section and each dialog on the More page, including one reopen (Find investments → start a scan).
  Confirm the Look up sidebar is light, and that opening a page other than Look up first still starts the background
  loops. Show screenshots before merging.
- Run a fresh multi-reviewer Workflow review, and fix Critical and Important findings test-first.
- After the merge: run pytest on its own, push, and restart the app deliberately.
