import json
from datetime import date

from stock_research import agencies

CARE = json.dumps({"companies": [
    {"companyName": "Navi Finserv Limited", "latestPrDate": "2026-12-17T00:00:00.000Z", "latestPrPdfUrl": "/uploads/CompanyFiles/PR/202612180214_Navi%20Finserv%20Limited.pdf"},
    {"companyName": "Navi Finserv Limited-Securitisation", "latestPrDate": "2026-12-23T00:00:00.000Z", "latestPrPdfUrl": "/uploads/x.pdf"}]})
ICRA = ('<td><a class="linkBlue" target="_blank" href="/Rationale/ShowRationaleReport?Id=145715"> Keertana Finserv Limited: Ratings reaffirmed for NCDs </a></td>'
        '<td><a class="linkBlue" target="_blank" href="/Rationale/ShowRationaleReport?Id=147275"> Keertana Finserv Limited: Rating downgraded for NCDs </a></td>'
        '<td><a class="linkBlue" target="_blank" href="/Rationale/ShowRationaleReport?Id=99"> Other Finserv Limited: Ratings reaffirmed </a></td>')
CRISIL_NAMES = json.dumps([{"value": "Muthoot Finance Limited"}, {"value": "Muthoot Fincorp Limited"}, {"value": "Abc Ltd"}])
CRISIL_DOCS = json.dumps({"docs": [{"heading": "Muthoot Finance Limited:'Crisil AA+/Stable' assigned", "ratingDate": "Mar 24, 2026",
                                    "ratingFileName": "MuthootFinanceLimited_March 24_ 2026_RR_390565.html"}], "numFound": 1})
INDRA_SEARCH = json.dumps({"issuerList": [{"issuerID": "12716", "name": "KEERTANA FINSERV LIMITED (Formerly KEERTANA FINSERV PRIVATE LIMITED)"}]})
INDRA_DETAILS = json.dumps([{"name": "KEERTANA FINSERV LIMITED", "ratingsList": [
    {"instrumentName": "Non-convertible debentures", "amount": "5000", "rating": "IND BBB+ / Stable"},
    {"instrumentName": "Bank loan facilities", "amount": "2000", "rating": "IND BBB+ / Stable"}]}])


def fake(pages):
    def get(url):
        for k, v in pages.items():
            if k in url:
                return v.encode(), "application/json"
        raise AssertionError("unexpected " + url)
    return get


def test_care_gives_the_latest_report_of_the_company_not_its_securitisation_pools():
    docs = agencies.care("Navi Finserv", get=fake({"api/autocomplete": CARE}))
    assert [d["url"] for d in docs] == ["https://www.careratings.com/uploads/CompanyFiles/PR/202612180214_Navi%20Finserv%20Limited.pdf"]
    assert docs[0]["source"] == "CARE (rating agency)" and docs[0]["official"] and docs[0]["pdf"]


def test_icra_gives_the_borrower_s_rationale_pdfs_newest_first():
    docs = agencies.icra("Keertana Finserv", get=fake({"AllRatingRationales": ICRA}))
    assert [d["url"] for d in docs] == ["https://www.icra.in/Rating/GetRationalReportFilePdf?Id=147275", "https://www.icra.in/Rating/GetRationalReportFilePdf?Id=145715"]


def test_crisil_matches_the_exact_company_not_a_namesake():
    docs = agencies.crisil("Muthoot Finance", get=fake({"company_name.json": CRISIL_NAMES, "results.json": CRISIL_DOCS}))
    assert len(docs) == 1 and docs[0]["url"].endswith("MuthootFinanceLimited_March%2024_%202026_RR_390565.html") and "RatingDocs" in docs[0]["url"]


def test_india_ratings_current_ratings_become_a_dated_document_the_reader_understands():
    from stock_research import bond_research
    docs = agencies.india_ratings("Keertana Finserv", get=fake({"GetSearch": INDRA_SEARCH, "GetIssuerDetails": INDRA_DETAILS}), today=date(2026, 12, 24))
    assert len(docs) == 1 and docs[0]["text"].startswith("India Ratings current ratings for KEERTANA FINSERV LIMITED, December 24, 2026")
    f = bond_research.read_facts(docs)
    assert f["ratings"]["India Ratings"]["rating"] == "BBB+" and f["ratings"]["India Ratings"]["outlook"] == "Stable"


def test_one_agency_failing_does_not_stop_the_others():
    def get(url):
        if "careratings" in url:
            raise ConnectionError("down")
        return fake({"AllRatingRationales": ICRA, "company_name.json": "[]", "GetSearch": json.dumps({"issuerList": []})})(url)
    docs, failed = agencies.all_docs("Keertana Finserv", get=get)
    assert len(docs) == 2 and failed == ["CARE"]


def test_pooled_loan_ratings_and_withdrawn_ratings_are_left_out():
    page = ('<a class="linkBlue" href="/Rationale/ShowRationaleReport?Id=300"> Navi Finserv Limited: Rating upgraded for PTCs issued under personal loan securitisation </a>'
            '<a class="linkBlue" href="/Rationale/ShowRationaleReport?Id=200"> Navi Finserv Limited: Ratings reaffirmed for NCDs </a>'
            '<a class="linkBlue" href="/Rationale/ShowRationaleReport?Id=100"> Navi Finserv Limited: Rating Reaffirmed and Withdrawn </a>')
    docs = agencies.icra("Navi Finserv", get=fake({"AllRatingRationales": page}))
    assert [d["url"][-3:] for d in docs] == ["200"]
