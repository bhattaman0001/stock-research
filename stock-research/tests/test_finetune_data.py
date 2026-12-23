import json

import pytest

from stock_research import finetune_data as fd

GOOD = """**Bottom line:** It pays ₹3,083 a month [F3].

**Key numbers:**
- Pays ₹3,083 every month [F3].

**Watch out:**
- Early closing costs 2% [F9].
"""


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(fd, "OUT_DIR", tmp_path)
    return tmp_path


def test_cases_cover_every_kind_and_are_repeatable():
    a, b = fd.cases(with_funds=False), fd.cases(with_funds=False)
    assert [q for q, _ in a] == [q for q, _ in b]
    kinds = {s["kind"] for _, s in a}
    assert {"scheme", "fd", "bond", "gsec"} <= kinds and len(a) > 100
    assert all(s["notes"] for _, s in a)


def test_funds_are_loaded_and_a_failing_one_is_skipped():
    fake = {"name": "Abc Fund - Direct Plan - Growth", "category": "Debt Scheme - Liquid Fund", "notes": ["Latest NAV ₹10."]}
    rows = fd._fund_cases(__import__("random").Random(1), search=lambda q: 1 / 0 if "nippon" in q else [{"code": 1}], analyse=lambda c: fake)
    assert rows and all(s["kind"] == "fund_debt" for _, s in rows)


def test_the_checks_reject_what_should_not_be_learnt():
    ctx = "[F3] Pays ₹3,083 a month. [F7] slab. [F9] 2% charge."
    assert fd.check(GOOD, ctx) == ""
    assert "not in the fact sheet" in fd.check(GOOD.replace("₹3,083 every", "₹9,999 every"), ctx)
    assert "missing sections" in fd.check(GOOD.replace("**Watch out:**", ""), ctx)
    assert fd.check(GOOD + "\nYou should buy this.", ctx) == "buy/sell wording"
    assert "no fact id" in fd.check(GOOD.replace("costs 2% [F9]", "costs 2%"), ctx)


def test_build_writes_mlx_chat_lines_keeps_rejects_apart_and_resumes(out):
    cases = fd.cases(with_funds=False)[:4]
    answers = iter([GOOD, "no format at all", GOOD, GOOD])
    def teacher(model, msgs):
        yield next(answers)
    stats = fd.build(2, "t", stream=teacher, all_cases=cases, log=lambda *a: None)
    assert stats["kept"] + stats["rejected"] == 2
    lines = [json.loads(line) for name in ("train.jsonl", "valid.jsonl", "rejected.jsonl") if (out / name).exists() for line in (out / name).read_text().splitlines()]
    assert len(lines) == 2 and [m["role"] for m in lines[0]["messages"]] == ["system", "user", "assistant"]
    assert any(line.get("reason") for line in lines)
    again = fd.build(2, "t", stream=teacher, all_cases=cases, log=lambda *a: None)          # resumes: the first two are not redone
    assert again["skipped"] == 2 and again["kept"] + again["rejected"] == 2


def test_more_seeds_give_enough_distinct_cases():
    many = fd.enough_cases(400, with_funds=False)
    assert len(many) >= 520 and len({fd._id(q, s) for q, s in many}) == len(many)
