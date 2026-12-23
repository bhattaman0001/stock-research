import pytest

from stock_research import fixed_income as S


@pytest.mark.parametrize("text, keys", [("Post Office Monthly Income Scheme", ["mis"]), ("ppf account", ["ppf"]), ("Sukanya Samriddhi", ["ssy"]),
                                        ("senior citizen savings scheme", ["scss"]), ("3rd party", []), ("ITC", [])])
def test_names_are_matched_as_whole_words(text, keys):
    assert [s.key for s in S.match_schemes(text)] == keys


def test_just_post_office_lists_every_scheme():
    assert len(S.match_schemes("post office schemes")) == len(S.SCHEMES)


def test_each_scheme_is_worked_out_the_way_it_pays():
    mis = S.analyse_scheme("mis", 100000, 30)
    assert round(mis["periodic"], 2) == 616.67 and mis["maturity"] == 100000 and round(mis["interest"]) == 37000 and round(mis["tax"]) == 11100
    assert round(S.analyse_scheme("td5", 100000)["maturity"]) == 144995                     # matches India Post's own table
    assert S.analyse_scheme("kvp", 50000)["maturity"] == 100000
    ppf = S.analyse_scheme("ppf", 150000, 30)
    assert ppf["invested"] == 2250000 and ppf["tax"] == 0 and 4.0e6 < ppf["maturity"] < 4.1e6


def test_limits():
    with pytest.raises(ValueError, match="at most"):
        S.analyse_scheme("mis", 1000000)
    with pytest.raises(ValueError, match="smallest"):
        S.analyse_scheme("nsc", 500)
