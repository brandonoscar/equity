"""PJM interconnection queue, saved by hand (equity.adapters.pjm_queue): header matching, dates,
counties, the saved-file reader (xlsx and csv) and the facility rows, on synthetic rows
(made-up queue numbers, pseudonymized project names)."""

from __future__ import annotations

import io
import json
import os
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.pjm_queue import (
    PJMInterconnectionQueue,
    as_date,
    as_mw,
    columns,
    county_fips,
    manual_file,
    table,
)

AT = datetime(2026, 12, 15, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / PJMInterconnectionQueue.source_id
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
HEADER = ["Queue Number", "Name", "State", "County", "Status", "Fuel", "MW Energy",
          "Submitted Date", "Withdrawal Date"]  # fmt: skip


def _xlsx(rows: list[list[str]]) -> bytes:
    body = "".join(
        f'<row r="{i}">' + "".join(
            f'<c r="{chr(65 + j)}{i}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
            for j, v in enumerate(r)) + "</row>" for i, r in enumerate(rows, 1))  # fmt: skip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        sheet = f'<worksheet xmlns="{NS}"><sheetData>{body}</sheetData></worksheet>'
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def test_columns_and_table() -> None:
    cols = columns(["queue  number", "NAME", "State", "County", "Status", "Fuel Type"])
    assert cols["queue_id"] == "queue  number" and cols["fuel"] == "Fuel Type"
    assert "mw_energy" not in cols
    with pytest.raises(ValueError, match="'status'"):
        columns(["Queue Number", "State", "County"])
    header, rows = table([["PJM queue export"], HEADER,
                          ["ZZ1-001", "TESTOWNER A", "OH", "Monroe", "Active"], [""]])  # fmt: skip
    assert header == HEADER and rows == [{"Queue Number": "ZZ1-001", "Name": "TESTOWNER A",
                                          "State": "OH", "County": "Monroe",
                                          "Status": "Active"}]  # fmt: skip
    with pytest.raises(ValueError, match="no header row"):
        table([["nothing", "here"]])


def test_dates_mw_and_counties() -> None:
    assert as_date("45292") == date(2024, 1, 1)
    assert as_date("2023-03-01") == date(2023, 3, 1)
    assert as_date("2022-05-01T00:00:00") == date(2022, 5, 1)
    assert as_date("1/15/2019") == date(2019, 1, 15)
    assert as_date("TBD") is None and as_date(None) is None and as_date("2023-02-30") is None
    assert as_mw("1,250.5") == 1250.5 and as_mw("n/a") is None and as_mw("-1") is None
    assert county_fips("OH", "Monroe") == "39111"
    assert county_fips("OH", "Monroe County") == "39111"
    assert county_fips("PA", "Greene;Washington") is None
    assert county_fips("VA", "Nowhere") is None and county_fips(None, "Monroe") is None


def test_normalize_fixture() -> None:
    path = FIX / "limit-5.json"
    fetched = Fetched(PJMInterconnectionQueue.source_id, path.as_uri(), AT, None,
                      path.read_bytes(), "application/json")  # fmt: skip
    rows = list(PJMInterconnectionQueue().normalize(fetched))
    fac = {r.row["facility_uid"]: r.row for r in rows if r.table == "facility"}
    assert sorted(fac) == ["pjm-queue:ZZ1-001", "pjm-queue:ZZ1-002", "pjm-queue:ZZ1-003",
                           "pjm-queue:ZZ1-004"]  # the repeated ZZ1-001 is kept once  # fmt: skip
    a = fac["pjm-queue:ZZ1-001"]
    assert a["facility_kind"] == "interconnection_request" and a["county_fips"] == "39111"
    assert a["valid_from"] == date(2024, 1, 1) and a["valid_to"] is None
    assert a["capacity_mw"] == 100.0 and a["sector"] == "Solar" and a["jurisdiction"] == "39111"
    b = fac["pjm-queue:ZZ1-002"]
    assert b["valid_from"] == date(2023, 3, 1) and b["valid_to"] == date(2024, 6, 30)
    c = fac["pjm-queue:ZZ1-003"]
    assert c["county_fips"] is None and c["jurisdiction"] == "42" and c["capacity_mw"] == 1250.5
    assert c["valid_from"] == date(2026, 12, 15)  # no submitted date: the file's save date
    d = fac["pjm-queue:ZZ1-004"]
    assert d["county_fips"] is None and d["capacity_mw"] is None
    assert d["valid_from"] == date(2019, 1, 15)
    raw = json.loads(path.read_bytes())["rows"][0]
    assert raw["Status"] == "Active"  # status stays in the raw record


def test_fetch_reads_the_newest_saved_file(tmp_path: Path) -> None:
    folder = tmp_path / "manual"
    folder.mkdir()
    with pytest.raises(FileNotFoundError, match="Export to Excel"):
        manual_file("x", str(folder))
    old = folder / "old.csv"
    old.write_text(",".join(HEADER) + "\nZZ0-001,TESTOWNER OLD,OH,Monroe,Active,Solar,5,,\n")
    new = folder / "PlanningQueues.xlsx"
    new.write_bytes(_xlsx([HEADER, ["ZZ1-001", "TESTOWNER A", "OH", "Monroe", "Active",
                                    "Solar", "10", "45292", ""],
                           ["ZZ1-002", "TESTOWNER B", "OH", "Monroe", "Withdrawn", "Wind",
                            "20", "45292", "45300"]]))  # fmt: skip
    os.utime(old, (1_700_000_000, 1_700_000_000))
    os.utime(new, (1_760_000_000, 1_760_000_000))
    adapter = PJMInterconnectionQueue()
    fetched = adapter.fetch(FetchRequest({"path": str(folder), "limit": "1"}))
    body = json.loads(fetched.content)
    assert body["file"] == "PlanningQueues.xlsx" and len(body["rows"]) == 1
    assert fetched.retrieved_at == datetime.fromtimestamp(1_760_000_000, UTC)
    csv_body = json.loads(adapter.fetch(FetchRequest({"path": str(old)})).content)
    assert csv_body["rows"][0]["Queue Number"] == "ZZ0-001"
    assert list(adapter.partitions()) == [{}]


def test_health_checks_the_page() -> None:
    def transport(url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, b"ok", "text/html"

    client = PoliteClient(transport=transport, sleep=lambda s: None)
    report = PJMInterconnectionQueue(client).health()
    assert report.ok and "page status=200" in report.detail
