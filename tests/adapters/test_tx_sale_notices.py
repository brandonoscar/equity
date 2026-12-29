"""Texas notices of trustee's sale (made-up people, lenders and numbers)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import duckdb
import pytest

from equity import refresh
from equity.adapters import tx_sale_notices
from equity.adapters.base import Fetched
from equity.adapters.liens import LienAdapter
from equity.adapters.registry import by_source_id
from equity.adapters.tx_sale_notices import clean_name, is_sale_day, notice_row, trustee_notice

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SID = "tx.county_sites.sale_notices"
NUMBERED = """NOTICE OF [SUBSTITUTE] TRUSTEE'S SALE 1. Date, Time, and Place of Sale. Date:
January 05, 2027 Time: 10:00 AM. 3. Instrument to be Foreclosed. The Instrument to be foreclosed is
the Deed of Trust or Contract Lien dated July 07, 2020 and recorded in Document INSTRUMENT NO.
2020-1234 real property records of TEST County, Texas, with JANE TESTOWNER AND JOHN TESTOWNER,
grantor(s) and TEST MORTGAGE LLC, mortgagee. 4. Obligations Secured. Deed of Trust executed by JANE
TESTOWNER, securing the payment of the indebtednesses in the original principal amount of
$123,456.00. TEST BANK, N.A. is the current mortgagee of the note."""
LABELLED = """NOTICE OF SUBSTITUTE TRUSTEE SALE ORIGINAL MORTGAGOR: PAT TESTOWNER, A SINGLE
PERSON ORIGINAL MORTGAGEE: TEST LENDING INC CURRENT MORTGAGEE: Test Servicing LLC MORTGAGE
SERVICER: TEST DEED OF TRUST DATED 2/5/2019, RECORDING INFORMATION: Recorded on 2/7/2019, as
Instrument No. 20190042 that on 2/2/2027, the foreclosure sale will be conducted. The property
is commonly known as 1 Test Lane, Testville, Texas 70000."""


def test_numbered_letter() -> None:
    assert notice_row(NUMBERED) == {
        "sale_kind": "trustee_power_of_sale", "sale_date": "2027-01-05",
        "deed_of_trust_no": "2020-1234", "original_amount": "123456.00",
        "grantors": "JANE TESTOWNER | JOHN TESTOWNER", "mortgagee": "TEST BANK, N.A",
        "prop_line1": None, "prop_city": None, "prop_zip": None,
    }  # fmt: skip


def test_labelled_letter() -> None:
    row = notice_row(LABELLED + " The note matures on March 1, 2049.")
    assert row is not None
    assert (row["sale_date"], row["deed_of_trust_no"]) == ("2027-02-02", "20190042")
    assert (row["grantors"], row["mortgagee"]) == ("PAT TESTOWNER", "Test Servicing LLC")
    assert (row["prop_line1"], row["prop_city"], row["prop_zip"]) == (
        "1 Test Lane", "Testville", "70000")  # fmt: skip


FORM = """NOTICE OF TRUSTEE'S SALE Date: December 8, 2026 Deed of Trust: Date: May 1, 2023
Grantor: JANE TESTOWNER and JOHN TESTOWNER, 1 Test Street, Testville, Texas 70000 Beneficiary: Test
Note, LLC Recorded under Clerk's File No. 20230001. Date of Sale: January 5, 2027."""


@pytest.mark.parametrize(("phrase", "names"), [
    ("Deed of Trust executed by PAT TESTOWNER, Grantor, to A TRUSTEE", "PAT TESTOWNER"),
    ("on 3/4/2020, JANE TESTOWNER AND JOHN TESTOWNER, HUSBAND AND WIFE, as Grantor/Borrower, "
     "executed and delivered that certain Deed of Trust", "JANE TESTOWNER | JOHN TESTOWNER"),
    ("note executed by TESTOWNER RANCH LLC and payable to the order of", "TESTOWNER RANCH LLC"),
    ("GRANTOR: JANE TESTOWNER, P.O. BOX 1, TESTVILLE", "JANE TESTOWNER"),
])  # fmt: skip
def test_ways_a_borrower_is_named(phrase: str, names: str) -> None:
    row = notice_row(f"NOTICE OF TRUSTEE'S SALE January 5, 2027 {phrase}")
    assert row is not None and row["grantors"] == names


