"""Build a fine-tuning dataset for the Ask section: Python makes the fact sheets, a teacher model writes the answers, Python keeps only the good ones.

  1. cases()   : a varied, repeatable set of (question, subject) pairs: every government scheme, fixed deposits, company and government
                 bonds over a grid of terms, and real mutual funds (NAVs from mfapi.in). Amounts, tax slabs and question wording vary.
  2. teacher   : the Ask section's own prompt (chat.build_messages), answered by a strong local model (gemma4 by default), no thinking.
  3. checks    : kept only if every number is in the fact sheet, the required sections are there, every bullet cites a fact,
                 and there is no buy/sell wording. Rejects are kept apart, with the reason, for reading.
  4. output    : data/finetune/train.jsonl and valid.jsonl, one {"messages": [system, user, assistant]} per line: the format
                 mlx_lm.lora reads. Resumable: run it again and it continues where it stopped.

Run:   python -m stock_research.finetune_data --n 400                 (about 35 s an example with gemma4: 400 take about 4 hours)
       python -m stock_research.finetune_data --dry-run --n 5         (print the prompts, call no model)
Train: see the command printed at the end.
"""

import argparse
import hashlib
import json
import random
import time

from stock_research import assistant, config, fixed_income, products

OUT_DIR = config.DATA_DIR / "finetune"
SLABS = [0, 5, 10, 20, 30]

QUESTIONS = {
    "scheme": ["Is this good for regular income after retirement?", "How does this compare with a bank FD?", "What will I actually get after tax?",
               "Is my money safe here and can I take it out early?", "Who is this scheme meant for?", "Is this a good place for my emergency fund?"],
    "fd": ["Is this FD a good idea or is there something better?", "How much do I really earn after tax and rising prices?",
           "Should I lock money here for this many years?", "How does this compare with government schemes?"],
    "bond": ["Is this bond worth the risk compared with an FD?", "What happens if interest rates rise while I hold it?", "What do I really earn after tax?",
             "Who should consider a bond like this?", "What could go wrong with this bond?"],
    "fund": ["Is this fund good for a 10 year goal?", "What does this fund cost me each year?", "How risky is this fund?",
             "Is this fund better than an FD for 3 years?", "How is the gain taxed if I sell?"],
}
FUND_QUERIES = ["parag parikh flexi cap", "nippon india small cap", "hdfc balanced advantage", "uti nifty 50 index", "sbi bluechip",
                "icici prudential liquid", "axis midcap", "hdfc short term debt", "kotak equity hybrid", "mirae asset large cap",
                "quant small cap", "sbi magnum gilt", "motilal oswal nasdaq 100", "aditya birla corporate bond"]


def _scheme_cases(rng: random.Random) -> list[tuple[str, dict]]:
    out = []
    for s in fixed_income.SCHEMES.values():
        for _ in range(3):
            amount = rng.choice([25000, 100000, 300000, 500000, 900000])
            amount = min(amount, s.max_amount or amount)
            if s.how == "monthly":
                amount = rng.choice([1000, 5000, 10000])
            slab = rng.choice(SLABS)
            o = fixed_income.analyse_scheme(s.key, amount, slab)
            out.append((rng.choice(QUESTIONS["scheme"]), {"symbol": None, "name": s.name, "sector": "Government small-savings scheme", "kind": "scheme",
                                                          "amount": amount, "slab": slab, "notes": o["notes"]}))
    return out


def _fd_cases(rng: random.Random, n: int = 30) -> list[tuple[str, dict]]:
    out = []
    for _ in range(n):
        d = fixed_income.Deposit(rng.choice([50000, 100000, 300000, 500000, 1000000]), rng.choice([6.0, 6.5, 6.8, 7.0, 7.25, 7.5, 8.0, 8.5]),
                             rng.choice([1, 2, 3, 5]), rng.choice([4, 4, 12, 1]), rng.choice(SLABS), rng.choice([4.0, 5.0, 6.0]))
        o = fixed_income.analyse_deposit(d)
        out.append((rng.choice(QUESTIONS["fd"]), {"symbol": None, "name": "Fixed deposit", "sector": "Bank deposit", "kind": "fd",
                                                  "amount": d.amount, "slab": d.tax_pct, "notes": o["notes"]}))
    return out


def _bond_cases(rng: random.Random, n: int = 60) -> list[tuple[str, dict]]:
    out = []
    for _ in range(n):
        kind = rng.choice(["corporate"] * 4 + ["gsec", "sdl", "taxfree"])
        rating = "Sovereign (government)" if kind in ("gsec", "sdl") else rng.choice(["AAA", "AA+", "AA", "AA-", "A+", "A", "BBB or below"])
        face = 100.0 if kind in ("gsec", "sdl") else rng.choice([1000.0, 10000.0, 100000.0])
        coupon = {"gsec": 7.1, "sdl": 7.4, "taxfree": 6.0}.get(kind) or {"AAA": 7.6, "AA+": 8.2, "AA": 8.8, "AA-": 9.4, "A+": 10.2, "A": 11.0}.get(rating, 12.5)
        coupon = round(coupon + rng.choice([-0.3, 0, 0.25, 0.5]), 2)
        years = rng.choice([0.5, 1.4, 2, 3, 5, 7, 10, 14])
        price = round(face * rng.choice([0.97, 0.99, 1.0, 1.003, 1.01, 1.03]), 2)
        b = fixed_income.Bond(kind, face, coupon, price, years, rng.choice([1, 2, 4, 12]) if kind == "corporate" else 2, rating, rng.choice(SLABS), rng.choice([6.5, 7.0, 7.25]))
        try:
            o = fixed_income.analyse_bond(b, {"benchmark": (0.0722, "2026-12-18")})
        except ValueError:
            continue
        out.append((rng.choice(QUESTIONS["bond"]), {"symbol": None, "name": f"{fixed_income.BOND_TYPES[kind]}, {coupon:g}% for {years:g} years, rated {rating}",
                                                    "sector": "Bond", "kind": "gsec" if kind in ("gsec", "sdl") else "bond",
                                                    "amount": price, "slab": b.tax_pct, "notes": fixed_income.bond_notes(o)}))
    return out


