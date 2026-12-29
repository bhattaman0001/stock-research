# Swing filters, 2-day plans and the Nifty 500 checklist — design

**Why:** Plan 7 found that the four bare setups lose to Nifty after costs (10-day hold), and a quick run found the same at a
2-day hold (−0.3% to −0.7% a trade since 2023). You want to trade on a 2-day horizon (order placed at night as an AMO, filled at
the next open, sold by the next day). This adds the trader's checklist as filters, a support/resistance trade plan and a
pivot-point plan, a 2-day time limit, and a table of every Nifty 500 share with its checklist and levels — each part tested
the same honest way before any signal is shown. Research only; the app never places orders.

## Filters (each an exact rule on data public at the signal day's close)
| # | Filter | Rule | Tested on the past |
|---|---|---|---|
| F1 | Market trend | Nifty close above its 50- and 200-day averages | yes |
| F2 | Market mood | India VIX close below 20 | yes |
| F3 | Sector strength | the share's industry line (equal-weight of its Nifty 500 industry peers, the share itself left out) up more than Nifty over 60 days | yes (Nifty 500 only) |
| F4 | Share trend | close above its 50- and 200-day averages | yes |
| F5 | Volume and delivery | volume above its 20-day average, and delivery % above its 20-day average | yes (delivery from 2022) |
| F6 | No results due | no board meeting for results within the next 2 trading days (NSE's event calendar) | **no — live only, marked** |

"Setup + filters" = setup and F1–F5 all true. F6 is shown in the table and warns; it is not in the test.

## Trade plans (entry at the next day's open)
- **Support plan:** stop just below the 20-day low, kept between 1.5 and 3 ATR under the signal close; target the 60-day
  high, or close + 3 ATR when the close is already at/above it.
- **Pivot plan:** from the signal day's high, low, close: PP = (H+L+C)/3, R1 = 2PP − L, S1 = 2PP − H, R2 = PP + (H − L),
  S2 = PP − (H − L). Stop S1, target R1.
- **Reward-to-risk** = (target − close) ÷ (close − stop) at the signal close; **trades under 2 are skipped.**
- If the next open is already at or beyond the stop or the target, the trade is skipped (the plan no longer holds).
- **Time limit:** a choice of **2 days** (default, exit at the 2nd day's close) or **10 days** (Plan 7).
- Same rules as Plan 7 otherwise: stop wins a day touching both; a gap past a level exits at the open; 0.25% costs;
  2016–2022 vs 2023–today; at least 30 trades; an edge only if the 2023–today median beats Nifty over the same days.

## What is tested
Every setup × {bare, + filters} × {support plan, pivot plan} × {2 days, 10 days}, plus a **"which filter does the work"** table:
for each setup at the chosen plan and hold, the trades and median with all filters, and with each filter left out in turn.

## Nifty 500 checklist (the page's new table)
One row per Nifty 500 share at the last close: setup today (if any), ✓/✗ for F1–F6, filters passed (of 6), and for the chosen
plan: entry (shown as the close; fills at the next open), stop, target, reward-to-risk, time limit, shares at 1% risk; plus
PP, R1, S1. Sortable; a toggle shows only shares passing every filter. Levels are shown for every share and labelled
"levels if entered at the next open"; a row is marked as a signal only when its setup + filters + plan + hold has an edge.

## Approaches considered
- (a) **Filters and plans as tested rules (chosen).**
- (b) Show the checklist without testing: easy, but you would not know whether the filters help; rejected.
- (c) Tune thresholds (VIX level, windows) for the best past result: overfits; rejected — thresholds are the common textbook ones above, fixed before testing.

## Non-goals
No order placement or AMO from the app; no intraday (minute) data, so no VWAP or opening-range rules; no option data.

## Known limits (on the page)
Survivorship (today's shares only); delivery from 2022 only; sector lines from today's Nifty 500 list; F6 untested; a 2-day
result is very sensitive to costs and to the open price, which daily data gives but not the queue at 9:15.
