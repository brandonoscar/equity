"""AZ-PIMA with street_town: edge cases. Names and streets are invented."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from equity.matching import resolve
from equity.matching.resolve import run


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    j = path.with_suffix(".json")
    j.write_text("\n".join(json.dumps(r) for r in rows))
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [str(j)])
    con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")


def test_a_pima_code_lien_at_a_street_in_another_zip_is_not_automatic(tmp_path: Path) -> None:
    """The reason given for Pima is that its roll's property addresses carry no ZIP. But the
    Tucson code liens do carry a ZIP (Zip_Code), and the owners a Pima run meets from the owner
    lookup (crossstate) carry mailing ZIPs. street_town ignores ZIPs on both sides, so a lien
    at 100 N TEST ST, TUCSON 85705 and an owner of the same name mailed at 100 N TEST ST,
    TUCSON 85745 (two places) become an automatic match; without it they do not match at all."""
    spec = resolve.STATES["AZ-PIMA"]
    lk = tmp_path / "lake"
    d, o = lk / "az.debts", lk / "az.parcels"
    _write(
        d / "address" / "0.parquet",
        [{"address_id": "a1", "line1": "100 N TEST ST", "city": "TUCSON", "zip5": "85705"}],
    )
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "TESTOWNER ALPHA", "party_kind": "person",
         "org_name_norm": None, "address_id": "a1"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "az.debts", "doc_type": "STATUTORY_LIEN",
         "recorded_on": "2023-01-01", "principal_amount": 10.0}])  # fmt: skip
    _write(
        o / "address" / "0.parquet",
        [
            {"address_id": "m1", "line1": "100 N TEST ST", "city": "TUCSON", "zip5": "85745"},
            {"address_id": "s1", "line1": "7 W OTHER TEST ST", "city": "TUCSON", "zip5": None},
        ],
    )
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "TESTOWNER ALPHA", "party_kind": "person",
         "org_name_norm": None, "address_id": "m1"}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "p1", "party_id": "o1"}])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p1", "situs_address_id": "s1"}])
    out = tmp_path / "out"
    run(lk, out, ["az.debts"], ["az.parcels"], street_town=bool(spec.get("street_town")),
        parcel_on_lien=bool(spec.get("parcel_on_lien")))  # fmt: skip
    got = (
        duckdb.connect()
        .execute(f"SELECT rule_id, decision FROM '{out.as_posix()}/matches.parquet'")
        .fetchall()
    )
    assert ("person_name_street_town", "auto") not in got, got
