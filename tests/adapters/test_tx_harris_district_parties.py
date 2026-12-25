"""Harris County District Clerk Civil_Historical: every party of civil debt cases. Offline."""

from __future__ import annotations

import io
import json
import zipfile
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.tx.harris_district_parties import (
    HarrisDistrictCivilCaseParties,
    column_spans,
    disposed_on,
    load_config,
    read_rows,
)

AT = datetime(2026, 12, 23, tzinfo=UTC)
FIX = (Path(__file__).parents[1] / "fixtures" / "adapters"
       / "tx.harris.district.civil_case_parties")  # fmt: skip
URL = "https://www.hcdistrictclerk.com/Common/e-services/PublicDatasets.aspx"
WIDTHS = [("CaseNbr", 12), ("CDI", 4), ("FileDt", 23), ("CurrentCourt", 12), ("CaseType", 32),
          ("CaseStatus", 20), ("PartyRole", 22), ("PartyName", 30), ("AttyBarNum", 10),
          ("AttyName", 20), ("Disposition", 36), ("DispositionDt", 13)]  # fmt: skip


def _line(values: list[str]) -> str:
    return " ".join(v.ljust(w) for v, (_, w) in zip(values, WIDTHS, strict=True)) + "\n"


HEADER = "ï»¿" + _line([n for n, _ in WIDTHS])
DASHES = " ".join("-" * w for _, w in WIDTHS) + "\n"
ROW = ["202312345", "7", "2023-03-01 00:00:00", "080", "Debt/Contract - Debt/Contract",
       "Disposed (Final)", "Defendant  - Civil", "DOE, ANN", "123", "LAWYER, A",
       "DEFAULT JUDGMENT SIGNED", "20230901"]  # fmt: skip


def _with(**kw: str) -> list[str]:
    names = [n for n, _ in WIDTHS]
    out = list(ROW)
    for k, v in kw.items():
        out[names.index(k)] = v
    return out


TEXT = HEADER + DASHES + "".join(_line(r) for r in [
    ROW,
    _with(PartyRole="Plaintiff  - Civil", PartyName="ACME BANK NA"),
    _with(PartyRole="Defendant Pro Se", PartyName="ROE, RAY"),
    _with(PartyRole="REGISTERED AGENT", PartyName="AGENT, AL"),  # not a party: dropped
    _with(CaseNbr="2", CaseType="DIVORCE"),  # not a debt case type
    _with(CaseNbr="3", FileDt="2015-01-01 00:00:00"),  # before first_day
    _with(CaseNbr="4", Disposition="NULL", DispositionDt="NULL", PartyName="DOE, ANN"),
    _with(CaseNbr="5", CaseType="SWORN ACCOUNT", DispositionDt="20231340"),
])  # fmt: skip


