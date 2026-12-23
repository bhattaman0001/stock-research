from stock_research import fixed_income as T

PAGE = """<html><body><a>Bond</a><h1>NAVI FINSERV</h1><span>INE342T07684</span><span>YTM</span><b>10.50%</b>
<div>Yield to Maturity</div><div>10.50%</div><div>Coupon 10.30%</div><div>Bond Rating</div><div>A+ (CRISIL)</div>
<div>Interest to be paid</div><div>Monthly</div><div>Maturity</div><div>May 2028</div><div>1y 5m 10d left</div><div>Yield 10.50% · Min. ₹10,000</div>
<script>var x = "Coupon 99%";</script></body></html>"""


def test_a_bond_page_gives_every_term_the_form_needs():
    b = T.parse_bond_page(PAGE, "https://x.test/b")
    assert (b["isin"], b["name"], b["coupon"], b["ytm"], b["rating"], b["agency"], b["freq"], b["maturity"], b["face"]) == \
           ("INE342T07684", "Navi Finserv", 10.3, 10.5, "A+", "CRISIL", 12, "May 2028", 10000.0)
    assert abs(b["years"] - 1.44) < 0.01


def test_the_price_reproduces_the_quoted_yield():
    b = T.parse_bond_page(PAGE)
    y = T.ytm(T.Bond("corporate", b["face"], b["coupon"], b["price"], b["years"], b["freq"]))
    assert abs(y - 0.105) < 0.0005


def test_search_follows_bond_links_and_skips_unreadable_pages():
    pages = {"/search": '<a href="/bonds/AB12/INE342T07684/navi-finserv-limited">x</a><a href="/bonds/CD34/INE000000001/other">y</a>',
             "INE342T07684": PAGE, "INE000000001": "<html>nothing</html>"}
    got = T.find_bond_terms("Navi Finserv", get=lambda u: next(v for k, v in pages.items() if k in u))
    assert [g["isin"] for g in got] == ["INE342T07684"]


def test_ratings_map_onto_the_form_and_the_typed_maturity_picks_the_bond():
    assert [T.rating_choice(r) for r in ("A+", "A-", "AA", "BB+", "D", "SOV", "??")] == ["A+", "A-", "AA", "BBB or below", "BBB or below", "Sovereign (government)", "Not sure"]
    a, b = dict(T.parse_bond_page(PAGE), maturity="Jan 2027", coupon=9.5), T.parse_bond_page(PAGE)
    assert T.best_bond([a, b], "Navi Finserv Ltd. May '28") == 1 and T.best_bond([a, b], "navi 9.5%") == 0 and T.best_bond([a, b], "navi") == 0
