"""Research: the share card (prices, health, news, two paths, holding history, decision panel) and views of the stored data.

Parts (each section below keeps its own notes):
  ddviews: Views of what the refresh stored (watchlist, latest prices, technicals, fundamentals, news), used to build fact sheets.
  research: One-name research: type a stock, REIT, ETF or index and get everything needed to judge it for yourself.
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import date

import pandas as pd

from stock_research import assistant, fundamentals, llm, market_data, news, storage, technicals


# ====================================================================================================
# ddviews
# Views of what the refresh stored (watchlist, latest prices, technicals, fundamentals, news), used to build fact sheets.
# ====================================================================================================

def _add_bank_quality(symbol: str, manual: dict, fetch=None) -> None:
    """Fill a bank's bad-loan and capital figures from NSE where none were typed in: a typed-in figure always wins."""
    own = manual.setdefault(symbol, {})
    for k, v in (fetch or fundamentals.bank_quality)(symbol).items():
        own.setdefault(k, v)


def price_row(symbol: str) -> dict:
    df = market_data.load_prices(symbol)
    if len(df) < 2:
        return {}
    close, prev = float(df["close"].iloc[-1]), float(df["close"].iloc[-2])
    return {"open": float(df["open"].iloc[-1]), "close": close, "change_pct": (close / prev - 1) * 100, "as_of": df.index[-1].strftime("%Y-%m-%d")}


def technical_snapshot(symbol: str) -> dict:
    df = market_data.load_prices(symbol)
    return technicals.snapshot(df) if len(df) >= 210 else {}


def fundamentals_view(symbol: str, sector: str) -> dict:
    rows = fundamentals.load_metrics(symbol)
    kind = fundamentals.kind_of(sector)
    m = {r["metric"]: r["value"] for r in rows}
    return {"rows": rows, "kind": kind, "quality": fundamentals.quality_score(m, kind) if rows else {},
            "red_flags": fundamentals.red_flags(m, kind) if rows else []}


def news_view(symbol: str, limit: int = 20) -> pd.DataFrame:
    with closing(storage.connect()) as c:
        df = pd.read_sql_query(
            "SELECT d.published, d.source, d.doc_type, d.title, d.url FROM documents d "
            "WHERE d.symbol=? AND d.published<>'' ORDER BY d.published DESC LIMIT ?",
            c, params=(symbol, limit))
    today = date.today()
    df["age_days"] = [(today - date.fromisoformat(p)).days if len(p) == 10 else None for p in df["published"]]
    return df


# ====================================================================================================
# research
# One-name research: type a stock, REIT, ETF or index and get everything needed to judge it for yourself.
#
# analyse() fetches prices, fundamentals and news IN PARALLEL (they are separate network calls), then Python computes every number:
# price facts, health gauges, pros and cons for buying and for selling, how long holding has historically needed to pay off, and the
# latest headlines. No model is involved, and nothing here says "buy" or "sell": the card lays out the evidence on both sides.
# ====================================================================================================

FUNDAMENTAL_KINDS = ("stock", "bank", "reit")
COMPANY_KINDS = ("stock", "bank")                         # companies: shareholding, insiders, P/E            # etfs, bond funds and indices have no company statements
NEWS_ONE_LINERS = 5
HORIZONS = {"1 month": 21, "3 months": 63, "6 months": 126, "1 year": 252, "3 years": 756}      # trading days

KIND_NOTES = {
    "etf": "This is a fund that trades on the exchange like a share. One unit holds a basket of many companies. It has no profit or debt of its own, so company health numbers do not apply. What matters is its price record and what it holds.",
    "bond_fund": "This is a fund that holds bonds (loans to the government or companies) and trades like a share. Its price tends to fall when interest rates rise and rise when they fall. It has no company health numbers.",
    "index": "This is a scoreboard that tracks a group of shares. You cannot buy it directly: people buy a fund that copies it. It has no profit or debt of its own.",
    "reit": "This owns buildings or infrastructure and pays most of the rent it collects to its unit holders. So how safe the payout is, and how much it owes, matter more than ordinary profit growth.",
}


# ---------------------------------------------------------------- fetching, in parallel

RETRY_WAIT_S = 3


def _attempt(fn, *args):
    """Run once, retry once after a short wait (most failures are a dropped connection)."""
    try:
        return fn(*args)
    except Exception:
        time.sleep(RETRY_WAIT_S)
        return fn(*args)


def _fundamentals_step(symbol: str) -> str:
    """Download the statements and profile on every search, overwriting the saved copy; if that fails, say so and which copy is used."""
    try:
        fundamentals.fetch_fundamentals(symbol)
    except Exception as exc:
        rows = fundamentals.load_metrics(symbol)
        kept = f"using the copy saved on {max(r['computed_at'] for r in rows)[:10]}" if rows else "no saved copy to fall back on"
        raise RuntimeError(f"download failed ({type(exc).__name__}: {str(exc)[:80]}); {kept}") from exc
    return "downloaded fresh: statements and profile"