def _norm(rows: list[dict[str, str]]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(HarrisDistrictCivilCaseParties.source_id, URL, AT, 200,
                canonical_json({"file": "f.zip", "rows": rows}), "")  # fmt: skip
    return [(r.table, dict(r.row)) for r in HarrisDistrictCivilCaseParties().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_helpers() -> None:
    spans = column_spans(HEADER, DASHES)
    assert spans["CaseNbr"] == (0, 12) and "AttyName" in spans
    with pytest.raises(ValueError, match="not a Civil_Historical"):
        column_spans("CaseNbr\n", "-------\n")
    assert disposed_on("20230901") == date(2023, 9, 1)
    assert disposed_on("20231340") is None and disposed_on("") is None and disposed_on(None) is None


def test_read_rows_keeps_debt_case_parties_only() -> None:
    rows = list(read_rows(iter(io.StringIO(TEXT)), load_config()))
    assert sorted({r["case"] for r in rows}) == ["202312345", "4", "5"]
    assert {r["name"] for r in rows if r["case"] == "202312345"} == {
        "DOE, ANN", "ACME BANK NA", "ROE, RAY"}  # fmt: skip
    assert all("AttyName" not in r and "LAWYER, A" not in r.values() for r in rows)
    four = next(r for r in rows if r["case"] == "4")
    assert "disposition" not in four and "disposed" not in four  # NULL is not stored


def test_normalize_cases_parties_and_disposition() -> None:
    out = _norm(list(read_rows(iter(io.StringIO(TEXT)), load_config())))
    cases = {c["case_number_norm"]: c for c in _of(out, "court_case")}
    assert sorted(cases) == ["202312345", "4", "5"]
    c = cases["202312345"]
    assert c["case_uid"] == "tx.harris.district:202312345"  # the civil_judgments case uid
    assert c["court_id"] == "tx.harris.district.80" and c["filed_on"] == date(2023, 3, 1)
    assert c["case_type"] == "Debt/Contract - Debt/Contract"
    entries = {e["case_uid"]: e for e in _of(out, "docket_entry")}
    assert sorted(entries) == ["tx.harris.district:202312345"]  # 4: none; 5: bad date
    e = entries["tx.harris.district:202312345"]
    assert e["entry_date"] == date(2023, 9, 1) and e["text"] == "DEFAULT JUDGMENT SIGNED"
    assert not _of(out, "judgment") and not _of(out, "judgment_obligor")
    roles = Counter((cp["case_uid"], cp["role"]) for cp in _of(out, "case_party"))
    assert roles[("tx.harris.district:202312345", "defendant")] == 2
    assert roles[("tx.harris.district:202312345", "plaintiff")] == 1


def test_fixture() -> None:
    path = next(FIX.glob("*.json"))
    f = Fetched(HarrisDistrictCivilCaseParties.source_id, path.as_uri(), AT, 200,
                path.read_bytes(), "")  # fmt: skip
    out = [(r.table, dict(r.row)) for r in HarrisDistrictCivilCaseParties().normalize(f)]
    t = Counter(table for table, _ in out)
    assert t["court_case"] == t["source_record"] == 40 and t["docket_entry"] > 0
    assert t["case_party"] == t["party"] > t["court_case"]
    assert all(p["raw_name"].startswith("TESTOWNER") for p in _of(out, "party"))
    assert {r["jurisdiction"] for _, r in out if "jurisdiction" in r} == {"48201"}


class _Client:
    def __init__(self, page: str, payload: bytes) -> None:
        self.page, self.payload = page, payload
        self.posted: dict[str, str] = {}

    def now(self) -> datetime:
        return AT

    def get(self, url: str) -> Response:
        return Response(url, 200, self.page.encode(), "text/html", AT)

    def post_form(self, url: str, fields: dict[str, str]) -> Response:
        self.posted = fields
        return Response(url, 200, self.payload, "application/octet-stream", AT)


def test_fetch_partitions_and_health() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("2026-02-07 Civil_Historical.txt", TEXT.encode("latin-1"))
    page = ('<input type="hidden" name="__VIEWSTATE" value="v" />'
            "<a onclick=\"DownloadDoc('Civil\\\\2025-02-01 Civil_Historical.zip');\">D</a>"
            "<a onclick=\"DownloadDoc('Civil\\\\2026-02-07 Civil_Historical.zip');\">D</a>"
            )  # fmt: skip
    client = _Client(page, buf.getvalue())
    a = HarrisDistrictCivilCaseParties(client)  # type: ignore[arg-type]
    assert list(a.partitions()) == [{"file": "2026-02-07 Civil_Historical.zip"}]
    assert a.health().ok
    f = a.fetch(FetchRequest({"file": "2026-02-07 Civil_Historical.zip", "limit": "2"}))
    assert client.posted["hiddenDownloadFile"] == "Civil\\2026-02-07 Civil_Historical.zip"
    assert client.posted["__VIEWSTATE"] == "v"
    assert sorted({r["case"] for r in json.loads(f.content)["rows"]}) == [
        "202312345", "4"]  # fmt: skip
    with pytest.raises(ValueError, match="not a Civil_Historical"):
        a.fetch(FetchRequest({"file": "x.txt"}))
    with pytest.raises(ValueError, match="not offered"):
        a.fetch(FetchRequest({"file": "2020-01-01 Civil_Historical.zip"}))


def test_registered() -> None:
    assert by_source_id("tx.harris.district.civil_case_parties") is HarrisDistrictCivilCaseParties
