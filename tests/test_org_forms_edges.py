"""Edge cases for the company forms check (org_forms in resolve.py). Invented names only."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import duckdb

from equity.matching.orgs import read_org
from equity.matching.resolve import run


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    p = path.with_suffix(".json")
    p.write_text("\n".join(json.dumps(r) for r in rows))
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [str(p)])
    con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")


def _addr(aid: str, line1: str | None, zip5: str | None) -> dict[str, Any]:
    return {"address_id": aid, "line1": line1, "zip5": zip5}


def _lake(tmp_path: Path, liens: dict[str, str], owners: dict[str, str]) -> Path:
    """One lien per debtor and one parcel per owner; debtor dN and owner oN share address N."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet",
           [_addr(f"a{k}", f"{k[1:]} TEST ST", "10001") for k in liens])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org",
         "org_name_norm": read_org(n).org_name_norm, "address_id": f"a{k}"}
        for k, n in liens.items()])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in liens])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in liens])  # fmt: skip
    _write(o / "address" / "0.parquet",
           [_addr(f"m{k}", f"{k[1:]} TEST ST", "10001") for k in owners])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org",
         "org_name_norm": read_org(n).org_name_norm, "address_id": f"m{k}"}
        for k, n in owners.items()])  # fmt: skip
    _write(o / "parcel" / "0.parquet",
           [{"parcel_uid": f"36061-{k}", "situs_address_id": None} for k in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"36061-{k}", "party_id": k} for k in owners])  # fmt: skip
    return lk


def _matches(out: Path) -> dict[str, tuple[Any, ...]]:
    return {r[0]: r[1:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip


def test_an_owner_alias_in_the_debtors_own_form_is_not_a_conflict(tmp_path: Path) -> None:
    """The matcher splits NKA, N/K/A, A.K.A., F.K.A., NOW KNOWN AS (resolve.ALIAS_MARK, periods
    dropped) and matches on the INC alias; org_conflict._ALIAS does not split them, reads the
    whole string's last form (LLC) and sends a same-address auto match to review. With plain
    AKA (the commit's own unit test) the same pair stays auto."""
    liens = {"d1": "TESTCO ALPHA INC", "d2": "TESTCO BRAVO INC", "d3": "TESTCO CHARLIE INC",
             "d4": "TESTCO DELTA INC", "d5": "TESTCO ECHO INC",
             "d6": "TESTCO FOXTROT INC"}  # fmt: skip
    owners = {
        "o1": "TESTCO ALPHA INC NKA TESTCO ALPHA LLC",
        "o2": "TESTCO BRAVO INC A.K.A. TESTCO BRAVO LLC",
        "o3": "TESTCO CHARLIE INC N/K/A TESTCO CHARLIE LLC",
        "o4": "TESTCO DELTA INC NOW KNOWN AS TESTCO DELTA LLC",
        "o5": "TESTCO ECHO INC AKA TESTCO ECHO LLC",  # control: passes today
        "o6": "TESTCO FOXTROT INC D.B.A. TESTCO GOLF LLC",
    }
    lk = _lake(tmp_path, liens, owners)  # debtor dN and owner oN: both at "N TEST ST"
    run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"])
    m = _matches(tmp_path / "out")
    assert {k: v[2] for k, v in m.items()} == {f"d{i}": "auto" for i in range(1, 7)}


def test_a_registry_conversion_takes_the_conflict_away(tmp_path: Path) -> None:
    """docs/org_conflict.md: a registry that shows one entity carrying both forms (a
    conversion) takes the conflict away, and the run reads the state's registries
    (registry_sources, e.g. ny.sos.name_history). org_forms passes no conversions, so a lien
    filed under the old INC name at the converted LLC's own address falls to review."""
    lk = _lake(tmp_path, {"d1": "TESTCO ALPHA INC"}, {"o1": "TESTCO ALPHA LLC"})
    _write(lk / "zz.sos" / "business" / "0.parquet", [
        {"sos_id": "100", "name": "TESTCO ALPHA INC", "status": "former name",
         "jurisdiction": "36"},
        {"sos_id": "100", "name": "TESTCO ALPHA LLC", "status": "active name",
         "jurisdiction": "36"}])  # fmt: skip
    run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"], registry_sources=["zz.sos"])
    assert _matches(tmp_path / "out")["d1"] == ("o1", "org_name_address", "auto")


def test_org_forms_loads_many_conflicts_quickly() -> None:
    """org_forms loads the conflicting name pairs with executemany, row by row (~0.4 ms a row
    in DuckDB); the rest of resolve.py loads Python results through a CSV (name_variant_table)
    for that reason. 20,000 conflicting pairs, a modest state, take ~9 s of the step."""
    from equity.matching.resolve import org_forms

    con = duckdb.connect()
    n = 20_000
    con.execute(f"""
        CREATE TEMP TABLE candidates AS SELECT 'd' || i AS debtor_party_id, 'i' || i AS
            instrument_uid, 'o' || i AS owner_party_id, 'p' || i AS parcel_uid,
            'org_name_zip' AS rule_id, 'TESTCO ' || i AS key FROM range({n}) t(i);
        CREATE TEMP TABLE debtors AS SELECT 'd' || i AS party_id, 'i' || i AS instrument_uid,
            'TESTCO ' || i || ' INC' AS raw_name, 'org' AS party_kind FROM range({n}) t(i);
        CREATE TEMP TABLE owners AS SELECT 'o' || i AS party_id, 'p' || i AS parcel_uid,
            'TESTCO ' || i || ' LLC' AS raw_name, 'org' AS party_kind FROM range({n}) t(i);
    """)
    start = time.perf_counter()
    org_forms(con)
    took = time.perf_counter() - start
    assert con.execute("SELECT count(*) FROM org_forms").fetchone() == (n,)
    # Loaded through a CSV: about 1 s here; the row-by-row insert took 9 s. Room for slow CI.
    assert took < 6.0, f"org_forms took {took:.1f} s for {n} conflicting pairs"