def _prices_step(symbol: str) -> str:
    """Download the whole price history on every search, overwriting the saved days; if that fails, say so and which copy is used."""
    last = market_data.last_date(symbol)
    try:
        n = market_data.refresh_prices(symbol)
    except Exception as exc:
        kept = f"using the copy saved to {last:%d %b}" if last is not None else "no saved copy to fall back on"
        raise RuntimeError(f"download failed ({type(exc).__name__}: {str(exc)[:80]}); {kept}") from exc
    if last is None:
        return f"first look: downloaded {n:,} days of prices"
    now = market_data.last_date(symbol)
    return f"downloaded fresh: {n:,} days, replacing the saved copy (now to {now:%d %b})"


def _news_step(symbol: str, name: str) -> str:
    n = news.google_news(symbol, name)
    return f"{n} new headline{'s' if n != 1 else ''}" if n else "no new headlines since the last look"


def fetch(symbol: str, name: str, kind: str, progress=None, workers: int = 3) -> list[dict]:
    """Pull prices, fundamentals and news at the same time. Returns a list of {step, ok, detail, seconds}.
    `progress(step_result)` is called as each finishes, always from the calling thread (so it is safe to draw on screen)."""
    import time as _time
    tasks = {"prices": lambda: _prices_step(symbol), "news": lambda: _news_step(symbol, name)}
    if kind in FUNDAMENTAL_KINDS:
        tasks["fundamentals"] = lambda: _fundamentals_step(symbol)           # fresh on every search: the saved copy is overwritten

    def run(label: str, fn):
        t0 = _time.time()
        try:
            detail = storage.attempt(symbol, f"lookup: {label}", lambda: _attempt(fn))
            return {"step": label, "ok": True, "detail": detail, "seconds": round(_time.time() - t0, 3)}
        except Exception as exc:
            return {"step": label, "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": round(_time.time() - t0, 3)}

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for fut in as_completed([pool.submit(run, label, fn) for label, fn in tasks.items()]):
            r = fut.result()
            results.append(r)
            if progress:
                progress(r)
    return results


# ---------------------------------------------------------------- numbers

def price_facts(df: pd.DataFrame) -> dict:
    if len(df) < 2:
        return {}
    last, prev = df.iloc[-1], df.iloc[-2]
    year = df.tail(250)
    hi, lo = float(year["high"].max()), float(year["low"].min())
    close = float(last["close"])
    out = {"as_of": df.index[-1].strftime("%d %b %Y"), "open": float(last["open"]), "close": close, "prev_close": float(prev["close"]),
           "change_pct": (close / float(prev["close"]) - 1) * 100, "high52": hi, "low52": lo,
           "pos52": (close - lo) / (hi - lo) if hi > lo else None}
    if len(df) > 250:
        out["return1y"] = close / float(df["close"].iloc[-251]) - 1
    peak = year["close"].cummax()
    out["max_drawdown1y"] = float((year["close"] / peak - 1).min())
    return out


def holding_stats(close: pd.Series) -> list[dict]:
    """For every starting day in this instrument's own history: what happened if you held for N trading days.
    Looks backwards only. [{horizon, days, windows, positive, median, bad_case}]; bad_case is the 10th-percentile outcome."""
    rows = []
    for label, n in HORIZONS.items():
        if len(close) < n + 120:
            continue
        fwd = (close.shift(-n) / close - 1).dropna()
        rows.append({"horizon": label, "days": n, "windows": len(fwd), "positive": float((fwd > 0).mean()),
                     "median": float(fwd.median()), "bad_case": float(fwd.quantile(0.10))})
    return rows


def paid_off_often_enough(s: dict) -> bool:
    """Did holding for this long, started on a random day in the past, work out well enough to name it as a holding period?
    `s` is one row of holding_stats(): {horizon, days, windows, positive, median, bad_case}, where `positive` is the share of start days
    that ended in profit, `median` the middle outcome and `bad_case` the 1-in-10 worst outcome (all fractions, e.g. 0.6 = 60%).
    TODO(human): decide your own bar. The default below only asks for a majority of profitable holds and a positive middle outcome.
    """
    return s["positive"] >= 0.60 and s["median"] > 0


