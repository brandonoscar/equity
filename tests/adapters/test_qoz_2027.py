"""Treasury Qualified Opportunity Zones for 2027 (equity.adapters.federal.qoz_2027)."""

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
from equity.adapters.federal.qoz_2027 import PAGE, Qoz2027, QozError, designation_rows
from equity.adapters.rows import canonical_json

AT = datetime(2026, 12, 10, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters" / Qoz2027.source_id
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
    body = {"url": PAGE, "rows": rows}
    return Fetched(Qoz2027.source_id, PAGE, AT, 200, canonical_json(body),
                   "application/json")  # fmt: skip


def test_rows_become_area_facts() -> None:
    rows = designation_rows(WORKBOOK)
    assert len(rows) == 5 and rows[0]["QOZID"] == "R01001020700-27"
    out = [(r.table, dict(r.row)) for r in Qoz2027().normalize(_fetched(rows))]
    facts = {(r["geoid"], r["measure"]): r for t, r in out if t == "area_fact"}
    assert sorted(facts) == [
        ("01001020700", "qoz_designated"), ("01001020700", "qoz_rural_tract"),
        ("06037101110", "qoz_designated"), ("06037101110", "qoz_rural_tract"),
        ("39099800100", "qoz_designated"), ("39099800100", "qoz_rural_tract"),
    ]  # fmt: skip
    oh = facts[("39099800100", "qoz_designated")]
    assert {k: oh[k] for k in ("geo_type", "geo_name", "value", "unit", "period_start",
                               "period_end", "vintage", "dataset", "publisher_variable",
                               "jurisdiction", "record_key")} == {
        "geo_type": "tract", "geo_name": "Mahoning County, Ohio", "value": 1.0, "unit": "flag",
        "period_start": date(2027, 1, 1), "period_end": date(2027, 1, 1), "vintage": "qoz_2027",
        "dataset": "treasury_qoz_2027", "publisher_variable": "Census Tract Number",
        "jurisdiction": "39099", "record_key": "qoz_2027:39099800100",
    }  # fmt: skip
    assert facts[("39099800100", "qoz_rural_tract")]["value"] == 0.0
    assert facts[("01001020700", "qoz_rural_tract")]["value"] == 1.0
    assert sum(t == "source_record" for t, _ in out) == 3


def test_an_unknown_rural_text_gives_no_rural_row() -> None:
    rows = [{"Census Tract Number": "39099800100", "Rural QOZ": "Maybe"}]
    out = [dict(r.row) for r in Qoz2027().normalize(_fetched(rows)) if r.table == "area_fact"]
    assert [r["measure"] for r in out] == ["qoz_designated"] and out[0]["geo_name"] is None


def test_a_workbook_without_the_header_fails() -> None:
    with pytest.raises(QozError, match="header"):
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

    adapter = Qoz2027(BulkClient(transport=transport, sleep=lambda s: None, now=lambda: AT))
    assert list(adapter.partitions()) == [{}]
    body = json.loads(adapter.fetch(FetchRequest({"limit": "2"})).content)
    assert [r["QOZID"] for r in body["rows"]] == ["R01001020700-27", "N39099800100-27"]
    assert adapter.health().ok


def test_a_page_without_the_workbook_fails_loudly() -> None:
    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", ""
        return 200, b"<p>moved</p>", "text/html"

    adapter = Qoz2027(BulkClient(transport=transport, sleep=lambda s: None, now=lambda: AT))
    with pytest.raises(QozError, match="no designation workbook"):
        adapter.fetch(FetchRequest({}))
    assert not adapter.health().ok


def test_recorded_fixture_passes_the_adapter_contract(empty_db) -> None:  # type: ignore[no-untyped-def]
    from ..test_adapter_contract import check_contract

    check_contract(Qoz2027, sorted(FIXTURES.glob("*.json")), empty_db)
