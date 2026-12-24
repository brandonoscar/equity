"""Wisconsin transfer returns: one monthly file becomes deeds with parties, parcels, price and
financing, and a page that answers differently stops the load."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.tyler_selfservice import SessionTransport
from equity.adapters.wi_retr import (
    MAX_PARTIES,
    NO_PUNCTUATION,
    PageChanged,
    WisconsinTransferReturns,
    county_name,
    parcel_id,
    parse_month,
)

START_PAGE = "<script>FWDC.setVerLast('1.A', 'HTML');</script>"


def _person(role: str, first: str, last: str) -> str:
    return (f"<{role}><{role}Type>INDIVIDUAL</{role}Type><Name><FirstName>{first}</FirstName>"
            f"<LastName>{last}</LastName></Name><Address><Country>US</Country>"
            "<Street>1 TEST ST</Street><City>ADAMS</City><State>WI</State><Zip>539100001</Zip>"
            f"</Address></{role}>")  # fmt: skip


def _return(number: str = "100", county: str = "01", document: str = "WARRANTY",
            conveyance: str = "SALE", explain: str = "", price: str = "250000.00",
            financing: tuple[str, ...] = ("CONVENTIONAL",), relation: str = "NONE",
            pins: tuple[str, ...] = ("034-02819-0611",), buyers: int = 1) -> str:  # fmt: skip
    loans = "".join(f"<FinancingType>{f}</FinancingType>" for f in financing)
    note = f"<DocumentTypeExplain>{explain}</DocumentTypeExplain>" if explain else ""
    return (
        f"<Return><County><CountyCode>{county}</CountyCode>"
        f"<DocumentNumber>{number}</DocumentNumber><RecordedDate>01-16-2026</RecordedDate>"
        f"</County><Document><DocumentType>{document}</DocumentType>{note}"
        f"<ConveyanceType>{conveyance}</ConveyanceType>"
        "<ConveyanceDate>01-15-2026</ConveyanceDate>"
        f"<GrantorGranteeRelationship>{relation}</GrantorGranteeRelationship></Document>"
        "<Parcels>" + "".join(f"<Parcel><ParcelNumber>{p}</ParcelNumber>"
                              "<GranteePrimaryResidence>true</GranteePrimaryResidence></Parcel>"
                              for p in pins) + "</Parcels>"
        "<Grantors>" + _person("Grantor", "TESTOWNER", "ONE") + "</Grantors>"
        "<Grantees>" + "".join(_person("Grantee", "TESTOWNER", f"B{i}") for i in range(buyers))
        + "</Grantees><Preparer><Name><Name>SOMEONE ELSE</Name></Name></Preparer>"
        f"<Fee><EstimatedValue>9.00</EstimatedValue><SalePrice>{price}</SalePrice></Fee>"
        f"<Financing><FinancingTypes>{loans}</FinancingTypes></Financing>"
        "<LegalDescription>LOT 1</LegalDescription></Return>"
    )  # fmt: skip


def _file(*returns: str) -> bytes:
    return ('\ufeff<?xml version="1.0" encoding="utf-8"?>'
            '<Returns xmlns="http://www.w3.org/2001/XMLSchema">'
            + "".join(returns) + "</Returns>").encode()  # fmt: skip


def _rows(content: bytes) -> list[tuple[str, dict[str, Any]]]:
    body = json.dumps({"month": "2026-01", "rows": parse_month(content)}).encode()
    fetched = Fetched("wi.revenue.retr", "x", datetime(2026, 12, 23, tzinfo=UTC), 200, body,
                      "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in WisconsinTransferReturns().normalize(fetched)]


def test_a_return_becomes_a_deed_with_its_financing() -> None:
    rows = _rows(_file(_return(relation="FAMILY", financing=("OBTAINED", "CONVENTIONAL"))))
    (deed,) = [r for t, r in rows if t == "instrument"]
    assert (deed["doc_type"], deed["doc_type_raw"], deed["instrument_number"]) == (
        "DEED", "Warranty Deed: Sale", "01-100")  # fmt: skip
    assert str(deed["recorded_on"]) == "2026-01-16"
    assert deed["consideration"] == Decimal("250000.00") and deed["principal_amount"] is None
    assert {r["fact"]: r["value_text"] for t, r in rows if t == "instrument_fact"} == {
        "financing_type": "Financial institution - conventional; Obtained from seller",
        "related_party_sale": "Family"}  # fmt: skip
    assert [r["parcel_uid"] for t, r in rows if t == "instrument_parcel"] == [
        "55001-034028190611"]  # fmt: skip
    assert sorted(r["role"] for t, r in rows if t == "instrument_party") == ["grantee", "grantor"]


def test_no_price_no_financing_and_no_relationship_write_nothing() -> None:
    rows = _rows(_file(_return(price="0.00", financing=(), document="QUITDEED",
                               conveyance="GIFT")))  # fmt: skip
    (deed,) = [r for t, r in rows if t == "instrument"]
    assert deed["consideration"] is None  # the estimated value is not a price
    assert deed["doc_type_raw"] == "Quit Claim Deed: Gift"
    assert not [r for t, r in rows if t == "instrument_fact"]


@pytest.mark.parametrize(("document", "explain", "kind", "label"), [
    ("LAND", "", "LAND_CONTRACT", "Land Contract: Sale"),
    ("DECEDENT", "", "AFFIDAVIT", "Termination of Decedent's Interest: Sale"),
    ("OTHER", "Special Warranty Deed", "DEED", "Special Warranty Deed: Sale"),
    ("OTHER", "HT-110", "AFFIDAVIT", "HT-110: Sale"),
    ("OTHER", "Memorandum", "OTHER", "Memorandum: Sale"),
    ("NEWCODE", "", "DEED", "Newcode: Sale"),
])  # fmt: skip
def test_document_types(document: str, explain: str, kind: str, label: str) -> None:
    (row,) = parse_month(_file(_return(document=document, explain=explain)))
    assert (row["kind"], row["document"]) == (kind, label)


def test_private_fields_and_extra_parties_are_left_out() -> None:
    (row,) = parse_month(_file(_return(buyers=MAX_PARTIES + 3)))
    text = json.dumps(row)
    assert "SOMEONE ELSE" not in text and "LOT 1" not in text
    assert row["buyers"] == MAX_PARTIES + 3 and f"buyer{MAX_PARTIES + 1}" not in row
    assert row["buyer_primary_residence"] is True and row["buyer1_zip"] == "53910"


def test_counties_and_their_parcel_numbers() -> None:
    assert county_name("72") == "Menominee County" and county_name("71") == "Wood County"
    assert county_name("73") is None and county_name("") is None
    assert parcel_id("034-02819-0611", 1) == "034028190611"  # Adams
    assert parcel_id("066.0206.000", 10) == "066.0206.000"  # Clark
    assert max(NO_PUNCTUATION) <= 72


def test_limit_stops_early() -> None:
    assert len(parse_month(_file(*(_return(str(i)) for i in range(5))), 2)) == 2


def _site(monkeypatch: pytest.MonkeyPatch, file_name: str, disabled: str = "") -> None:
    def link(cell: str, name: str) -> str:
        css = "DisabledLink" if name == disabled else "EnabledLink"
        return (f'<a id="cl_Dc-{cell}1-6" data-linkid="x" class="CaptionLink {css}" href="#">'
                f'<span id="caption2" class="CTE">{name}</span></a>')  # fmt: skip

    page = ('<span id="caption2_Dc-b1-6" class="CTE">2026</span>'
            + link("c", "January") + link("d", "February"))  # fmt: skip

    def get(self: SessionTransport, url: str, headers: Mapping[str, str],
            timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        self.last_headers = {}
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "/Retrieve/" in url:
            self.last_headers = {"content-disposition": f"attachment; filename={file_name}"}
            return 200, _file(_return()), "text/xml"
        return 200, b"{}" if "Load=1" in url else START_PAGE.encode(), ""

    def post(self: SessionTransport, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        self.last_headers = {"fast-ver-last": "2.B"}
        if b"EVENT__=Dc-b&" in body:
            return 200, json.dumps({"html": page}).encode(), ""
        assert b"FAST_VERLAST__=2.B" in body  # each request names the last answer
        opens = [{"name": "OpenWindow", "parameters": ["./Retrieve/0/Dc/k?FILE__=REPORT"]}]
        return 200, json.dumps({"postFunctions": opens}).encode(), ""

    monkeypatch.setattr(SessionTransport, "get", get)
    monkeypatch.setattr(SessionTransport, "post", post)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr("equity.adapters.http.PoliteClient._wait_turn", lambda *a, **k: None)


def test_the_page_is_walked_to_the_months_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _site(monkeypatch, "RETRHistoricalReport202601.xml", disabled="February")
    a = WisconsinTransferReturns()
    assert list(a.partitions()) == [{"month": "2026-01"}]
    body = json.loads(a.fetch(FetchRequest({"month": "2026-01"})).content)
    assert body["month"] == "2026-01" and len(body["rows"]) == 1
    assert a.health().ok


def test_another_months_file_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _site(monkeypatch, "RETRHistoricalReport202512.xml")
    with pytest.raises(PageChanged, match="2026-01"):
        WisconsinTransferReturns().fetch(FetchRequest({"month": "2026-01"}))
    with pytest.raises(PageChanged, match="not offered"):
        WisconsinTransferReturns().fetch(FetchRequest({"month": "2020-01"}))


def test_recorded_fixture_reads() -> None:
    root = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / "wi.revenue.retr"
    paths = list(root.glob("*.json"))
    assert paths
    for path in paths:
        f = Fetched("wi.revenue.retr", path.as_uri(), datetime(2026, 12, 23, tzinfo=UTC), 200,
                    path.read_bytes(), "application/json")  # fmt: skip
        rows = [r for r in WisconsinTransferReturns().normalize(f) if r.table == "instrument"]
        assert len(rows) == len(json.loads(path.read_bytes())["rows"]) > 0
