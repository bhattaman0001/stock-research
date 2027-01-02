# Grow long-term: a planner for any amount from ₹10 — design

**Why:** the momentum method that beat the Nifty holds the top 30 shares with equal money in each. Many amounts can't
follow it: at ₹1,000 most leaders cost more than an equal slice. You want the page to answer, for your exact amount:
**which of today's top 30 to buy, and how many of each**, starting from ₹10. For example, is 2 Eternal better than 1
Lenskart and 1 Eternal? Display only: it never places orders and never changes the paper momentum book. Not advice.

## What the planner aims for (in this order)

It looks for the whole-share combination of today's top 30 that is **closest to the tested portfolio**:

1. **Most different shares:** 2 different shares beat 2 of the same share, because one bad share hurts less.
2. **Money as even as possible across them:** no single share should carry most of the money. The measure is the
   spread between the largest and smallest position, as a share of the money used.
3. **Higher ranks:** when the choices are otherwise equal, the better-ranked shares.
4. **Least money left over.**

It doesn't rank combinations by expected return, because nothing here tests which small combination would earn more.

## How it works

- **The search:** it tries combinations of today's top 30 at the current prices (at most 30 shares, whole shares
  only) and keeps the best by the order above. For small amounts a full search is quick. For larger amounts, where
  the tested portfolio, or the existing "skip unaffordable picks" version, already fits, it uses that instead.
- **The amount box starts at ₹10.**
  - Below the cheapest of today's top 30 (today PNB at ₹141.31), it says so plainly: *"Nothing fits yet: the
    cheapest of today's momentum shares is PNB at ₹141.31."*
- **Each plan shows:**
  - every share: its rank, price, quantity and money
  - the money used and the money left
  - **the costs of selling later:** the fixed DP charge per share name on each sell day (about ₹13–16 with most
    brokers; the exact figure goes in one setting) plus the usual charges, shown as a % of the money. Example: *"At
    this size, selling costs about 3.5% of the money each swap."*
  - **the label:** *"Closest whole-share version of the tested portfolio your amount allows — not the tested
    portfolio."* Only an amount that can buy the real top 30 in order gets "This is the tested portfolio".
- **"Why this and not that":** one line comparing the plan with the obvious alternative. Example: *"3 shares (Eternal,
  Nykaa, PNB) rather than 2 (Lenskart, PNB): more shares, money more even."*

## Approaches considered

- (a) A full combination search by the rules above (**chosen**): it finds the better plan that a simple rule misses.
  For example, at ₹1,000 it finds 3 shares where buying in rank order gives only 2.
- (b) Buy in rank order, one share each, then repeat: simple, but it can let one expensive share take half the money
  (at ₹5,000 Laurus took 54%).
- (c) Only the existing "skip unaffordable picks" equal-slice rule: good at ₹10,000 and above, but it spends little of
  very small amounts.

## Known limits (shown on the page)

- Small versions of the portfolio aren't tested. The 10-year result is for the top 30 in order.
- Fixed selling costs weigh heavily at small amounts.
- The prices are the last close, and quantities can change by the time you buy.
- This is research, not advice: I am not a licensed advisor.

## Left to the builder (my calls)

- The search method, as long as it gives the same best plan as a full search.
- The DP charge setting's default.
- The table layout.
