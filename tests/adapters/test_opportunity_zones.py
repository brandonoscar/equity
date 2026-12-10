"""Treasury Qualified Opportunity Zones for 2027 (equity.adapters.federal.opportunity_zones)."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.bulk_files import BulkClient
from equity.adapters.federal.opportunity_zones import PAGE, OpportunityZones, designation_rows
from equity.adapters.rows import canonical_json

AT = datetime(2026, 12, 10, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters" / OpportunityZones.source_id
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
HREF = "/system/files/131/OZ2-Designations-2027-Data-Transparency-10302026.xlsx"


def _xlsx(rows: list[list[str]]) -> bytes:
    body = "".join(
        f'<row r="{i}">' + "".join(
            f'<c r="{chr(65 + j)}{i}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
            for j, v in enumerate(r)) + "</row>" for i, r in enumerate(rows, 1))  # fmt: skip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{NS}"><sheetData>{body}</sheetData></worksheet>',
        )
    return buf.getvalue()


WORKBOOK = _xlsx([
    ["Census Tract Number", "QOZID", "State or Territory",
     "County or County-Equivalent Entity", "Rural QOZ"],
    ["01001020700", "R01001020700-27", "Alabama", " Autauga County", "Rural"],
    ["39099800100", "N39099800100-27", "Ohio", " Mahoning County", "Non-Rural"],
    ["39099800100", "N39099800100-27", "Ohio", " Mahoning County", "Non-Rural"],  # repeated
    ["9909", "", "Nowhere", "", ""],  # not an 11-digit GEOID
    ["6037101110", "N06037101110-27", "California", " Los Angeles County", "Non-Rural"],
])  # fmt: skip


def _fetched(rows: list[dict[str, str]]) -> Fetched:
    body = {"list": "qoz_2027", "url": PAGE, "rows": rows}
    return Fetched(OpportunityZones.source_id, PAGE, AT, 200, canonical_json(body),
                   "application/json")  # fmt: skip


def test_rows_become_tract_designations() -> None:
    rows = designation_rows(WORKBOOK)
    assert len(rows) == 5 and rows[0]["QOZID"] == "R01001020700-27"
    out = [(r.table, dict(r.row)) for r in OpportunityZones().normalize(_fetched(rows))]
    facts = {r["tract_geoid"]: r for t, r in out if t == "tract_designation"}
    assert sorted(facts) == ["01001020700", "06037101110", "39099800100"]
    oh = facts["39099800100"]
    assert {k: oh[k] for k in ("designation", "designation_id", "list_name", "tract_vintage",
                               "area_class", "county_name", "valid_from", "valid_to",
                               "jurisdiction")} == {
        "designation": "qualified_opportunity_zone", "designation_id": "N39099800100-27",
        "list_name": "qoz_2027", "tract_vintage": 2020, "area_class": "Non-Rural",
        "county_name": "Mahoning County", "valid_from": date(2027, 1, 1), "valid_to": None,
        "jurisdiction": "39099",
    }  # fmt: skip
    assert sum(t == "source_record" for t, _ in out) == 3


def test_unknown_list_or_header_gives_nothing() -> None:
    body = canonical_json({"list": "qoz_1999", "rows": []})
    other = Fetched(OpportunityZones.source_id, PAGE, AT, 200, body, "application/json")
    assert list(OpportunityZones().normalize(other)) == []
    with pytest.raises(KeyError, match="header"):
        designation_rows(_xlsx([["a", "b"], ["1", "2"]]))


def test_fetch_finds_the_workbook_on_the_page() -> None:
    page = f'<a href={HREF}>2027 QOZ Designations</a><a href="/x/WP-123.pdf">'.encode()

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 200, b"User-agent: *\nAllow: /\n", "text/plain"
        if url == PAGE:
            return 200, page, "text/html"
        assert url == "https://home.treasury.gov" + HREF
        return 200, WORKBOOK, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    adapter = OpportunityZones(BulkClient(transport=transport, sleep=lambda s: None,
                                          now=lambda: AT))  # fmt: skip
    assert list(adapter.partitions()) == [{"list": "qoz_2027"}]
    body = json.loads(adapter.fetch(FetchRequest({"list": "qoz_2027", "limit": "2"})).content)
    assert [r["QOZID"] for r in body["rows"]] == ["R01001020700-27", "N39099800100-27"]
    assert adapter.health().ok
    with pytest.raises(ValueError, match="unknown list"):
        adapter.fetch(FetchRequest({"list": "qoz_2018"}))


def test_a_page_without_the_workbook_fails_loudly() -> None:
    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", ""
        return 200, b"<p>moved</p>", "text/html"

    adapter = OpportunityZones(BulkClient(transport=transport, sleep=lambda s: None,
                                          now=lambda: AT))  # fmt: skip
    with pytest.raises(RuntimeError, match="no designation workbook"):
        adapter.fetch(FetchRequest({"list": "qoz_2027"}))
    assert not adapter.health().ok


def test_recorded_fixture_passes_the_adapter_contract(empty_db) -> None:  # type: ignore[no-untyped-def]
    from ..test_adapter_contract import check_contract

    check_contract(OpportunityZones, sorted(FIXTURES.glob("*.json")), empty_db)