def choose_holding(stats: list[dict], quality: float | None, n_flags: int, trend: str | None) -> dict:
    """The time frame this instrument's own history favours, as {range, why: [reasons]}. A description of past data, not a forecast."""
    why: list[str] = []
    if not stats:
        return {"range": "not enough history", "why": ["Less than about a year of price history is stored, too little to show how long holding has needed to pay off."]}
    ok = [s for s in stats if paid_off_often_enough(s)]
    if ok:
        first = ok[0]
        rng = f"about {first['horizon']}" if len(ok) == 1 else f"about {first['horizon']} to {ok[-1]['horizon']}"
        why.append(f"In its own history, holding for {first['horizon']} ended in profit {first['positive']:.0%} of the time (median {first['median']:+.1%}).")
    else:
        best = max(stats, key=lambda s: s["positive"])
        rng = "no period stands out"
        why.append(f"No holding period ended in profit even 60% of the time; the best was {best['horizon']} at {best['positive']:.0%}.")
    if quality is not None and quality < 45:
        why.append("The business health score is weak, so a shorter, closely watched holding fits the evidence better than a long one.")
    elif quality is not None and quality >= 65:
        why.append("The business health score is strong, which supports a longer holding if you choose to buy.")
    if n_flags >= 2:
        why.append(f"{n_flags} warnings were raised, so check them before settling on any time frame.")
    if trend == "downtrend":
        why.append("The price is currently in a falling trend; history over the same windows does not guarantee it turns.")
    return {"range": rng, "why": why}


def gauges(rows: list[dict], kind: str) -> list[dict]:
    """Stored fundamentals -> display rows in everyday words, with a 0..1 bar and a Strong/Okay/Weak word where the scoring table
    has a 'bad' and a 'good' mark for that number."""
    rules = fundamentals.RULES_BY_KIND.get(kind if kind in ("bank", "reit") else "operating", {})
    by = {r["metric"]: r for r in rows}
    for label in ("sales", "profit", "eps"):                       # the 'all years' growth repeats a 3/5/10-year figure when history is short
        allv = by.get(f"{label}_cagr_all")
        if allv and any(by.get(f"{label}_cagr_{n}y", {}).get("value") == allv["value"] for n in (3, 5, 10)):
            del by[f"{label}_cagr_all"]
    out = []
    for name, meta in assistant.METRICS.items():
        r = by.pop(name, None)
        if not r or name == "history_years":
            continue
        group, label, unit, why = meta
        frac = fundamentals._unit(r["value"], rules[name][1], rules[name][2]) if name in rules else None
        word, colour = assistant.verdict(frac)
        out.append({"metric": name, "group": assistant.GROUPS_plain.get(group, group), "label": assistant.LABELS.get(name, label),
                    "value_text": assistant.format_value(r["value"], unit), "frac": frac, "word": word, "colour": colour,
                    "period": assistant.friendly_period(r["basis"], r.get("computed_at", "")), "help": why})
    return out


# ---------------------------------------------------------------- the two paths: different questions, not mirror images

def _q(question: str, light: str, answer: str, help_: str = "", strength: int = 1) -> dict:
    """light: 'pro' = supports the action of that path, 'con' = argues against it, 'neutral' = information only.
    strength: 2 when the data is clearly one-sided (the screen shades it darker), 1 when it only leans that way."""
    return {"q": question, "light": light, "answer": answer, "help": help_, "strength": strength if light != "neutral" else 0}


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _tone_counts(heads: list[dict]) -> tuple[int, int]:
    tones = [h["tone"] for h in heads]
    return tones.count("positive"), tones.count("negative")