def test_date_of_the_form_letter() -> None:
    row = notice_row(FORM)
    assert row is not None
    assert (row["sale_date"], row["grantors"]) == ("2027-01-05", "JANE TESTOWNER | JOHN TESTOWNER")
    # a year misread, or a maturity, far past the sale day is passed over; a near date is not
    assert notice_row(FORM + " due May 2, 2053.") == row
    assert notice_row(FORM + " posted January 9, 2027.") is None


def test_other_papers_give_no_row() -> None:
    assert notice_row("NOTICE OF SHERIFF'S SALE under an ORDER OF SALE, January 5, 2027") is None
    assert notice_row("Notice of Public Hearing on the budget, January 5, 2027") is None
    # a misread sale date is no legal sale day, and the deed's own first Tuesday is not it
    assert notice_row(NUMBERED.replace("January 05", "January 06")) is None


def test_association_sale_is_no_mortgage_sale() -> None:
    row = notice_row(
        "Notice of Trustee Sale WHEREAS, the Declaration recorded on May 1, 2001, designating The "
        'Test Lake Association, Inc. a/k/a The Lake Club (the "Association") to administer it, and '
        "providing for a lien against the lots to secure payment of assessments; WHEREAS, JANE "
        "TESTOWNER and JOHN TESTOWNER are the owners of a lot; File No. 20010001 the trustee will "
        "sell the lot on January 5, 2027."
    )
    assert row is not None and row["sale_kind"] == "hoa"
    assert row["grantors"] == "JANE TESTOWNER | JOHN TESTOWNER"
    assert row["mortgagee"] == "The Test Lake Association, Inc"
    assert row["deed_of_trust_no"] is None  # that number is the declaration's


def test_sale_days() -> None:
    assert is_sale_day(date(2027, 1, 5)) and not is_sale_day(date(2027, 1, 12))
    assert is_sale_day(date(2030, 1, 2))  # January 1, 2030 is a Tuesday
    assert not is_sale_day(date(2027, 1, 6))


@pytest.mark.parametrize(("raw", "name"), [
    ("JANE TESTOWNER, AN UNMARRIED WOMAN", "JANE TESTOWNER"),
    ("Pat Testowner and spouse", "Pat Testowner"),
    ("the referenced property owner", None),
    ("MORTGAGE ELECTRONIC REGISTRATION SYSTEMS, INC", None),
    ("TESTOWNER", None),
])  # fmt: skip
def test_clean_name(raw: str, name: str | None) -> None:
    assert clean_name(raw) == name


def test_trustee_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    assert trustee_notice(b"<html>") == []
    monkeypatch.setattr(tx_sale_notices, "pdf_pages", lambda _c: [""])
    assert trustee_notice(b"%PDF scan") == []
    monkeypatch.setattr(tx_sale_notices, "pdf_pages", lambda _c: [NUMBERED])
    [row] = trustee_notice(b"%PDF text")
    assert len(row["notice_key"]) == 16 and row["sale_date"] == "2027-01-05"


def _lot(n: int, buyer: str) -> list[str]:
    """A developer's two-page notice; the second page repeats a heading."""
    return ["FILED Notice of Substitute Trustee's Sale Date: Nov 9, 2026 Lender: TEST LAND LP "
            "Recording information: A Special Warranty Deed with Vendor's Lien dated June 9, 2020, "
            f"executed by TEST LAND LP to {buyer}, recorded under Clerk's Document No. 2020{n:05d} "
            f"and being further secured by Deed of Trust of even date therewith from {buyer}, to "
            "PAT TESTTRUSTEE, Trustee, recorded. Date of Sale: January 5, 2027",
            "Notice of Sale (continued) the property is sold as is"]  # fmt: skip


