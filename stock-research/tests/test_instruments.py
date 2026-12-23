from stock_research import market_data


def fake(hits):
    return lambda q: hits


EQ = lambda sym, name, qt="EQUITY": {"symbol": sym, "longname": name, "quoteType": qt}


def test_kinds_are_told_apart():
    c = market_data.classify
    assert c({}, "Nippon India ETF Nifty 50 BeES", "EQUITY") == "etf"
    assert c({}, "ICICI Prudential Bharat 22 ETF", "ETF") == "etf"                 # equity ETF of PSU shares, not a bond fund
    assert c({}, "Nippon India ETF Liquid BeES", "EQUITY") == "bond_fund"
    assert c({}, "Nifty Bank", "INDEX") == "index"
    assert c({"industry": "REIT - Office"}, "Embassy Office Parks", "EQUITY") == "reit"
    assert c({"industry": "Banks - Regional"}, "HDFC Bank", "EQUITY") == "bank"
    assert c({"industry": "Tobacco"}, "ITC Limited", "EQUITY") == "stock"


def test_a_typed_ticker_is_found_directly_even_when_the_name_search_finds_nothing():
    got = market_data.search_listed("TCS", search_fn=fake([]), exists=lambda s: s == "TCS")
    assert [g["symbol"] for g in got] == ["TCS"] and got[0]["exchange"] == "NSE"


def test_a_bse_only_listing_keeps_its_bse_ticker_and_series_map_to_the_nse_ticker():
    hits = [EQ("NXST-RR.NS", "Nexus Select Trust"), EQ("ABCD.BO", "Abcd Industries Ltd")]
    got = {g["symbol"]: g for g in market_data.search_listed("nexus", search_fn=fake(hits), exists=lambda s: False)}
    assert "NXST" in got and got["ABCD.BO"]["exchange"] == "BSE"


def test_the_same_company_on_both_exchanges_is_offered_once_on_nse():
    hits = [EQ("ITC.BO", "ITC Limited"), EQ("ITC.NS", "ITC Limited")]
    got = market_data.search_listed("itc ltd", search_fn=fake(hits), exists=lambda s: False)
    assert [(g["symbol"], g["exchange"]) for g in got] == [("ITC", "NSE")]


def test_foreign_listings_options_and_ordinary_mutual_funds_are_dropped():
    hits = [EQ("AAPL", "Apple"), EQ("TCS230.NS", "opt", "OPTION"), EQ("0P0001.BO", "Some Equity Fund", "MUTUALFUND"), EQ("EMBASSY.NS", "Embassy Office Parks REIT")]
    got = market_data.search_listed("embassy", search_fn=fake(hits), exists=lambda s: False)
    assert [g["symbol"] for g in got] == ["EMBASSY"]


def test_indices_are_kept_in_yahoos_order():
    got = market_data.search_listed("nifty bank", search_fn=fake([EQ("^NSEBANK", "Nifty Bank", "INDEX"), EQ("BANKBEES.NS", "Nippon Bank BeES", "ETF")]), exists=lambda s: False)
    assert [g["symbol"] for g in got] == ["^NSEBANK", "BANKBEES"] and got[0]["kind"] == "index"


def test_a_bare_number_is_tried_only_as_a_bse_code():
    tried = []
    market_data.search_listed("532540", search_fn=fake([]), exists=lambda s: tried.append(s) or False)
    assert tried == ["532540.BO"]


def test_short_text_is_not_searched():
    assert market_data.search_listed("a", search_fn=lambda q: 1 / 0) == []


def test_a_long_phrase_is_never_guessed_as_a_ticker():
    tried = []
    market_data.search_listed("jio-credit-bonds", search_fn=fake([]), exists=lambda s: tried.append(s) or False)
    assert tried == []
    market_data.search_listed("BAJAJ-AUTO", search_fn=fake([]), exists=lambda s: tried.append(s) or False)
    assert tried == ["BAJAJ-AUTO", "BAJAJ-AUTO.BO"]                   # NSE then BSE: a genuine hyphenated ticker is still tried