def buy_view(facts: dict, snap: dict, kind: str, quality: dict, flags: list[str], metrics: dict, heads: list[dict]) -> list[dict]:
    """What someone thinking of BUYING wants to know: is it good, is the price fair, which way is it heading, what could go wrong."""
    out: list[dict] = []
    score = quality.get("score")
    if kind in FUNDAMENTAL_KINDS and score is not None:
        word = "strong" if score >= 65 else "okay" if score >= 45 else "weak"
        good = []
        if metrics.get("roe", 0) >= 0.15:
            good.append(f"earns a good profit on the owners' money ({metrics['roe']:.0%} a year)")
        if "debt_equity" in metrics and metrics["debt_equity"] <= 0.3:
            good.append("owes very little")
        if metrics.get("sales_cagr_all", 0) >= 0.10:
            good.append(f"has grown its sales about {metrics['sales_cagr_all']:.0%} a year")
        if metrics.get("distribution_yield", 0) >= 0.06:
            good.append(f"pays out about {metrics['distribution_yield']:.1%} of its price each year")
        answer = f"Its health score is {score:.0f} out of 100, which is {word}."
        if good:
            answer += " It " + _join(good) + "."
        if flags:
            answer += " Things to check: " + " ".join(assistant.flag(f) for f in flags)
        strong = (score >= 80 and not flags) or score < 35 or len(flags) >= 3
        out.append(_q("Is it a good business?", "pro" if score >= 65 and not flags else "con" if score < 45 or len(flags) >= 2 else "neutral", answer,
                      assistant.TERM_HELP["health"], 2 if strong else 1))
    pos, pe = facts.get("pos52"), metrics.get("pe_vs_own_history")
    parts = []
    if pos is not None:
        parts.append(f"Today's price is {pos:.0%} of the way from its 1-year low (₹{facts['low52']:,.0f}) to its 1-year high (₹{facts['high52']:,.0f}).")
    if pe is not None and abs(pe) >= 0.05:
        parts.append(f"For each ₹1 of yearly profit you would pay {abs(pe):.0%} {'more' if pe > 0 else 'less'} than people usually have paid for this company.")
    if parts:
        dear = (pos is not None and pos >= 0.9) or (pe is not None and pe >= 0.25)
        cheap = (pos is not None and pos <= 0.3) or (pe is not None and pe <= -0.2)
        very = (pos is not None and (pos >= 0.97 or pos <= 0.1)) or (pe is not None and abs(pe) >= 0.4)
        out.append(_q("Is the price fair?", "con" if dear else "pro" if cheap else "neutral", " ".join(parts), assistant.TERM_HELP["price_fair"], 2 if very else 1))
    trend, rsi = snap.get("trend"), snap.get("rsi14")
    if trend:
        say = {"uptrend": "Over the last few months the price has been climbing: it is above its recent and yearly averages.",
               "downtrend": "Over the last few months the price has been sliding: it is below its recent and yearly averages."}.get(trend, "The price has been moving sideways, with no clear direction.")
        light = {"uptrend": "pro", "downtrend": "con"}.get(trend, "neutral")
        if rsi is not None and rsi > 70:
            say, light = say + " It also rose very quickly in the last few weeks, and fast rises often pause.", "con"
        elif rsi is not None and rsi < 30:
            say += " It also fell very quickly lately, which sometimes bounces, though falls can continue."
        firm = snap.get("strength") == "strong" or (rsi is not None and (rsi > 80 or rsi < 20))
        out.append(_q("Which way is the price heading?", light, say, assistant.TERM_HELP["trend"], 2 if firm else 1))
    risks = []
    vol, dd = snap.get("volatility_pct"), facts.get("max_drawdown1y")
    if vol is not None and vol > 4:
        risks.append(f"the price jumps around a lot (about {vol:.1f}% in a day)")
    if dd is not None and dd < -0.35:
        risks.append(f"at its worst this year the price was {abs(dd):.0%} below its high")
    if flags:
        risks.append(f"{len(flags)} warning{'s' if len(flags) > 1 else ''} about the business (see the first question)")
    pos_n, neg_n = _tone_counts(heads)
    if neg_n > pos_n:
        risks.append(f"more of the latest headlines read bad than good ({neg_n} bad, {pos_n} good)")
    if vol is not None or dd is not None:
        out.append(_q("What could go wrong?", "con" if risks else "pro",
                      ("Worth knowing: " + _join(risks) + ".") if risks else "Nothing unusual stood out: the price moves are moderate and no warnings were found.",
                      assistant.TERM_HELP["swing"], 2 if len(risks) >= 3 else 1))
    return out


