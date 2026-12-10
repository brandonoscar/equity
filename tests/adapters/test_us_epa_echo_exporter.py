"""EPA ECHO Exporter: facilities as environmental sites. Offline."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.bulk_zip import DownloadClient
from equity.adapters.federal.epa_echo_exporter import (
    KEEP,
    URL,
    EPAEchoExporter,
    coordinate,
    day,
    exporter_member,
)
from equity.adapters.registry import by_source_id

AT = datetime(2026, 12, 10, tzinfo=UTC)


def row(**kw: str) -> dict[str, str]:
    base = {k: "" for k in KEEP}
    base.update({"REGISTRY_ID": "110000000001", "FAC_NAME": "ACME PLATING",
                 "FAC_STREET": "12 Mill Street", "FAC_CITY": "Cranston", "FAC_STATE": "RI",
                 "FAC_ZIP": "02920-1234", "FAC_LAT": "41.77", "FAC_LONG": "-71.44",
                 "FAC_COMPLIANCE_STATUS": "No Violation Identified",
                 "FAC_DATE_LAST_FORMAL_ACTION": "03/24/2020", "AIR_FLAG": "Y",
                 "RCRA_FLAG": "Y", "NPDES_FLAG": "N"})  # fmt: skip
    base.update(kw)
    return base


def norm(rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    body = json.dumps({"url": URL, "state": "RI", "rows": rows}).encode()
    f = Fetched(EPAEchoExporter.source_id, URL + "#state=RI", AT, 200, body, "")
    return [(r.table, dict(r.row)) for r in EPAEchoExporter().normalize(f)]


def of(rows: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in rows if t == table]


def test_helpers() -> None:
    today = date(2026, 12, 10)
    assert day("03/24/2020", today) == date(2020, 3, 24) == day("2020-03-24", today)
    assert day("", today) is None and day("13/45/2020", today) is None
    assert day("01/01/2027", today) is None  # after retrieval
    assert coordinate("41.5", 90) == 41.5 and coordinate("0", 90) is None
    assert coordinate("95", 90) is None and coordinate("x", 90) is None
    assert by_source_id("us.epa.echo.exporter") is EPAEchoExporter


def test_facilities_become_sites() -> None:
    got = norm([row(), row(),  # a repeated registry id is one site
                row(REGISTRY_ID="110000000002", FAC_STREET="", FAC_ZIP="", FAC_CITY="",
                    FAC_LAT="", FAC_LONG="", AIR_FLAG="", RCRA_FLAG="",
                    FAC_DATE_LAST_FORMAL_ACTION="12/31/2026"),
                row(REGISTRY_ID="")])  # fmt: skip
    sites = {s["registry_id"]: s for s in of(got, "environmental_site")}
    assert set(sites) == {"110000000001", "110000000002"}
    a = sites["110000000001"]
    assert a["site_uid"] == "us.epa.frs:110000000001" and a["program"] == "echo"
    assert a["program_id"] == "CAA; RCRA" and a["name"] == "ACME PLATING"
    assert a["status"] == "No Violation Identified" and a["status_on"] == date(2020, 3, 24)
    assert (a["lat"], a["lon"]) == (41.77, -71.44) and a["jurisdiction"] == "44"
    (addr,) = of(got, "address")
    assert addr["address_id"] == a["address_id"] and addr["zip5"] == "02920"
    b = sites["110000000002"]
    assert b["address_id"] is None and b["program_id"] is None and b["status_on"] is None
    assert len(of(got, "source_record")) == 2


def _zip(path: Path, rows: list[dict[str, str]], name: str = "ECHO_EXPORTER.csv") -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=[*KEEP, "FAC_EPA_REGION"])
    w.writeheader()
    for r in rows:
        w.writerow(r)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(name, buf.getvalue())
        z.writestr("readme.txt", "x")


def test_fetch_reads_one_state_from_a_saved_zip(tmp_path: Path) -> None:
    path = tmp_path / "echo_exporter.zip"
    _zip(path, [row(), row(REGISTRY_ID="2", FAC_STATE="CT"), row(REGISTRY_ID="3"),
                row(REGISTRY_ID="4", FAC_STATE="ZZ")])  # fmt: skip
    assert exporter_member(path) == "ECHO_EXPORTER.csv"
    a = EPAEchoExporter()
    body = json.loads(a.fetch(FetchRequest({"state": "RI", "path": str(path)})).content)
    assert [r["REGISTRY_ID"] for r in body["rows"]] == ["110000000001", "3"]
    assert "FAC_EPA_REGION" not in body["rows"][0]
    one = json.loads(
        a.fetch(FetchRequest({"state": "RI", "limit": "1", "path": str(path)})).content
    )
    assert len(one["rows"]) == 1
    other = json.loads(a.fetch(FetchRequest({"state": "other", "path": str(path)})).content)
    assert [r["REGISTRY_ID"] for r in other["rows"]] == ["4"]
    with pytest.raises(ValueError, match="unknown state"):
        a.fetch(FetchRequest({"state": "Rhode Island", "path": str(path)}))
    assert {"state": "RI"} in list(a.partitions())


def test_a_zip_without_one_exporter_csv_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.csv", "x")
        z.writestr("b.csv", "y")
    with pytest.raises(RuntimeError, match="expected one exporter CSV"):
        exporter_member(path)


def test_health_looks_for_the_zip_on_the_page() -> None:
    def transport(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", "text/plain"
        return 200, b'<a href="/files/echodownloads/echo_exporter.zip">x</a>', "text/html"

    client = DownloadClient(min_interval_s=0, retries=0, transport=transport,
                            sleep=lambda _s: None, now=lambda: AT)  # fmt: skip
    assert EPAEchoExporter(client).health().ok


def test_fixture_is_scrubbed_and_normalizes() -> None:
    path = next(
        (Path(__file__).parents[1] / "fixtures/adapters/us.epa.echo.exporter").glob("*.json")
    )
    data = json.loads(path.read_bytes())
    for r in data["rows"]:
        assert not r.get("FAC_NAME") or r["FAC_NAME"].startswith("TESTOWNER")
        assert not r.get("FAC_STREET") or r["FAC_STREET"].endswith(" TEST ST")
        assert not r.get("FAC_LAT") or len(r["FAC_LAT"].split(".")[-1]) <= 2
    f = Fetched(EPAEchoExporter.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
    sites = [r for r in EPAEchoExporter().normalize(f) if r.table == "environmental_site"]
    assert len(sites) >= 20 and all(s.row["program"] == "echo" for s in sites)
