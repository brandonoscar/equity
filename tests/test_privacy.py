"""equity.privacy: birth dates and Social Security numbers are cut before rows are stored,
whatever adapter read them (all numbers here are made up)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from equity import ingest
from equity.adapters.base import Fetched, NormalizedRow
from equity.adapters.rows import RecordContext
from equity.privacy import scrub, strip_private
from equity.schema.clock import fixed_clock
from equity.schema.migrate import connect

from .test_ingest import Tiny

AT = datetime(2026, 12, 24, tzinfo=UTC)


@pytest.mark.parametrize(
    ("printed", "kept"),
    [
        ("TESTOWNER, ANN (DOB 1/2/1900)", "TESTOWNER, ANN"),
        ("TESTOWNER ANN D.O.B.: 01-02-00", "TESTOWNER ANN"),
        ("TESTOWNER ANN, born on January 2, 1900", "TESTOWNER ANN"),
        ("TESTOWNER ANN date of birth 1900-01-02", "TESTOWNER ANN"),
        ("(DOB 1/2/1900)", ""),
        ("TESTOWNER ANN SSN 000-00-0000", "TESTOWNER ANN"),
        ("TESTOWNER ANN SSN: 000000000", "TESTOWNER ANN"),
        ("TESTOWNER ANN (SS# XXX-XX-0000)", "TESTOWNER ANN"),
        ("TESTOWNER ANN, Social Security No. ***-**-0000, debtor", "TESTOWNER ANN, debtor"),
        ("TESTOWNER ANN (last four digits of SSN: 0000)", "TESTOWNER ANN"),
        ("TESTOWNER ANN SSN (last four) 0000", "TESTOWNER ANN"),
        ("TESTOWNER ANN SSN ending in 0000", "TESTOWNER ANN"),
        ("TESTOWNER ANN XXX-XX-0000", "TESTOWNER ANN"),
        ("XX-XX-0000", ""),
        ("XX-XX0000", ""),
        ("X-XX-0000", ""),
        ("TESTOWNER ANN XXX-XX-XXX0000", "TESTOWNER ANN"),
        ("TESTOWNER ANN 000-XX-XXX0", "TESTOWNER ANN"),
        ("XXXX-XX-0000", ""),
        ("XX-XXXX0000", ""),
        ("XXX-XX-000000", ""),
        ("SS NO XXX-XX-0000", ""),
        (
            "TESTOWNER ANN DBA SOCIAL SECURITY TRUST # XXX-XX-0000",
            "TESTOWNER ANN DBA SOCIAL SECURITY TRUST",
        ),
        (
            "TESTOWNER ANN DBA SOCIAL SECURITY TRUST 000 00 0000",
            "TESTOWNER ANN DBA SOCIAL SECURITY TRUST",
        ),
    ],
)
def test_what_is_cut(printed: str, kept: str) -> None:
    assert strip_private(printed) == kept
    assert strip_private(printed, name=True) == kept


@pytest.mark.parametrize(
    "text",
    [
        "TESTOWNER FAMILY TRUST DATED 1/2/2003",
        "TESTOWNER 2019 LLC",
        "TESTOWNER X-RAY LLC",
        "LOT 5-X TESTHOUSE",
        "DOBSON TESTOWNER",
        "BORN FREE LLC",
        "SOCIAL SECURITY ADMINISTRATION",
        "DOB NOW permit 12345678",  # New York's Department of Buildings
        "ACCESS NO 1234 LLC",
        "MOSS NO 1234",
        "TESTHOUSE AT 1400 W",
        "",
    ],
)
def test_what_is_kept(text: str) -> None:
    assert strip_private(text, name=True) == text


def test_an_unlabeled_number_is_cut_only_from_names() -> None:
    assert strip_private("TESTOWNER ANN 000-00-0000", name=True) == "TESTOWNER ANN"
    assert strip_private("TESTOWNER TRUST NUMBER_000-00-0000", name=True).endswith("NUMBER_")
    assert strip_private("parcel 000-00-0000 sold") == "parcel 000-00-0000 sold"


def test_scrub_leaves_keys_and_provenance_alone() -> None:
    row = {"party_id": "p1", "raw_name": "TESTOWNER ANN DOB 1/2/1900", "record_key": "000-00-0000",
           "parcel_uid": "06:SSN 000-00-0000", "amount": 5, "suffix": None}  # fmt: skip
    log = [{"request": "https://x.test/?q=SSN 0000"}]
    out = scrub({"party": [row], "fetch_log": log})
    assert out["party"] == [{**row, "raw_name": "TESTOWNER ANN"}]
    assert out["fetch_log"] == log
    rest = scrub({"party": [{"party_id": "p1", "raw_name": "XXX-XX-0000-001"}]})
    assert rest["party"][0]["raw_name"] == "-"  # what is left of a number is no name
    assert row["raw_name"].endswith("1900")  # the caller's row is not changed


class Leaky(Tiny):
    """A source that prints a birth date and a Social Security number in its party names."""

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        ctx = RecordContext(fetched, "02", "r1", "party", {})
        yield ctx.source_record()
        for i, name in enumerate(("TESTOWNER ANN DOB 1/2/1900", "SSN 000-00-0000")):
            yield ctx.fact("party", party_id=f"p{i}", raw_name=name, party_kind="unknown",
                           org_form=None, org_name_norm=None, address_id=None)  # fmt: skip


def test_no_adapter_can_store_them(tmp_path: Path) -> None:
    db = str(tmp_path / "t.duckdb")
    ingest.run(Leaky(), db, tmp_path / "raw", [{}], fixed_clock(AT))
    names = connect(db).execute("SELECT party_id, raw_name FROM party ORDER BY 1").fetchall()
    assert names == [("p0", "TESTOWNER ANN"), ("p1", "-")]