def sell_view(facts: dict, snap: dict, kind: str, quality: dict, flags: list[str], metrics: dict, heads: list[dict], stats: list[dict]) -> list[dict]:
    """What someone thinking of SELLING (or already holding) wants to know: has it run up, is it turning, is something wrong,
    what would I give up, what does selling cost, what does a bad stretch look like."""
    out: list[dict] = []
    r1, pos = facts.get("return1y"), facts.get("pos52")
    if r1 is not None or pos is not None:
        if (r1 is not None and r1 > 0.20) or (pos is not None and pos >= 0.85):
            move = (f"up {r1:.0%}" if r1 > 0.02 else f"down {abs(r1):.0%}" if r1 < -0.02 else "about the same") if r1 is not None else "close to its highest"
            ans = (f"Over the past year the price is {move}" if r1 is not None else "The price is") + (" and sits near its 1-year high" if pos is not None and pos >= 0.85 else "") + \
                ". If you bought lower, a good part of your gain is already in hand."
            light = "pro"
        elif r1 is not None and r1 < -0.20:
            ans, light = f"The price is down {abs(r1):.0%} over the past year. If you bought near the start of it, selling now would lock in a loss.", "neutral"
        else:
            ans, light = (f"The price changed {r1:+.0%} over the past year" if r1 is not None else "No big move over the past year") + ": there is no large run-up to cash in.", "neutral"
        out.append(_q("Has it already gone up a lot?", light, ans, assistant.TERM_HELP["year"], 2 if r1 is not None and r1 > 0.5 else 1))
    trend = snap.get("trend")
    if trend:
        ans = {"downtrend": "The price has been sliding over the last few months, below its recent and yearly averages.",
               "uptrend": "The price is still climbing, above its recent and yearly averages."}.get(trend, "The price has been moving sideways, with no clear turn either way.")
        if snap.get("momentum_bias") == "bearish" and trend != "downtrend":
            ans += " Its short-term pull has weakened lately."
        out.append(_q("Is the price turning against it?", {"downtrend": "pro", "uptrend": "con"}.get(trend, "neutral"), ans, assistant.TERM_HELP["trend"],
                      2 if snap.get("strength") == "strong" else 1))
    pos_n, neg_n = _tone_counts(heads)
    score = quality.get("score")
    if kind in FUNDAMENTAL_KINDS and score is not None:
        bad = [assistant.flag(f) for f in flags]
        if score < 45:
            bad.append(f"Its health score is only {score:.0f} out of 100.")
        if neg_n > pos_n:
            bad.append("More of the latest headlines read bad than good.")
        out.append(_q("Is something wrong with the business?", "pro" if bad else "con",
                      " ".join(bad) if bad else f"Nothing alarming: its health score is {score:.0f} out of 100 and no warnings were raised.", assistant.TERM_HELP["health"],
                      2 if (bad and (score < 35 or len(flags) >= 2)) or (not bad and score >= 80) else 1))
    elif neg_n > pos_n:
        out.append(_q("Is something wrong?", "pro", "More of the latest headlines read bad than good.", assistant.TERM_HELP["news"]))
    miss = []
    if score is not None and score >= 65:
        miss.append("a business our health check rates strong")
    if trend == "uptrend":
        miss.append("a price that has been climbing")
    if metrics.get("distribution_yield", 0) >= 0.04:
        miss.append(f"a payout of about {metrics['distribution_yield']:.1%} of the price each year")
    out.append(_q("What would you give up by selling?", "con" if miss else "neutral",
                  ("You would be giving up " + _join(miss) + ".") if miss else "Nothing in the data stands out as something you would miss."))
    cost = technicals.side_costs("sell") * technicals.ORDER_VALUE
    out.append(_q("What does selling cost?", "neutral",
                  f"Selling ₹{technicals.ORDER_VALUE:,.0f} of this costs about ₹{cost:,.0f} in charges ({cost / technicals.ORDER_VALUE:.2%}). Tax on any profit is extra: "
                  "shares held less than a year are taxed at a higher rate than shares held longer, so check the current rates.", assistant.TERM_HELP["cost"]))
    pick = next((s for s in stats if s["horizon"] == "3 months"), stats[0] if stats else None)
    if pick:
        out.append(_q("What does a bad stretch look like?", "neutral",
                      f"On about 1 in every 10 past starting days, holding for {pick['horizon']} ended {abs(pick['bad_case']):.0%} {'lower' if pick['bad_case'] < 0 else 'higher'} or worse. "
                      f"On half of them it did better than {pick['median']:+.0%}.", assistant.TERM_HELP["bad"]))
    return out


GENERIC_NAME_WORDS = {"limited", "ltd", "india", "indian", "the", "company", "corporation", "corp", "and", "of", "industries", "technologies",
                      "technology", "services", "bank", "finance", "financial", "holdings", "group", "enterprises", "international", "pvt", "private"}


def about_company(title: str, symbol: str, name: str) -> bool:
    """Google News also returns pieces about other companies that share a word or a page: keep a headline only if it names this one
    (a distinctive word of its name, or its ticker)."""
    words = [w for w in re.findall(r"[a-z0-9&]+", name.lower()) if len(w) >= 3 and w not in GENERIC_NAME_WORDS]
    t = title.lower()
    return any(re.search(rf"\b{re.escape(w)}", t) for w in words) or re.search(rf"\b{re.escape(symbol.lower())}\b", t) is not None


def headlines(symbol: str, limit: int = NEWS_ONE_LINERS, name: str = "") -> list[dict]:
    df = news_view(symbol, 40)
    seen, out = set(), []
    for r in df.itertuples():
        title = r.title.rsplit(" - ", 1)[0]                          # Google appends " - Publisher" to the title
        key = " ".join(title.lower().split())                        # the same story from two publishers counts once
        if key in seen or (name and not about_company(r.title, symbol, name)):
            continue
        seen.add(key)
        out.append({"title": title, "source": r.source, "published": r.published, "tone": news.baseline_sentiment(title), "url": r.url})
        if len(out) == limit:
            break
    return out


# ---------------------------------------------------------------- the next 2 market days

def _kind_note(kind: str, name: str) -> str:
    """The card's one-line 'what is this'. A gold or silver ETF holds the metal, not a basket of companies."""
    metal = next((m for m in ("gold", "silver") if m in (name or "").lower()), None)
    if kind == "etf" and metal:
        return (f"This is a fund that trades on the exchange like a share. One unit holds {metal} (physical {metal} kept in a vault), so its "
                f"price follows the {metal} price in rupees. It has no profit or debt of its own, so company health numbers are not shown.")
    return KIND_NOTES.get(kind, "")


def _quiet(fn, empty):
    """fn() or `empty` when it fails: NSE's extra figures never stop the card."""
    try:
        return fn()
    except Exception:
        return empty


