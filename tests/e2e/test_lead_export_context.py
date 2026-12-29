"""`equity.lead_export export --index`: parcel context columns from a synthetic search index
(the facts_receivable_exempt_org_and_listings world plus a deed), beside a run's tables.
Without --index the CSV is the run's own columns only, byte for byte."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity import lead_export
from tests.e2e.test_scenarios import SCENARIOS, _index
from tests.e2e.world import write_derived, write_sources

WORLD = next(p for p in SCENARIOS if p.stem == "facts_receivable_exempt_org_and_listings")
# The run's own columns (EXPORT_SQL), in order: what a CSV without --index holds.
RUN_COLUMNS = [
    "claim_uid", "claim_kind", "source_id", "debt_kind", "legal_form", "amount", "claim_on",
    "payoffs", "holder_names", "holder_sos_ids", "holder_registry_status",
    "holder_registry_address",
    "attorney_names", "debtor_names", "person_ids", "debtor_party_ids", "reasons",
    "parcels_matched", "parcels", "counties", "parcel_value", "equity_est", "contacts",
    "last_contact_on",
]  # fmt: skip


def _claim(uid: str, amount: int, parties: list[str], people: list[str]) -> dict[str, Any]:
    return {"claim_uid": uid, "is_claim": True, "released": False, "amount": amount,
            "claim_kind": "recorded_lien", "source_id": "oh.cuyahoga.recorder",
            "debt_kind": "judgment", "legal_form": "recorded_lien", "claim_on": "2025-01-15",
            "creditor_names": ["TESTOWNER CREDIT LLC"], "attorney_names": ["-"],
            "person_ids": people, "debtor_party_ids": parties}  # fmt: skip


def _world(tmp: Path) -> tuple[Path, Path, Path]:
    sources = yaml.safe_load(WORLD.read_text())["sources"]
    rec = sources["oh.cuyahoga.recorder"]
    # a deed vesting parcel 39035-0001 in the foundation and a co-grantee printed JTWROS
    rec["party"] += [{"party_id": "g0", "raw_name": "TESTOWNER SELLER"},
                     {"party_id": "g1", "raw_name": "TESTOWNER HELPING HANDS FOUNDATION",
                      "party_kind": "org"},
                     {"party_id": "g2", "raw_name": "TESTOWNER EPSILON JTWROS"}]  # fmt: skip
    rec["instrument"].append({"instrument_uid": "dd1", "doc_type": "DEED",
                              "recorded_on": "2019-05-01"})  # fmt: skip
    rec["instrument_party"] += [
        {"instrument_uid": "dd1", "party_id": "g0", "role": "grantor"},
        {"instrument_uid": "dd1", "party_id": "g1", "role": "grantee"},
        {"instrument_uid": "dd1", "party_id": "g2", "role": "grantee"},
    ]
    rec["instrument_parcel"].append({"instrument_uid": "dd1", "parcel_uid": "39035-0001"})
    lake, db = tmp / "lake", tmp / "index.duckdb"
    write_sources(lake, sources)
    write_derived(lake, {"oh": {
        "claims": [_claim("j1", 25000, ["d1"], ["p1"]), _claim("j2", 1000, ["c9"], [])],
        "matches": [{"instrument_uid": "j1", "parcel_uid": "39035-0001", "decision": "auto",
                     "debtor_party_id": "d1"}],
        "people": [{"person_id": "p1", "name": "TESTOWNER HELPING HANDS FOUNDATION"}],
    }})  # fmt: skip
    _index(lake, db).close()
    return lake, lake.parent / "derived", db


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def test_export_index_adds_parcel_context_and_leaves_the_plain_export_alone(
    tmp_path: Path,
) -> None:
    lake, derived, db = _world(tmp_path)
    log = tmp_path / "contacts.jsonl"
    plain, again, ctx = tmp_path / "plain.csv", tmp_path / "again.csv", tmp_path / "ctx.csv"
    kw: dict[str, Any] = {
        "derived": derived,
        "lake": lake,
        "log": log,
        "freshness_cache": tmp_path / "none.json",
        "as_of": date(2026, 1, 15),
    }
    assert lead_export.export("OH", plain, **kw) == 2
    assert lead_export.export("OH", again, **kw) == 2
    assert lead_export.export("OH", ctx, index=db, **kw) == 2

    # without --index: the run's own columns and the source's read date only, the same bytes
    # every time, and the same cells as the --index export's first columns
    dated = list(lead_export.DATE_COLUMNS)
    assert plain.read_bytes() == again.read_bytes()
    assert plain.read_text().splitlines()[0].split(",") == RUN_COLUMNS + dated
    rows = _read(ctx)
    assert list(rows[0]) == RUN_COLUMNS + list(lead_export.CONTEXT_COLUMNS) + dated
    assert [{c: r[c] for c in RUN_COLUMNS + dated} for r in rows] == _read(plain)
    # this lake keeps no fetch log: the read date is not known, and that is flagged
    assert {(r["source_read_basis"], r["source_stale"][:13]) for r in rows} == {
        ("not known", "debt source o")}  # fmt: skip

    j1, j2 = rows
    assert j1["claim_uid"] == "j1" and j1["parcels"] == "39035-0001"
    assert j1["parcel_listings"] == ("39035-0001 building_permit 1 (owner name key 1, 2024-07-01)")
    assert j1["parcel_chain_open_holders"] == (
        "39035-0001 TESTOWNER EPSILON JTWROS (oh.cuyahoga.recorder:g2, from 2019-05-01, "
        "tenancy joint_survivorship); 39035-0001 TESTOWNER HELPING HANDS FOUNDATION "
        "(oh.cuyahoga.recorder:g1, from 2019-05-01)")  # fmt: skip
    assert j1["rental_name_list_matches"] == "2"
    assert j1["rental_name_list_same_address"] == "1"
    assert j1["rental_name_list_refs"] == (
        "oh.cleveland.rental_registrations:r1 same_name_key_and_address; "
        "oh.cleveland.rental_registrations:r2 same_name_key")  # fmt: skip
    # no matched parcel: nothing to add, never a guess
    assert j2["claim_uid"] == "j2"
    assert [j2[c] for c in lead_export.CONTEXT_COLUMNS] == ["", "", "0", "0", ""]


def test_export_index_must_exist(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    write_derived(lake, {"oh": {"claims": [_claim("j1", 25000, ["d1"], ["p1"])]}})
    with pytest.raises(FileNotFoundError, match="no search index"):
        lead_export.export("OH", tmp_path / "x.csv", derived=lake.parent / "derived", lake=lake,
                           log=tmp_path / "c.jsonl", index=tmp_path / "missing.duckdb")  # fmt: skip


def test_every_context_column_is_documented_as_a_fact() -> None:
    docs = lead_export.CONTEXT_COLUMNS
    assert all(docs.values())
    assert "lead, never identity" in docs["rental_name_list_matches"]
    assert "lead, never identity" in docs["parcel_listings"]