def test_a_file_of_a_months_notices_is_split(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = _lot(1, "ANN TESTOWNER") + _lot(2, "BOB TESTOWNER AND CAT TESTOWNER") + ["", ""]
    monkeypatch.setattr(tx_sale_notices, "pdf_pages", lambda _c: pages)
    rows = trustee_notice(b"%PDF text")
    assert [(r["grantors"], r["deed_of_trust_no"], r["mortgagee"]) for r in rows] == [
        ("ANN TESTOWNER", "202000001", "TEST LAND LP"),
        ("BOB TESTOWNER | CAT TESTOWNER", "202000002", "TEST LAND LP")]  # fmt: skip
    assert rows[1]["notice_key"] == rows[0]["notice_key"] + "-2"
    # the same notice twice in a file is one row; a short file is never split
    monkeypatch.setattr(tx_sale_notices, "pdf_pages", lambda _c: _lot(1, "ANN TESTOWNER") * 3)
    assert len(trustee_notice(b"%PDF text")) == 1
    monkeypatch.setattr(tx_sale_notices, "pdf_pages", lambda _c: pages[:4])
    assert len(trustee_notice(b"%PDF text")) == 1


class _Adapter(LienAdapter):
    source_id = "tx.test.sale_notices"
    config = {  # noqa: RUF012
        "source_id": "tx.test.sale_notices", "api": "listing", "parser": "trustee_notice",
        "url": "https://example.test/", "sites": {"test": {
            "county": "Test", "page": "https://example.test/n", "link": r"(?i)\.pdf$",
            "all": True}},
    }  # fmt: skip


def test_every_linked_notice_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tx_sale_notices, "pdf_pages", lambda _c: [NUMBERED])
    names = (b"a 1.pdf", b"a 1.pdf", b"b.pdf", b"c")
    page = b"".join(b'<a href="/%s">x</a>' % n for n in names)
    page += b'<a href="https://other.test/not-this-county.pdf">x</a>'
    seen: list[str] = []

    def get(url: str, *_: Any, **__: Any) -> SimpleNamespace:
        seen.append(url)
        status, body = (404, b"") if url.endswith("b.pdf") else (200, b"%PDF" + url.encode())
        return SimpleNamespace(status=status, url=url, content=page if url.endswith("/n") else body,
                               retrieved_at=datetime.now(UTC))  # fmt: skip

    adapter = _Adapter.__new__(_Adapter)
    adapter._site_links = {}
    adapter.client = SimpleNamespace(get=get)  # type: ignore[assignment]
    rows = adapter.listing_rows("test")
    assert [(r["county"], r["listing_url"]) for r in rows] == [
        ("Test", "https://example.test/a%201.pdf")]  # fmt: skip
    assert seen == ["https://example.test/n", "https://example.test/a%201.pdf",
                    "https://example.test/b.pdf"]  # fmt: skip


def test_recorded_fixture_and_wiring(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    check_contract(by_source_id(SID), files, empty_db)
    f = Fetched(SID, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    rows = [(r.table, r.row) for r in by_source_id(SID)().normalize(f)]
    notices = [r for t, r in rows if t == "instrument"]
    assert [(r["doc_type"], r["jurisdiction"]) for r in notices] == [
        ("NOTICE_OF_SALE", "48097")
    ] * 3
    assert all(
        r["principal_amount"] is None for r in notices
    )  # the original loan is not what is owed
    sales = [r for t, r in rows if t == "forced_sale"]
    assert {(r["sale_type"], r["status"]) for r in sales} == {
        ("trustee_power_of_sale", "scheduled")}  # fmt: skip
    rule = refresh.rule_for(SID, refresh.rules())
    assert rule is not None and rule.mode == "listing"


def test_old_notices_are_left_out_and_association_sales_marked() -> None:
    path = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))[0]
    body = json.loads(path.read_text(encoding="utf-8"))
    body["rows"][0]["sale_date"] = "2016-12-06"
    body["rows"][1]["sale_kind"] = "hoa"
    f = Fetched(SID, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, json.dumps(body).encode(),
                "application/json")  # fmt: skip
    sales = [r.row for r in by_source_id(SID)().normalize(f) if r.table == "forced_sale"]
    assert sorted(s["sale_type"] for s in sales) == ["hoa", "trustee_power_of_sale"]


def _pdf(stream: bytes) -> bytes:
    head = b"%PDF-1.4\n"
    objs = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    )
    body, at = head, []
    for n, obj in enumerate(objs, 1):
        at.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (n, obj)
    table = b"".join(b"%010d 00000 n \n" % a for a in at)
    return (
        body + b"xref\n0 6\n0000000000 65535 f \n%strailer\n<< /Size 6 /Root 1 0 R >>\n"
        b"startxref\n%d\n%%%%EOF" % (table, len(body))
    )


def test_a_map_sheet_is_not_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    letter = b"BT /F 12 Tf 72 700 Td (Notice of Sale) Tj ET"
    assert tx_sale_notices.pdf_text(_pdf(letter)).strip() == "Notice of Sale"
    monkeypatch.setattr(tx_sale_notices, "extract_text", None)  # must not be reached
    lines = b"0 0 m 9 9 l S " * (tx_sale_notices.MAX_PAGE_BYTES // 14 + 1)
    assert tx_sale_notices.pdf_text(_pdf(lines)) == ""