def nse_view(symbol: str, close, kind: str = "stock") -> tuple[dict, dict | None]:
    """NSE's own figures for the card: official close vs Yahoo, delivery %, FII/DII holding by quarter, and the market's FII/DII flows.
    Display only; any that fails is left out."""
    from stock_research import nse_data
    sym = symbol.upper().removesuffix(".NS")
    view = {"price": _quiet(lambda: nse_data.price_check(sym, close), None),
            "delivery": _quiet(lambda: nse_data.delivery(sym), None),
            "holding": [], "insiders": None, "effect": None}
    if kind in COMPANY_KINDS:
        view["holding"] = _quiet(lambda: nse_data.holding(sym, 12), [])
        view["insiders"] = _quiet(lambda: nse_data.insiders(sym), None)
        view["effect"] = _quiet(lambda: nse_data.institution_effect(view["holding"], close), None)
    return view, _quiet(nse_data.market_flows, None)


def _start_reading(symbols: list[str]) -> bool:
    from stock_research import reading
    return reading.start(symbols)


def reading_view(symbol: str, kind: str) -> dict:
    """The saved news-and-filings reading for a company, and whether it is being read now; starts a reading in the background.
    Display only."""
    if kind not in COMPANY_KINDS:
        return {"reading": None, "reading_running": False}
    from stock_research import reading
    _quiet(lambda: _start_reading([symbol]), False)
    return {"reading": _quiet(lambda: reading.latest(symbol), None),
            "reading_running": _quiet(lambda: reading.status().get("current") == symbol, False)}


def new_figures(card: dict, symbol: str, df) -> None:
    """Cash against profit, P/E today and past, and the holding-period range: added to the card, display only.
    Lenders (valued on book value) and trusts get no cash against profit; funds and trusts get no P/E."""
    from stock_research import fundamentals, nse_data, price_range
    kind, close = card.get("kind"), df["close"]
    card["range"] = _quiet(lambda: price_range.holding_range(close), [])
    company = kind in COMPANY_KINDS
    lender = kind == "bank" or (card.get("value") or {}).get("method") == "pb"
    card["cash_profit"] = _quiet(lambda: fundamentals.cash_vs_profit(symbol), None) if company and not lender else None
    card["pe"] = {"today": _quiet(lambda: nse_data.pe_today(symbol.upper().removesuffix(".NS")), None),
                  "history": _quiet(lambda: fundamentals.pe_history(symbol, df), [])} if company else None


ANNUAL_STALE_DAYS = 90


RETRY_INCOMPLETE_DAYS = 1


def _refresh_annual(symbol: str, today=None) -> int | None:
    """Fetch NSE's yearly results (last 12 years) when never fetched, older than 90 days, or left incomplete a day or more ago (a
    filing that always fails is then tried once a day, not on every view). An empty answer is recorded too. Returns rows saved,
    None when the stored copy was fresh, and 0 on any error (Coffee Can is then not known; the analysis goes on)."""
    from datetime import date, datetime
    from stock_research import annual_results
    try:
        last = annual_results.last_fetch(symbol)
        if last:
            age = ((today or date.today()) - datetime.fromisoformat(last["at"]).date()).days
            if age <= (ANNUAL_STALE_DAYS if last["complete"] else RETRY_INCOMPLETE_DAYS - 1):
                return None
        return annual_results.fetch(symbol, years=12)
    except Exception:
        return 0


