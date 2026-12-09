"""Ingest runner: raw bytes kept, provenance loaded first, partitions planned. Offline."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest

from equity import ingest
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.rows import RecordContext
from equity.quality.gates import provenance_violations
from equity.schema.clock import fixed_clock
from equity.schema.migrate import connect

AT = datetime(2026, 11, 15, tzinfo=UTC)


class Tiny(Adapter):
    source_id: ClassVar[str] = "test.tiny"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"

    def source_row(self) -> Mapping[str, Any]:
        return {"source_id": self.source_id, "kind": "fixture", "jurisdiction": "99001",
                "access_method": "fixture", "base_url": "mem://", "terms_summary": "t",
                "cost_model": "free"}  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        body = json.dumps({"ids": request.params.get("ids", "1,2").split(",")}).encode()
        return Fetched(self.source_id, f"mem://tiny?{request.params}", AT, 200, body, "json")

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        for pid in json.loads(fetched.content)["ids"]:
            ctx = RecordContext(fetched, "99001", pid, "row", {"id": pid})
            yield ctx.fact("parcel", parcel_uid=f"99001-{pid}", parid_raw=pid)
            yield ctx.source_record()  # deliberately after the fact: loader must reorder

    def health(self) -> HealthReport:  # pragma: no cover - not exercised offline
        return HealthReport(self.source_id, True, AT, "ok")


class Planned(Tiny):
    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"ids": "1"}
        yield {"ids": "2,3"}


def test_run_stores_raw_and_loads(tmp_path: Path) -> None:
    lines: list[str] = []
    db = str(tmp_path / "x.duckdb")
    stats = ingest.run(Tiny(), db, tmp_path / "raw", [{"ids": "1,2"}], fixed_clock(AT),
                       log=lines.append)  # fmt: skip
    assert stats.by_table["parcel"] == 2
    assert lines and "+" in lines[0]
    raws = list((tmp_path / "raw" / "test.tiny").glob("*.gz"))
    assert len(raws) == 1
    with gzip.open(raws[0]) as fh:
        assert json.loads(fh.read())["ids"] == ["1", "2"]
    con = connect(db)
    assert provenance_violations(con, ["parcel"]) == []
    assert con.execute("SELECT raw_path FROM fetch_log").fetchone()[0].endswith(".gz")  # type: ignore[index]


def test_partitions_default_and_planned() -> None:
    assert list(ingest.partitions(Tiny())) == [{}]
    assert list(ingest.partitions(Planned())) == [{"ids": "1"}, {"ids": "2,3"}]


def test_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Planned)
    db = tmp_path / "sub" / "x.duckdb"
    assert ingest.main(["test.tiny", "--db", str(db), "--raw", str(tmp_path / "r"), "--all"]) == 0
    out = capsys.readouterr().out
    assert '"parcel": 3' in out
    assert ingest.main(["test.tiny", "--db", str(db), "--raw", str(tmp_path / "r"),
                        "--partition", "ids=1"]) == 0  # fmt: skip
    second = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    # Same request at the same (fixed) instant = the same fetch: everything is a no-op.
    assert second["inserted"] == 0
    assert second["unchanged"] == 4  # source, fetch_log, source_record, parcel


class Owners(Tiny):
    """Three owners of one parcel: entireties stated, a half share stated, a plain name."""

    NAMES: ClassVar[dict[str, str]] = {
        "o1": "SMITH JOHN & JANE TEN ENT",
        "o2": "DOE MARY 1/2 INT",
        "o3": "ROE RICHARD",
    }

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        ctx = RecordContext(fetched, "99001", "p1", "row", {"id": "p1"})
        yield ctx.source_record()
        yield ctx.fact("parcel", parcel_uid="99001-p1", parid_raw="p1")
        for seq, (pid, name) in enumerate(self.NAMES.items(), 1):
            yield ctx.fact("party", party_id=pid, raw_name=name, party_kind="person",
                           org_name_norm=None, address_id=None)  # fmt: skip
            yield ctx.fact("owner_snapshot", parcel_uid="99001-p1", owner_seq=seq,
                           party_id=pid, deed_book=None, deed_page=None, owner_type=None,
                           observed_on=AT.date())  # fmt: skip


def test_owner_strings_that_state_a_form_or_share_become_title_vesting(tmp_path: Path) -> None:
    db = str(tmp_path / "x.duckdb")
    ingest.run(Owners(), db, tmp_path / "raw", [{}], fixed_clock(AT), log=lambda _: None)
    con = connect(db)
    rows = con.execute(
        "SELECT party_id, tenancy_form, CAST(share_pct AS DOUBLE), share_stated, valid_from "
        "FROM title_vesting ORDER BY party_id").fetchall()  # fmt: skip
    assert rows == [("o1", "entireties", None, False, AT.date()),
                    ("o2", "unknown", 50.0, True, AT.date())]  # fmt: skip
    assert provenance_violations(con, ["title_vesting"]) == []


class Values(Tiny):
    """p1's 2025 roll (appraised and assessed), a 2027 roll after retrieval, a one-lot deed
    with a price, a two-lot deed and a deed with no price."""

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        ctx = RecordContext(fetched, "99001", "p1", "row", {"id": "p1"})
        yield ctx.source_record()
        yield ctx.fact("parcel", parcel_uid="99001-p1", parid_raw="p1")
        for year, total, assessed in ((2025, 300000, 120000), (2027, 310000, None)):
            yield ctx.fact("parcel_assessment", parcel_uid="99001-p1", tax_year=year,
                           appraised_land=None, appraised_bldg=None, appraised_total=total,
                           assessed_value=assessed, tax_class=None,
                           valid_from=f"{year}-01-01", valid_to=None)  # fmt: skip
        for uid, price, lots in (("k1", 250000, ["99001-p1"]),
                                 ("k2", 900000, ["99001-p1", "99001-p2"]),
                                 ("k3", None, ["99001-p1"])):  # fmt: skip
            yield ctx.fact("instrument", instrument_uid=uid, instrument_number=uid,
                           book_type=None, book=None, page=None, doc_type_raw="DEED",
                           doc_type="DEED", recorded_on="2024-05-01", recorded_seq=None,
                           executed_on=None, consideration=price, principal_amount=None,
                           max_secured_amount=None, maturity_date=None,
                           amount_source=None, legal_desc_raw=None)  # fmt: skip
            for lot in lots:
                yield ctx.fact("instrument_parcel", instrument_uid=uid, parcel_uid=lot,
                               method="index_parcel_id",
                               evidence={"source_fields": "lot"})  # fmt: skip


def test_rolls_and_one_lot_deed_prices_become_value_estimates(tmp_path: Path) -> None:
    db = str(tmp_path / "x.duckdb")
    ingest.run(Values(), db, tmp_path / "raw", [{}], fixed_clock(AT), log=lambda _: None)
    con = connect(db)
    rows = con.execute(
        "SELECT basis, provider, as_of, CAST(value AS DOUBLE) FROM value_estimate "
        "ORDER BY as_of, basis").fetchall()  # fmt: skip
    assert rows == [
        ("sale_price", "test.tiny", date(2024, 5, 1), 250000.0),
        ("appraised", "test.tiny", date(2025, 1, 1), 300000.0),
        ("assessed", "test.tiny", date(2025, 1, 1), 120000.0),
    ]  # the 2027 value is dated after retrieval; k2 names two lots; k3 has no price
    assert provenance_violations(con, ["value_estimate"]) == []
