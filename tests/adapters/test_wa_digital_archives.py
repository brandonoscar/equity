"""The Washington State Archives land-records adapter against a fake site: year searches,
prefix splits under the display cap, documents grouped by record id, year-dated rows."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters import day_index as di
from equity.adapters import wa_digital_archives as wa
from equity.adapters.base import Fetched
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import ChallengeError, CodeSpec
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.rows import canonical_json

AT = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
BASE = "https://archives.test/"
CONFIG = di.DayIndexConfig(
    platform=wa.PLATFORM, source_id="wa.testcounty.archive_land_records", name="x", state="WA",
    county_name="Test", county_fips="53001", base_url=BASE, first_day=date(2016, 12, 11),
    index_lag_days=90, skip_names=frozenset({"PUBLIC"}),
    codes={"DEED OF TRUST": CodeSpec("DEED_OF_TRUST", "other", "other", None, "DEED OF TRUST"),
           "JUDGEMENT": CodeSpec("JUDGMENT_LIEN", "other", "other", None, "JUDGEMENT")},
    creditor_sides={}, excluded=frozenset({"BIRTH"}), terms={},
)  # fmt: skip
Handler = Callable[[str, str, dict[str, str]], tuple[int, str]]


class FakeSite:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def _answer(self, method: str, url: str, form: dict[str, str]) -> tuple[int, bytes, str]:
        self.calls.append((method, url, form))
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        status, body = self.handler(method, url, form)
        return status, body.encode(), "text/html"

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return self._answer("GET", url, {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()})

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        return self._answer("POST", url, form)


def _adapter(handler: Handler) -> tuple[wa.WADigitalArchives, FakeSite]:
    site = FakeSite(handler)
    cls = type("T", (wa.WADigitalArchives,), {
        "source_id": CONFIG.source_id, "config": CONFIG, "title_id": 7, "record_series_id": 14,
        "party_roles": {"Debtor": "debtor", "Claimant": "creditor", "Grantor": "grantor",
                        "Grantee/Trustee": "other"},
        "code_parties": {"DEED OF TRUST": {"Grantor": "borrower"}}})  # fmt: skip
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def _row(record: str, last: str, first: str, party: str, code: str, year: str = "2025") -> str:
    cells = (
        ("Last Name", last),
        ("First Name", first),
        ("Party Type", party),
        ("Doc Type", code),
        ("Year", year),
        ("County", "Test"),
        ("Legal Description", "LOT 1 TEST SUBDIVISION"),
    )
    tds = "".join(f"<td><a href='/Record/View/{record}' aria-label=\"{k}: {v}\"> {v} </a></td>"
                  for k, v in cells)  # fmt: skip
    return f'<tr class="even">{tds}</tr>'


def _table(rows: list[str], first: int, total: int, capped: bool = False) -> str:
    note = ("<p>Results for this search exceed our maximum display number of 5,000 records.</p>"
            if capped else "")  # fmt: skip
    count = f"Records {first}-{first + len(rows) - 1} of {total}" if rows else ""
    return (
        f"{note}<table><caption>Search results</caption><tr class='sort'><th>x</th></tr>"
        f"{''.join(rows)}<tr><td><span id='pageSummary'> {count} </span></td></tr></table>"
    )


def _site(answers: Mapping[str, list[str]], capped: frozenset[str] = frozenset()) -> Handler:
    """A site whose search for a last-name prefix answers that prefix's rows (all of them,
    or the first 5,000 marked capped)."""
    searches: list[str] = []

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "POST":
            assert url == BASE + "Collections/Search"
            assert (form["TitleID"], form["StartYear"], form["EndYear"]) == ("7", "2025", "2025")
            searches.append(form["LastName"])
            return 200, json.dumps({"Result": True, "Status": "success",
                                    "Redirect": len(searches)})  # fmt: skip
        assert url.startswith(BASE + "Search/ResultsTable/")
        prefix = searches[int(form["id"]) - 1]
        rows = answers.get(prefix, [])
        size, page = int(form["pageSize"]), int(form["page"])
        part = rows[(page - 1) * size : page * size]
        total = wa.ANSWER_CAP if prefix in capped else len(rows)
        return 200, _table(part, (page - 1) * size + 1, total, prefix in capped)

    return handler


def _norm(a: wa.WADigitalArchives, body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(a.source_id, BASE, AT, 200, canonical_json(body), "application/json")
    return [(r.table, dict(r.row)) for r in a.normalize(f)]


def test_reads_a_year_and_groups_party_rows_into_year_dated_documents(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(wa, "PAGE_SIZE", 2)
    rows = [_row("AA01", "TESTOWNER", "ANN", "Grantor", "DEED OF TRUST"),
            _row("AA01", "TESTOWNER BANK", "", "Grantee/Trustee", "DEED OF TRUST"),
            _row("BB02", "TESTOWNER", "BOB", "Debtor", "JUDGEMENT"),
            _row("BB02", "TESTOWNER CO", "", "Claimant", "JUDGEMENT"),
            _row("CC03", "TESTOWNER", "", "Mystery", "WATER")]  # fmt: skip
    a, site = _adapter(_site({"": rows}))
    found = a.search_year(2025)
    assert [c[0] for c in site.calls if not c[1].endswith("robots.txt")] == [
        "POST", "GET", "GET", "GET"]  # one search, three pages of two  # fmt: skip
    assert (found["rows"], found["unresolved"]) == (5, [])
    docs = {d["record_id"]: d for d in found["docs"]}
    assert set(docs) == {"AA01", "BB02", "CC03"}
    assert docs["AA01"]["parties"] == [
        {"name": "TESTOWNER, ANN", "party_type": "Grantor"},
        {"name": "TESTOWNER BANK", "party_type": "Grantee/Trustee"}]  # fmt: skip
    out = _norm(a, {**found, "partial": False})
    years = {r["record_id"]: r for t, r in out if t == "instrument_year"}
    assert {k: (v["recorded_year"], v["doc_type"]) for k, v in years.items()} == {
        "AA01": (2025, "DEED_OF_TRUST"),
        "BB02": (2025, "JUDGMENT_LIEN"),
        "CC03": (2025, "OTHER"),
    }
    roles = {(r["instrument_uid"][-4:], r["role"]) for t, r in out if t == "instrument_year_party"}
    assert roles == {("AA01", "borrower"), ("AA01", "other"), ("BB02", "debtor"),
                     ("BB02", "creditor"), ("CC03", "other")}  # fmt: skip
    issues = sorted(r["issue_code"] for t, r in out if t == "data_issue")
    assert issues == ["unknown_doc_code", "unknown_party_type"]
    assert not [t for t, _ in out if t in ("instrument", "instrument_party")]


def test_splits_a_capped_prefix_and_keeps_names_exactly_the_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(wa, "SPLIT_CHARS", "AB")
    exact = _row("EE01", "A", "ANN", "Grantor", "DEED OF TRUST")
    answers = {
        "": [exact, _row("AA01", "AA", "", "Grantor", "DEED OF TRUST")],
        "A": [exact, _row("AA01", "AA", "", "Grantor", "DEED OF TRUST")],
        "AA": [_row("AA01", "AA", "", "Grantor", "DEED OF TRUST")],
        "B": [_row("BB01", "B", "", "Debtor", "JUDGEMENT")],
        "A[^A-Z0-9]": [_row("AD01", "A&B", "", "Debtor", "JUDGEMENT")],
    }
    a, _ = _adapter(_site(answers, capped=frozenset({"", "A"})))
    found = a.search_year(2025)
    assert {d["record_id"] for d in found["docs"]} == {"EE01", "AA01", "BB01", "AD01"}
    assert found["unresolved"] == []

    monkeypatch.setattr(wa, "MAX_PREFIX", 1)
    b, _ = _adapter(_site(answers, capped=frozenset({"", "A"})))
    capped = b.search_year(2025)
    assert capped["unresolved"] == ["A"]
    out = _norm(b, {**capped, "partial": False})
    assert [r["issue_code"] for t, r in out if t == "data_issue"][:1] == ["search_capped"]


def test_partitions_by_whole_years_and_refuses_other_answers() -> None:
    a, _ = _adapter(lambda m, u, f: (200, "<html>maintenance</html>"))
    assert [p["year"] for p in a.partitions()] == [str(y) for y in range(2016, 2026)]
    with pytest.raises(di.SearchRefused, match="no search id"):
        a.search_year(2025)
    b, _ = _adapter(lambda m, u, f: (200, '{"Redirect": 1}') if m == "POST" else (200, "<p>x"))
    with pytest.raises(di.SearchRefused, match="not a results table"):
        b.search_year(2025)
    assert wa.parse_results(_table([], 1, 0)) == wa.Answer(0, False, [])
    none_found = (' <div class="noSearchResults"> <h6>No search results found.</h6> <p> Not '
                  "finding what you are looking for? </p> </div>")  # fmt: skip
    assert wa.parse_results(none_found) == wa.Answer(0, False, [])
    late = {"year": 2025, "rows": 1, "requests": 2, "unresolved": [], "partial": False,
            "docs": [{"record_id": "ZZ", "code": "JUDGEMENT", "year": "2027", "legal": "",
                      "parties": []}]}  # fmt: skip
    issues = [r["issue_code"] for t, r in _norm(a, late) if t == "data_issue"]
    assert issues == ["recorded_after_retrieval"]


def test_each_county_title_config_is_registered() -> None:
    ids = {c.source_id for c in REGISTRY if issubclass(c, wa.WADigitalArchives)}
    assert {"wa.adams.archive_land_records", "wa.klickitat.archive_land_records"} <= ids
    assert len(ids) == 20 and "wa.cowlitz.archive_land_records" not in ids  # a daily source
    for cls in wa.wa_digital_archives_adapters():
        assert issubclass(cls, wa.WADigitalArchives) and cls.config.state == "WA"
        assert cls.config.base_url == f"https://{wa.ARCHIVE_HOST}/"
    assert dataclasses.is_dataclass(CONFIG)


# The results page's own script, as the archive serves it (site key replaced).
LINK_SCRIPT = (
    "<script> { let links = Array.from(document.querySelectorAll('a')); links.forEach(a => { "
    "a.addEventListener('click', function() { grecaptcha.execute('TESTKEY-1_a', "
    '{ action: "detailSearchGridLink" }); }); }); } </script>'
)


def test_allows_only_the_link_click_recaptcha_on_the_archive_results_page() -> None:
    a, _ = _adapter(lambda m, u, f: (200, ""))
    table = _table([_row("AA01", "TESTOWNER", "ANN", "Grantor", "DEED OF TRUST")], 1, 1)
    results = f"https://{wa.ARCHIVE_HOST}{wa.RESULTS_PATH}?id=1&page=1"

    def page(url: str, body: str) -> str:
        return a.page(url, Response(url, 200, body.encode(), "text/html", AT))

    body = LINK_SCRIPT + table
    assert page(results, body) == body
    assert wa.parse_results(page(results, body)) is not None
    refused = [
        ("https://archives.test/Search/ResultsTable/?id=1", body),  # another host
        (f"https://{wa.ARCHIVE_HOST}/Search/Other/?id=1", body),  # another page
        (results, LINK_SCRIPT.replace("detailSearchGridLink", "search") + table),
        (results, body + '<div class="g-recaptcha" data-sitekey="x"></div>'),
        (results, body + "<script src='https://www.google.com/recaptcha/api.js'></script>"),
        (results, LINK_SCRIPT + LINK_SCRIPT + table),  # a second copy is not allowed
    ]
    for url, text in refused:
        with pytest.raises(ChallengeError):
            page(url, text)


@pytest.mark.parametrize(
    ("county", "code", "doc_type", "roles"),
    [
        ("jefferson", "Reconveyance - Full", "RELEASE",
         {"Owner": "borrower", "Beneficiary/Trustee": "other"}),
        ("jefferson", "Reconveyance - Partial", "PARTIAL_RELEASE", {"Owner": "borrower"}),
        ("jefferson", "Statutory Warr. Deed", "DEED", {"Seller": "grantor", "Buyer": "grantee"}),
        ("jefferson", "Statutory Warr Deed", "DEED", {"Seller": "grantor", "Buyer": "grantee"}),
        ("jefferson", "Release Lien", "RELEASE", {"Debtor": "debtor", "Claimant": "creditor"}),
        ("jefferson", "Assignment Deed Of Trust", "ASSIGNMENT",
         {"New Beneficiary": "assignee", "Beneficiary/borrowers": "other"}),
        ("jefferson", "Assignment Of Rent", "ASSIGNMENT_OF_RENTS",
         {"Borrower": "borrower", "Lender": "lender"}),
        ("jefferson", "Lien Federal", "TAX_LIEN_FEDERAL",
         {"Tax Payer": "debtor", "IRS": "creditor"}),
        ("jefferson", "Trustees Sale", "NOTICE_OF_SALE", {"Owner": "other"}),
        ("jefferson", "Lien", "OTHER", {"Debtor": "debtor", "Creditor": "creditor"}),
        ("jefferson", "Homestead", "OTHER", {}),
        ("pacific", "Resign/appt/sub/ Succ Trustee", "SUBSTITUTE_TRUSTEE",
         {"new trustee": "trustee", "beneficiary/old trustee": "other"}),
        ("klickitat", "TRUSTEES SALE", "NOTICE_OF_SALE", {"Public": "other"}),
        ("klickitat", "PARTIAL FULFILLMENT DEED", "DEED",
         {"Grantor": "grantor", "Beneficiary": "grantee"}),
        ("klickitat", "MOBILE HOME TITLE ELIMINATION", "OTHER", {}),
        ("adams", "Notice Of Real Estate Contract", "LAND_CONTRACT", {"Seller": "grantor"}),
        ("adams", "Lien (Employment Security)", "STATUTORY_LIEN",
         {"Debtor": "debtor", "State of Wash. Employment Sec.": "creditor"}),
        ("adams", "Notice Of Federal Tax Lien", "TAX_LIEN_FEDERAL",
         {"Taxpayer": "debtor", "IRS": "creditor"}),
        ("adams", "Assignment Of Deed Of Trust", "ASSIGNMENT",
         {"Assignee": "assignee", "Borrower": "other"}),
        ("adams", "Deed Of Trust", "DEED_OF_TRUST", {"Borrower": "borrower"}),
        ("pacific", "Deed", "DEED", {"seller (signature)": "grantor", "buyer": "grantee"}),
        ("pacific", "Deed Of Trust", "DEED_OF_TRUST",
         {"grantor/trustor": "borrower", "beneficiary/trustee": "other"}),
        ("pacific", "Judgement", "JUDGMENT_LIEN",
         {"defendant/debtor": "debtor", "plaintiff/creditor": "creditor"}),
        ("pacific", "Lien", "OTHER", {"debtor": "debtor", "claimant": "creditor"}),
        ("mason", "Statuatory Warr Deed", "DEED", {"Seller": "grantor", "Buyer": "grantee"}),
        ("mason", "Ntc Of Trustee Sale", "NOTICE_OF_SALE", {"Borrower": "borrower"}),
        ("mason", "Title Elimination", "OTHER", {}),
        ("whatcom", "MODIFICATION OF DEED OF TRUST", "MODIFICATION",
         {"Grantor": "borrower", "Grantee": "lender"}),
        ("okanogan", "Treasurer's Deed", "DEED", {"Treasurer": "grantor", "Buyer": "grantee"}),
        ("spokane", "Resign & Appt Of Successor Trustee", "SUBSTITUTE_TRUSTEE",
         {"New Trustee": "trustee", "Beneficiary": "beneficiary"}),
        ("walla_walla", "Release Of Tax Lien", "RELEASE",
         {"DEBTOR": "debtor", "INTERNAL REVENUE SERVICE": "creditor"}),
        ("walla_walla", "Tax Lien", "OTHER", {}),
        ("whitman", "Warranty/qcd", "DEED", {"GRANTOR": "grantor", "GRANTEE": "grantee"}),
        ("whitman", "Declare Forfeit", "OTHER", {}),
        ("pierce", "SUPPORT ENFORCEMENT LIEN", "STATUTORY_LIEN",
         {"Person lien is against": "debtor", "DSHS": "creditor"}),
        ("pierce", "Sewer Lien", "OTHER", {}),
        ("snohomish", "DEEDS(EXCEPT QCDS)", "DEED", {"GRANTOR": "grantor"}),
        ("thurston", "Dshs Liens", "STATUTORY_LIEN",
         {"Grantor": "debtor", "Grantee": "creditor"}),
        ("clark", "PARTIAL SATISFACTION", "PARTIAL_RELEASE", {}),
        ("lewis", "MODIFICATION DEED TRUST", "MODIFICATION",
         {"GRANTOR": "borrower", "GRANTEE": "lender"}),
        ("grays_harbor", "Transfer of Death Deed", "TRANSFER_ON_DEATH_DEED",
         {"Grantor": "grantor", "Grantee": "grantee"}),
        # Upper-case labels take the role of their mixed-case twins, unless the document says
        # otherwise; two-sided labels and plain signers stay other.
        ("walla_walla", "Warranty Deed", "DEED",
         {"SELLER": "grantor", "PURCHASER": "grantee", "SIGNATURE": "other"}),
        ("walla_walla", "Judgement", "JUDGMENT_LIEN",
         {"DEBTOR": "debtor", "CREDITOR": "creditor", "DEFENDANT": "other"}),
        ("walla_walla", "Deed Of Trust", "DEED_OF_TRUST",
         {"TRUSTEE/LENDER": "other", "SIGNATURE/BORROWER": "other"}),
        ("grays_harbor", "Deed", "DEED", {"SELLER": "grantor", "BUYER": "grantee"}),
        ("grays_harbor", "Deed Of Trust", "DEED_OF_TRUST", {"BUYER": "borrower"}),
        ("grays_harbor", "Notice Of Trustees Sale", "NOTICE_OF_SALE", {"BUYER": "other"}),
        ("grays_harbor", "Federal Tax Lien", "TAX_LIEN_FEDERAL", {"DEBTOR": "debtor"}),
        ("whitman", "Deed Of Trust", "DEED_OF_TRUST",
         {"GRANTOR": "borrower", "GRANTEE/TRUSTEE": "other"}),
        ("whitman", "Resign & Appoint", "OTHER", {"GRANTOR": "other"}),
        ("lewis", "DEED", "DEED", {"GRANTOR": "grantor", "GRANTEE": "grantee"}),
        ("lewis", "RESIGNATION AND APPOINTMENT", "OTHER", {"GRANTOR": "other"}),
        ("snohomish", "DEED OF TRUST", "DEED_OF_TRUST", {"GRANTOR": "borrower"}),
        ("snohomish", "ASSIGNMENT OF DEED OF TRUST", "ASSIGNMENT", {"GRANTOR": "other"}),
        ("snohomish", "QUIT CLAIM DEED", "DEED", {"GRANTOR": "grantor"}),
    ],
)  # fmt: skip
def test_county_labels_load_as_what_the_document_is(
    county: str, code: str, doc_type: str, roles: dict[str, str]
) -> None:
    a = by_source_id(f"wa.{county}.archive_land_records")()
    assert isinstance(a, wa.WADigitalArchives)
    for label, role in (roles or {"Mystery": "other"}).items():
        doc = {"record_id": "AA01", "code": code, "year": "2024", "legal": "",
               "parties": [{"name": "TESTOWNER, ANN", "party_type": label}]}  # fmt: skip
        out = _norm(a, {"year": 2024, "unresolved": [], "docs": [doc]})
        assert [r["doc_type"] for t, r in out if t == "instrument_year"] == [doc_type]
        assert [r["role"] for t, r in out if t == "instrument_year_party"] == [role]
        assert "unknown_doc_code" not in [r.get("issue_code") for _, r in out]
