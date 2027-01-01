"""Wisconsin counties' delinquent tax reports (a Microsoft report viewer exported to a workbook):
the page's steps, the groups printed in the report, and the parcel number each row names."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.liens import LienConfigError
from equity.adapters.registry import by_source_id
from tests.adapters.test_liens import _xlsx

HEAD = ["Parcel Number", "Owner(s)", "Site Address", "Tax Description", "Certificate Number",
        "Sale Year", "Real Estate Due", "Specials Due"]  # fmt: skip
NOW = datetime.now(UTC)
SAUK = "wi.sauk.delinquent_taxes"


class Site:
    """The report page, one postback per step, then the export link of the last answer."""

    def __init__(self, book: bytes, *, link: bool = True, status: int = 200) -> None:
        self.book, self.link, self.status = book, link, status
        self.posted: list[dict[str, str]] = []
        self.got: list[str] = []

    def _page(self) -> Response:
        n = len(self.posted)
        url = '"ExportUrlBase":"/Reserved.axd?id=7\\u0026Format="' if self.link and n == 2 else ""
        body = f'<input type="hidden" name="__VIEWSTATE" value="state{n}" /><script>{url}</script>'
        return Response("https://x.test/R.aspx", self.status, body.encode(), "text/html", NOW)

    def get(self, url: str, *_a: Any, **_k: Any) -> Response:
        self.got.append(url)
        if "Reserved.axd" in url:
            return Response(url, 200, self.book, "application/octet-stream", NOW)
        return self._page()

    def post_form(self, url: str, data: dict[str, str]) -> Response:
        self.posted.append(dict(data))
        return self._page()


def _book(*rows: list[str]) -> bytes:
    pad = [""] * (len(HEAD) - 1)
    return _xlsx([["Delinquent Taxes", *pad], ["Sauk County", *pad], HEAD, *rows,
                  ["", "", "", "", "Certificates", "Year", "", ""],
                  ["", "", "", "", "9", "2024", "999.00", "0"]])  # fmt: skip


def _heading(text: str) -> list[str]:
    return [text] + [""] * (len(HEAD) - 1)


def _rows(site: Site) -> list[tuple[str, dict[str, Any]]]:
    adapter = by_source_id(SAUK)(site)  # type: ignore[call-arg]
    got = adapter.fetch(FetchRequest({"file": "all"}))
    return [(r.table, dict(r.row)) for r in adapter.normalize(got)]


def test_the_report_is_exported_after_both_steps() -> None:
    site = Site(_book(["0011-00000", "TESTOWNER A", "", "", "101", "2024", "10.00", "0"]))
    by_source_id(SAUK)(site).fetch(FetchRequest({"file": "all"}))  # type: ignore[call-arg]
    first, second = site.posted
    assert first["__EVENTTARGET"] == "All" and first["__VIEWSTATE"] == "state0"
    assert second["btnSubmit"] == "Submit" and second["__VIEWSTATE"] == "state1"
    assert second["txtAsOfDate"] == NOW.date().isoformat()
    assert site.got[-1].endswith("/Reserved.axd?id=7&Format=EXCELOPENXML")


def test_a_report_without_an_export_link_or_an_answer_is_an_error() -> None:
    book = _book()
    for site, why in ((Site(book, link=False), "no report export link"),
                      (Site(book, status=503), "HTTP 503")):  # fmt: skip
        with pytest.raises(LienConfigError, match=why):
            by_source_id(SAUK)(site).fetch(FetchRequest({"file": "all"}))  # type: ignore[call-arg]


def test_a_lot_is_numbered_under_its_own_municipality() -> None:
    rows = _rows(Site(_book(
        _heading("City Of Baraboo"),
        ["0011-00000", "TESTOWNER A", "", "", "101", "2024", "10.00", "0"],
        ["", "", "", "", "102", "2025", "11.00", "0"],
        _heading("Town of Troy"),
        ["0011-00000", "TESTOWNER B", "", "", "103", "2024", "12.00", "1.50"],
        _heading("Village of Nowhere"),
        ["0011-00000", "TESTOWNER C", "", "", "104", "2024", "13.00", "0"],
    )))  # fmt: skip
    lot = {r["instrument_uid"]: r["parcel_uid"] for t, r in rows if t == "instrument_parcel"}
    owner = {r["party_id"]: r["raw_name"] for t, r in rows if t == "party"}
    debtor = {r["instrument_uid"]: owner[r["party_id"]] for t, r in rows
              if t == "instrument_party" and r["role"] == "debtor"}  # fmt: skip
    read = {r["instrument_number"][-3:]: (lot.get(r["instrument_uid"]),
                                          str(r["principal_amount"]), debtor[r["instrument_uid"]])
            for t, r in rows if t == "instrument"}  # fmt: skip
    assert read == {
        "101": ("55111-206-0011-00000", "10.00", "TESTOWNER A"),
        "102": ("55111-206-0011-00000", "11.00", "TESTOWNER A"),  # the lot's second certificate
        "103": ("55111-036-0011-00000", "13.50", "TESTOWNER B"),
        "104": (None, "13.00", "TESTOWNER C"),  # an unlisted municipality names no lot
    }


def test_a_new_lot_with_no_owner_does_not_take_the_owner_above() -> None:
    rows = _rows(Site(_book(
        _heading("City Of Baraboo"),
        ["0011-00000", "TESTOWNER A", "", "", "101", "2024", "10.00", "0"],
        ["0012-00000", "", "", "", "102", "2024", "11.00", "0"],
    )))  # fmt: skip
    assert [r["raw_name"] for t, r in rows if t == "party" and "TESTOWNER" in r["raw_name"]] == [
        "TESTOWNER A"
    ]


def test_an_owner_is_named_without_the_address_printed_under_it() -> None:
    cell = "TESTOWNER A; TESTOWNER B  ET AL\n100 EXAMPLE ST\nBARABOO WI 53913"
    rows = _rows(Site(_book(
        _heading("City Of Baraboo"), ["0011-00000", cell, "", "", "101", "2024", "10.00", "0"]
    )))  # fmt: skip
    names = [r["raw_name"] for t, r in rows if t == "party" and "TESTOWNER" in r["raw_name"]]
    assert names == ["TESTOWNER A", "TESTOWNER B ET AL"]


PINS = {
    "ga.cobb.excess_funds": r"13067-[0-9]{11}",  # ga.cobb.parcels '20001504160'
    "ca.santa_cruz.excess_proceeds": r"06087-[0-9]{3}-[0-9]{3}-[0-9]{2}",
    "pa.beaver.judicial_sale": r"42007-[0-9]{2}-[0-9]{3}-[0-9]{4}\.[0-9]{3}[0-9A-Z]*",
    "pa.beaver.repository_list": r"42007-[0-9]{2}-[0-9]{3}-[0-9]{4}\.[0-9]{3}[0-9A-Z]*",
    "mn.sibley.delinquent_taxes": r"27143-[0-9]{2}\.[0-9]{4}\.[0-9]{3}",
    "pa.monroe.excess_funds": r"42089-[0-9A-Z./-]{4,20}",
}


@pytest.mark.parametrize("source_id", sorted(PINS))
def test_lots_are_numbered_as_the_county_roll_numbers_them(source_id: str) -> None:
    folder = Path(__file__).parents[1] / "fixtures" / "adapters" / source_id
    lots = []
    for f in sorted(folder.glob("*.json")):
        got = Fetched(source_id, "x", datetime(2026, 12, 1, tzinfo=UTC), 200, f.read_bytes(),
                      "application/json")  # fmt: skip
        lots += [r.row["parcel_uid"] for r in by_source_id(source_id)().normalize(got)
                 if r.table == "instrument_parcel"]  # fmt: skip
    assert lots and [x for x in lots if not re.fullmatch(PINS[source_id], x)] == []


@pytest.mark.parametrize(("source_id", "field", "value", "doc_type"), [
    ("mn.wright.parcel_sales", "INSTRTYP", "CD", "LAND_CONTRACT"),
    ("mn.wright.parcel_sales", "INSTRTYP", "WD", "DEED"),
    ("mn.clay.parcel_sales", "SaleType", "CD - Contract for Deed", "LAND_CONTRACT"),
    ("mn.clay.parcel_sales", "SaleType", "WD - Warranty Deed", "DEED"),
    ("wi.waupaca.comparative_sales", "InstrumentTypeName", "LAND CONTRACT", "LAND_CONTRACT"),
    ("wi.waupaca.comparative_sales", "InstrumentTypeName", "MORTGAGE", "OTHER"),
    ("wi.waupaca.comparative_sales", "InstrumentTypeName", "TRUSTEE'S DEED", "DEED"),
    ("wi.wood.transfer_returns", "DocumentType", "Land Contract", "LAND_CONTRACT"),
    ("wi.wood.transfer_returns", "DocumentType", "Trustee's Deed", "DEED"),
    ("ia.pottawattamie.assessor_sales", "SLSTYP", "Contract", "OTHER"),
    ("ia.pottawattamie.assessor_sales", "SLSTYP", "Deed", "DEED"),
])  # fmt: skip
def test_only_a_deed_is_read_as_a_deed(
    source_id: str, field: str, value: str, doc_type: str
) -> None:
    """A land contract's buyer does not own the land yet, and a deed's grantee is an owner."""
    assert by_source_id(source_id)()._doc_type({field: value}) == doc_type  # type: ignore[attr-defined]
