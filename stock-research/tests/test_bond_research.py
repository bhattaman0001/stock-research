from datetime import date

import pytest

from stock_research import bond_research as br

CARE = """Press Release Navi Finserv Limited (Revised) October 09, 2026
Non-convertible debentures SEBI 500.00 CARE A+; Stable Reaffirmed
Commercial paper RBI 1,700.00 CARE A1+ Reaffirmed
Factors that could lead to negative rating action/downgrade: weak profitability. Policy on Default Recognition.
Rating history: 2023 CARE A; Stable. The secured non-convertible debentures rank first."""
OLD_CARE = "Press Release Navi Finserv Limited September 11, 2023\nCommercial Paper 1,000.00 CARE A1 Reaffirmed. Earlier CARE A; Stable."
SEARCH = ('<a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.careratings.com%2Fupload%2FNavi_Finserv_Limited.pdf&amp;rut=x" '
          "class='result-link'>Navi Finserv Limited - CARE</a>"
          '<a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D1&amp;rut=y" class=\'result-link\'>Navi video</a>'
          '<a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.indiabonds.com%2Fnavi-finserv%2F&amp;rut=z" class=\'result-link\'>Navi Finserv NCD</a>')


def test_search_results_keep_official_pdfs_first_and_drop_video_sites():
    res = br.web_search("Navi Finserv NCD", get=lambda url: (SEARCH.encode(), "text/html"))
    assert [r["url"] for r in res] == ["https://www.careratings.com/upload/Navi_Finserv_Limited.pdf", "https://www.indiabonds.com/navi-finserv/"]
    ranked = br.rank(res[::-1], "Navi Finserv")
    assert ranked[0]["official"] and ranked[0]["pdf"] and ranked[0]["source"] == "CARE (rating agency)" and not ranked[1]["official"]


def test_the_newest_rationale_s_first_rating_counts_not_old_or_short_term_ones():
    docs = [{"text": OLD_CARE, "source": "CARE (rating agency)", "url": "a"}, {"text": CARE, "source": "CARE (rating agency)", "url": "b"}]
    f = br.read_facts(docs)
    assert f["ratings"]["CARE"]["rating"] == "A+" and f["ratings"]["CARE"]["outlook"] == "Stable" and f["ratings"]["CARE"]["date"] == "2026-10-09"
    assert f["warnings"] == [] and "secured" in f["secured"]              # 'could lead to downgrade' and 'default recognition' are boilerplate
    bad = br.read_facts([{"text": CARE + " The rating was downgraded to CARE BBB after delays in debt servicing.", "source": "CARE (rating agency)", "url": "c"}])
    assert bad["warnings"] and br.verdict(bad, None, 0.07)["call"] == "Do not buy"


@pytest.mark.parametrize("rating, ytm, call", [("AAA", 7.9, "Buy"), ("AA", 7.3, "Do not buy"), ("A+", 10.5, "Buy a small part"),
                                               ("A", 8.5, "Do not buy"), ("BBB+", 12.0, "Do not buy")])
def test_the_call_follows_the_rating_and_the_extra_pay_over_the_government(rating, ytm, call):
    facts = {"ratings": {"CARE": {}}, "worst": {"rating": rating, "outlook": "Stable", "source": "CARE", "date": date.today().isoformat()},
             "warnings": [], "secured": ["secured"]}
    assert br.verdict(facts, {"ytm": ytm}, 0.0725)["call"] == call
    assert br.verdict({**facts, "worst": None}, {"ytm": ytm}, 0.0725)["call"] == "Not enough to judge"


def test_research_reads_the_documents_into_the_store_and_writes_a_subject(monkeypatch):
    pages = {"lite.duckduckgo.com": SEARCH.encode(), "careratings.com": CARE.encode(), "indiabonds.com": b"<html><p>Navi Finserv NCD 10.3% May 2028</p>"
             + b" Navi Finserv Limited secured NCD. " * 20 + b"</html>"}
    get = lambda url: (next(v for k, v in pages.items() if k in url), "application/pdf" if url.endswith(".pdf") else "text/html")
    monkeypatch.setattr(br, "text_of", lambda body, ctype, url: body.decode())
    added = []
    monkeypatch.setattr(br.storage, "add_document", lambda *a: added.append(a[0]) or True)
    from stock_research import llm
    monkeypatch.setattr(llm, "embed_pending", lambda embed=None: 3)
    terms = [{"name": "Navi Finserv", "coupon": 10.3, "maturity": "May 2028", "ytm": 10.5, "price": 10035.1, "face": 10000.0, "rating": "A+", "isin": "X"}]
    steps = []
    r = br.research("Navi Finserv NCD May 2028", progress=lambda s, d="": steps.append(s), get=get,
                    search=lambda q, symbol=None, k=2, doc_types=None: [{"text": f"passage about {q}", "title": "CARE", "source": "CARE (rating agency)"}],
                    terms_fn=lambda issuer: terms, gsec_fn=lambda: (0.0725, "2026-12-23"))
    assert set(added) == {"BOND:NAVI_FINSERV"} and len(r["docs"]) == 2 and r["verdict"]["call"] == "Buy a small part"
    assert steps[-1] == "decide" and {"search", "read", "index", "retrieve"} <= set(steps)
    notes = br.subject(r, "Navi Finserv NCD May 2028")["notes"]
    assert "Buy a small part" in notes[0] and any("10.3% coupon" in n for n in notes) and any(n.startswith("From the document") for n in notes)