def _fund_cases(rng: random.Random, search=None, analyse=None) -> list[tuple[str, dict]]:
    from stock_research import assistant
    out = []
    for q in FUND_QUERIES:
        try:
            hits = (search or products.search_funds)(q)[:2]
            for h in hits:
                f = (analyse or products.analyse_fund)(h["code"])
                for question in rng.sample(QUESTIONS["fund"], 2):
                    out.append((question, {"symbol": None, "name": f["name"], "sector": f"Mutual fund, {f['category']}",
                                           "kind": assistant.kind_of_fund(f["category"]), "notes": f["notes"]}))
        except Exception as exc:                         # one fund that will not load must not stop the build
            print(f"  skipped fund '{q}': {type(exc).__name__}")
    return out


def cases(seed: int = 7, with_funds: bool = True, **fund_kw) -> list[tuple[str, dict]]:
    rng = random.Random(seed)
    out = _scheme_cases(rng) + _fd_cases(rng) + _bond_cases(rng) + (_fund_cases(rng, **fund_kw) if with_funds else [])
    random.Random(seed).shuffle(out)
    return out


def enough_cases(n: int, with_funds: bool = True) -> list[tuple[str, dict]]:
    """Cases from more seeds (other amounts, slabs, terms and wordings) until there are enough for `n` examples plus rejects.
    Funds are only fetched once: their facts do not change with the seed."""
    out = cases(7, with_funds)
    seed, seen = 8, {_id(q, s) for q, s in out}
    while len(out) < n * 1.3 and seed < 40:
        for q, s in cases(seed, with_funds=False):
            if (i := _id(q, s)) not in seen:
                seen.add(i)
                out.append((q, s))
        seed += 1
    return out


def check(answer: str, context: str) -> str:
    """'' when the answer is good enough to learn from, otherwise the reason it is not (the same check the app's self-checking loop uses)."""
    return assistant.check_answer(answer, context)


def _id(question: str, subject: dict) -> str:
    return hashlib.sha1((question + json.dumps(subject["notes"], ensure_ascii=False)).encode()).hexdigest()[:12]


def _done_ids() -> set[str]:
    ids = set()
    for name in ("train.jsonl", "valid.jsonl", "rejected.jsonl"):
        path = OUT_DIR / name
        if path.exists():
            ids |= {json.loads(line)["id"] for line in path.read_text().splitlines() if line.strip()}
    return ids


def build(n: int, teacher: str, valid_share: float = 0.1, dry_run: bool = False, stream=None, all_cases=None, log=print) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    todo = all_cases if all_cases is not None else cases()
    done = _done_ids()
    stats = {"kept": 0, "rejected": 0, "skipped": 0}
    for question, subject in todo:
        if stats["kept"] + stats["rejected"] >= n:
            break
        cid = _id(question, subject)
        if cid in done:
            stats["skipped"] += 1
            continue
        msgs = assistant.build_messages([], question, None, subject)
        if dry_run:
            log(f"--- {cid}\n{msgs[0]['content'][:1500]}...\nUSER: {question}\n")
            stats["kept"] += 1
            continue
        t0 = time.time()
        answer = "".join(assistant.reply([], question, None, teacher, stream=stream, subject=subject))
        reason = check(answer, assistant.last_context)
        row = {"id": cid, "messages": msgs + [{"role": "assistant", "content": answer}]}
        if reason:
            name, stats["rejected"] = "rejected.jsonl", stats["rejected"] + 1
            row["reason"] = reason
        else:
            name = "valid.jsonl" if int(cid, 16) % 100 < valid_share * 100 else "train.jsonl"
            stats["kept"] += 1
        with (OUT_DIR / name).open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        log(f"{stats['kept'] + stats['rejected']}/{n} {'kept' if not reason else 'rejected (' + reason + ')'} · {subject['name'][:50]} · {time.time() - t0:.0f}s")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=400, help="examples to try in this run")
    ap.add_argument("--teacher", default=config.ASK_MODEL, help="model that writes the answers")
    ap.add_argument("--dry-run", action="store_true", help="print the prompts only")
    ap.add_argument("--no-funds", action="store_true", help="skip mutual funds (no internet needed)")
    a = ap.parse_args()
    stats = build(a.n, a.teacher, dry_run=a.dry_run, all_cases=enough_cases(a.n, with_funds=not a.no_funds))
    print(f"\nKept {stats['kept']}, rejected {stats['rejected']}, already done {stats['skipped']}. Files in {OUT_DIR}")
    print("Train a LoRA on qwen2.5 (pip install mlx-lm first):\n"
          f"  mlx_lm.lora --model mlx-community/Qwen2.5-7B-Instruct-4bit --train --data {OUT_DIR} --iters 600 --batch-size 1 "
          "--num-layers 16 --adapter-path data/finetune/adapters")


if __name__ == "__main__":
    main()
