"""Members of any date: today's Nifty 200 with NSE's changes undone backwards."""

from datetime import date

import pandas as pd

from stock_research import members


def _ch(*rows):
    return pd.DataFrame(rows, columns=["date", "symbol", "action"])


def test_members_are_rebuilt_backwards_from_today():
    ch = _ch(("2024-03-28", "BSE", "add"), ("2025-09-29", "OLD", "remove"))
    today = {"A", "BSE"}
    assert members.members_on(date(2026, 1, 1), today, ch, {}) == {"A", "BSE"}
    assert members.members_on(date(2025, 1, 1), today, ch, {}) == {"A", "BSE", "OLD"}          # before OLD left
    assert members.members_on(date(2024, 1, 1), today, ch, {}) == {"A", "OLD"}                 # before BSE joined


def test_a_change_takes_effect_on_its_date():
    ch = _ch(("2024-03-28", "BSE", "add"))
    assert "BSE" in members.members_on(date(2024, 3, 28), {"BSE"}, ch, {})
    assert "BSE" not in members.members_on(date(2024, 3, 27), {"BSE"}, ch, {})


def test_old_symbols_are_read_under_their_current_name():
    ch = _ch(("2020-01-01", "ZOMATO", "add"))
    assert members.members_on(date(2019, 1, 1), {"ETERNAL"}, ch, {"ZOMATO": "ETERNAL"}) == set()
    assert members.members_on(date(2021, 1, 1), {"ETERNAL"}, ch, {"ZOMATO": "ETERNAL"}) == {"ETERNAL"}


def test_check_flags_a_wrong_size_and_an_impossible_removal():
    ch = _ch(("2024-03-28", "X", "remove"))
    out = members.check({"X"}, [date(2025, 1, 1)], ch, {}, size=(1, 1))
    assert any("still a member" in p["problem"] for p in out)
    ok = members.check({"A"}, [date(2025, 1, 1)], _ch(), {}, size=(1, 1))
    assert ok == [] and members.check({"A", "B"}, [date(2025, 1, 1)], _ch(), {}, size=(1, 1))[0]["problem"].startswith("size")


def test_the_real_file_rebuilds_about_200_members_every_half_year():
    from pathlib import Path
    today = set((Path(__file__).parent / "fixtures" / "nifty200_2026-12-31.txt").read_text().split())
    dates = [date(y, m, 1) for y in range(2017, 2027) for m in (6, 12)]
    assert [p for p in members.check(today, dates) if p["problem"].startswith("size")] == []
    known = {"QUESS", "FRETAIL"}                                                      # one re-entry each not found in the releases
    assert all(any(k in p["problem"] for k in known) for p in members.check(today, []) )


def test_a_demerged_company_is_not_a_member_before_it_existed():
    from pathlib import Path
    today = set((Path(__file__).parent / "fixtures" / "nifty200_2026-12-31.txt").read_text().split())
    assert "TMCV" not in members.members_on(date(2025, 6, 30), today)
    assert "TMCV" not in members.members_on(date(2016, 12, 30), today)