def analyse_listed(symbol: str, name: str, kind: str, info: dict | None = None, progress=None) -> dict:
    """Fetch (in parallel), then build the card. Never raises for a failed source: that step is listed in card['steps'] instead."""
    steps = fetch(symbol, name, kind, progress)
    df = market_data.load_prices(symbol)
    if df.empty:
        raise ValueError(f"No price history could be loaded for {symbol}. " + "; ".join(f"{s['step']}: {s['detail']}" for s in steps if not s["ok"]))
    facts = price_facts(df)
    snap = technicals.snapshot(df) if len(df) >= 210 else {}
    rows, quality, flags, sector = [], {}, [], ""
    if kind in FUNDAMENTAL_KINDS:
        sector = {"reit": "REIT", "bank": "Banking"}.get(kind) or fundamentals.load_info(symbol).get("sector") or "Unknown"
        try:
            manual = fundamentals.load_manual(fundamentals.MANUAL_CSV)
            if kind == "bank":
                _add_bank_quality(symbol, manual)
            res = fundamentals.analyse_stock(symbol, sector, manual)
            rows, quality, flags = res["metrics"], res["quality"], res["red_flags"]
        except Exception as exc:
            steps.append({"step": "scores", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
    metrics = {r["metric"]: r["value"] for r in rows}
    heads = headlines(symbol, name=name)
    stats = holding_stats(df["close"])
    card = {
        "symbol": symbol, "name": name, "kind": kind, "sector": sector, "facts": facts, "snap": snap,
        "gauges": gauges(rows, kind), "quality": quality, "flags": flags,
        "headlines": heads, "buy": buy_view(facts, snap, kind, quality, flags, metrics, heads),
        "sell": sell_view(facts, snap, kind, quality, flags, metrics, heads, stats),
        "stats": stats, "holding": choose_holding(stats, quality.get("score"), len(flags), snap.get("trend")),
        "note": _kind_note(kind, name), "steps": steps, "made": date.today().isoformat(), "metrics": metrics,
    }
    if kind in FUNDAMENTAL_KINDS:                       # fair value from cash flows (valuation.py), before the decision panel uses it
        from stock_research import valuation
        try:
            from stock_research import verdict as _vd
            cyc = bool(_vd.CYCLICAL.search(f"{sector} {valuation._nse_industry(symbol)}"))     # valued mid-cycle, not on its peak years
            card["value"] = valuation.fair_value(symbol, float(df["close"].iloc[-1]), kind, cyclical=cyc)
        except Exception as exc:
            card["value"] = None
            steps.append({"step": "fair value", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
        from stock_research import checklists           # Buffett's rules on the same numbers; Coffee Can on NSE's yearly filings
        if kind in ("stock", "bank") and _refresh_annual(symbol) == 0:
            steps.append({"step": "yearly results (NSE)", "ok": False, "detail": "none saved: Coffee Can not known", "seconds": 0})
        try:
            card["checklists"] = checklists.run(symbol, kind, card.get("value"))
        except Exception as exc:
            card["checklists"] = None
            steps.append({"step": "investor checklists", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
    from stock_research import verdict                  # the calls: long run (business + price) and up to 6 months (recent strength)
    try:
        from stock_research import valuation as _v
        card["industry"] = _v._nse_industry(symbol)
    except Exception:
        card["industry"] = ""
    try:
        card["verdict"] = verdict.decide(card)
    except Exception as exc:
        card["verdict"] = None
        steps.append({"step": "verdict", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
    close = df["close"]
    card["return_6m"] = float(close.iloc[-1] / close.iloc[-verdict.DAYS_6M - 1] - 1) if len(close) > verdict.DAYS_6M else None
    try:
        card["short"] = None
        if kind in verdict.KINDS:                       # funds and trusts get no 6-month call
            from stock_research import scanner
            try:
                card["in_universe"] = symbol in {m["symbol"] for m in scanner.members("nifty200")}
            except Exception:
                card["in_universe"] = None
            card["short"] = verdict.short_decide(card, verdict.universe_returns(), verdict.ASOF.get("nifty200"))
            card["three"] = verdict.three_decide(card["short"])          # follows the 6-month ranking, held 3 months
            if err := verdict.LAST_ERROR.get("nifty200"):        # say it failed, rather than pass it off as "not enough data"
                steps.append({"step": "6-month comparison group", "ok": False, "detail": err, "seconds": 0})
    except Exception as exc:
        card["short"] = None
        steps.append({"step": "6-month verdict", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
    t0 = time.time()
    card["nse"], card["market_flows"] = nse_view(symbol, close, kind)      # display only: added after every call is made
    new_figures(card, symbol, df)
    card.update(reading_view(symbol, kind))
    steps.append({"step": "NSE figures", "ok": card["nse"]["price"] is not None,
                  "detail": "official close, delivery and FII/DII" if card["nse"]["price"] else "not available now", "seconds": time.time() - t0})
    if kind in ("etf", "bond_fund", "reit"):           # funds and trusts on the exchange: their own rules, the same kind of answer
        from stock_research import allocation, fixed_income
        try:
            card["turnover"] = float((df["close"] * df["volume"]).tail(60).mean()) if "volume" in df else None
            card["etf"] = market_data.etf_nav(symbol) if kind != "reit" else None
            if kind == "reit":
                g = fixed_income.gsec_yield()
                card["verdict"] = verdict.reit_decide(card, g[0] if g else None)
            else:
                card["verdict"] = verdict.etf_decide(card, verdict.universe_returns())
            card["size"] = allocation.in_shares(allocation.size_etf(symbol, card["verdict"], allocation.profile(), kind=kind),
                                                float(df["close"].iloc[-1]))
        except Exception as exc:
            card["verdict"] = card["size"] = None
            steps.append({"step": "verdict", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
    elif card.get("verdict"):                           # how much: a share of your investable money, capped by what you hold
        from stock_research import allocation
        try:
            raw_sector = fundamentals.load_info(symbol).get("sector") or ""   # the same sector My holdings is grouped by
            card["size"] = allocation.in_shares(allocation.size_share(symbol, raw_sector, (card.get("short") or {}).get("call"),
                                                                      card["verdict"]["call"], allocation.profile()),
                                                float(df["close"].iloc[-1]))              # whole shares: you cannot buy part of one
        except Exception as exc:
            card["size"] = None
            steps.append({"step": "how much", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
    if kind in ("stock", "bank", "reit"):               # official filings from NSE (once a day), read and indexed for questions
        t0 = time.time()
        try:
            if any(v == "added" for v in news.ingest_folder(symbol).values()):     # your own PDFs in data/filings/<SYMBOL>/
                llm.embed_pending()
            off = news.fetch_official(symbol, progress=lambda m: progress and progress({"step": "official filings", "ok": True, "detail": m, "seconds": round(time.time() - t0, 3)}))
            card["official"] = off["docs"]
            detail = {"fetched": f"{len(off['added'])} new document(s) read", "cached": "already read today", "off": "turned off in config.py"}[off["status"]]
            steps.append({"step": "official filings (NSE)", "ok": not off["failed"], "detail": detail + (f"; failed: {'; '.join(off['failed'])}" if off["failed"] else ""),
                          "seconds": round(time.time() - t0, 3)})
        except Exception as exc:
            card["official"] = news.official_docs(symbol)
            steps.append({"step": "official filings (NSE)", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": round(time.time() - t0, 3)})
    if kind != "index":                                 # an index cannot be bought; everything else gets the decision panel
        from stock_research import portfolio
        try:
            try:
                quote = market_data.live_quote(symbol)             # today's bars when the market is open, else the last session's
            except Exception:
                quote = None
            card["quote"] = {k: v for k, v in quote.items() if k != "bars"} if quote else None
            if not card.get("verdict"):                 # company shares are decided by verdict.py; the chart engine only serves funds and trusts
                card["setup"] = portfolio.share_setup(card, df=df, quote=quote)
        except Exception as exc:                        # the card still works without it
            steps.append({"step": "decision panel", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": 0})
        from stock_research import ledger
        t0 = time.time()
        try:                                            # the calls shown go into the ledger, to be checked when they fall due
            if card.get("verdict"):
                ledger.record_calls(symbol, float(df["close"].iloc[-1]), card.get("short"), card["verdict"], three=card.get("three"))
                card["backtest"] = None
            else:                                       # funds and trusts: the chart engine's calls, and its replay on this one's past
                ledger.record_share(card.get("setup"))
                card["backtest"] = ledger.backtest_cached(symbol, df)
            steps.append({"step": "track record", "ok": True, "detail": "", "seconds": round(time.time() - t0, 3)})
        except Exception as exc:
            card["backtest"] = None
            steps.append({"step": "track record", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:100]}", "seconds": round(time.time() - t0, 3)})
    return card


def card_lines(card: dict) -> list[str]:
    """The card as plain facts for the chat model, so follow-up questions match what is on screen."""
    v, sv = card.get("verdict"), card.get("short")
    out = ([f"6-month verdict (Python rules): {sv['call']}" + (f", hold {sv['hold']}" if sv.get("hold") else "") + (f"; {sv['exit']}" if sv.get("exit") else "") + "."]
           + [f"6-month reason: {r}" for r in sv["reasons"]] if sv else [])
    if card.get("size"):
        out.append(f"How much (Python rules): {card['size']['line']}. " + " ".join(card["size"]["reasons"]))
    out += ([f"Verdict (Python rules): {v['call']}" + (f", hold {v['hold']}" if v.get("hold") else "") + (f"; {v['timing']}" if v.get("timing") else "") + "."]
           + [f"Verdict reason: {r}" for r in v["reasons"]] if v else [])
    out += [f"Buying, question '{q['q']}': {q['answer']}" for q in card["buy"]]
    out += [f"Selling, question '{q['q']}': {q['answer']}" for q in card["sell"]]
    out.append(f"Historical holding-period view: {card['holding']['range']}. " + " ".join(card["holding"]["why"]))
    out += [f"Over {s['horizon']}, past holds ended in profit {s['positive']:.0%} of the time, median {s['median']:+.1%}, bad case {s['bad_case']:+.1%}." for s in card["stats"]]
    out += [f"Headline ({h['published']}, {h['source']}): {h['title']}" for h in card["headlines"]]
    if card.get("setup"):
        from stock_research import portfolio
        from stock_research import ledger
        out = (portfolio.setup_lines(card["setup"]) + ledger.backtest_lines(card.get("backtest")) if not card.get("verdict") else []) + out   # the decision first, then how far to trust it
    if card.get("value"):
        from stock_research import valuation
        out = valuation.value_lines(card["value"]) + out
    if card.get("checklists"):
        from stock_research import checklists
        out = out + checklists.checklist_lines(card["checklists"])
    try:                                                  # if you hold this share, the answer can speak to your own lots and their tax
        from stock_research import holdings
        if any(l["kind"] == "share" and l["ident"] == card["symbol"] for l in holdings.lots()):
            rv = holdings.review(signs=False)
            rv["rows"] = [r for r in rv["rows"] if r["lot"]["ident"] == card["symbol"]]
            rv["harvest"]["picks"] = [p for p in rv["harvest"]["picks"] if p["lot"]["ident"] == card["symbol"]]
            out = holdings.holding_lines(rv) + out
    except Exception:
        pass
    return out
