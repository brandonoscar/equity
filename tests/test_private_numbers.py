"""Social Security numbers printed by an office are cut before anything is saved, and noted
without the number. Every number here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from equity import ingest, private_numbers
from equity.adapters.base import Fetched, NormalizedRow
from equity.adapters.rows import RecordContext
from equity.schema.clock import fixed_clock
from equity.schema.migrate import connect
from tests.test_ingest import Tiny

AT = datetime(2026, 11, 15, tzinfo=UTC)
NUMBER = "123-45-6789"


@pytest.mark.parametrize(
    ("column", "text", "kept"),
    [
        ("raw_name", f"TESTOWNER FAMILY TRUST {NUMBER}", "TESTOWNER FAMILY TRUST"),
        ("raw_name", "TESTOWNER ANN 123 45 6789", "TESTOWNER ANN"),
        ("raw_name", f"TESTOWNER ANN, SSN: {NUMBER}", "TESTOWNER ANN"),
        ("raw_name", NUMBER, "NUMBER REMOVED"),
        ("legal_description", "LOT 1 SOCIAL SECURITY NO. XXX-XX-6789 BLK 2", "LOT 1 BLK 2"),
        # not one: other formats, never-issued parts, ordinary words
        ("raw_name", "TESTOWNER TRUST 12-123-45-6789", None),
        ("raw_name", "TESTOWNER TRUST 000-45-6789", None),
        ("raw_name", "TESTOWNER TRUST NO 123456789", None),
        ("raw_name", "SOCIAL SECURITY ADMINISTRATION", None),
        # a parcel number of the same format is a parcel number
        ("legal_description", f"PARCEL {NUMBER}", None),
        ("parcel_uid", f"99001-SSN {NUMBER}", None),
    ],
)
def test_what_is_cut(column: str, text: str, kept: str | None) -> None:
    row: dict[str, Any] = {column: text}
    private_numbers.cut("party", row)
    assert row[column] == (text if kept is None else kept)


def test_numbers_inside_details_are_cut() -> None:
    row: dict[str, Any] = {
        "detail": {"raw_name": [f"TESTOWNER {NUMBER}"], "parcel": NUMBER, "n": 1}
    }
    private_numbers.cut("data_issue", row)
    assert row["detail"] == {"raw_name": ["TESTOWNER"], "parcel": NUMBER, "n": 1}


class Leaky(Tiny):
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        ctx = RecordContext(fetched, "99001", "1", "row", {"id": "1"})
        yield ctx.source_record()
        name = f"TESTOWNER FAMILY TRUST {NUMBER}"
        yield ctx.fact("party", party_id="p1", raw_name=name, party_kind="org",
                       org_name_norm=name)  # fmt: skip


def test_nothing_saved_holds_the_number(tmp_path: Path) -> None:
    db = str(tmp_path / "x.duckdb")
    ingest.run(Leaky(), db, tmp_path / "raw", [{"ids": "1"}], fixed_clock(AT), log=lambda _s: None)
    con = connect(db)
    tables = [r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()]
    for table in tables:
        rows = con.execute(f'SELECT * FROM "{table}"').fetchall()
        assert NUMBER not in str(rows), table
    assert con.execute("SELECT raw_name FROM party").fetchall() == [("TESTOWNER FAMILY TRUST",)]
    noted = con.execute("SELECT issue_code, source_id, target_table FROM data_issue").fetchall()
    assert noted == [("private_number_removed", "test.tiny", "party")]
