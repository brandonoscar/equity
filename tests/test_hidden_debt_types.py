"""Hospital liens among Colorado's state lien filings never reach a people run (PR 511's line
for the matcher: restricted_filter hides whole sources; these sit beside a source's other
liens). Names are invented."""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity.matching.resolve import run
from tests.test_resolve import _write


def _lake(lk: Path, source: str) -> None:
    d, o = lk / source, lk / "zz.parcels"
    liens = {  # instrument: (debtor party, printed type, doc type)
        "i1": ("d1", "Hospital lien", "STATUTORY_LIEN"),
        "i2": ("d2", "Hospital lien amendment-termination", "STATUTORY_LIEN"),
        "i3": ("d3", "Statutory lien", "STATUTORY_LIEN"),
        "i4": ("d4", "Federal tax lien", "TAX_LIEN_FEDERAL"),
    }
    _write(d / "address" / "0.parquet", [
        {"address_id": f"a{n}", "line1": f"{n} TEST ST", "city": "DENVER", "zip5": "80202"}
        for n in range(1, 5)])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": f"TESTOWNER {w}", "party_kind": "person",
         "org_name_norm": None, "address_id": f"a{n}"}
        for n, w in enumerate(("ALPHA", "BRAVO", "CHARLIE", "DELTA"), 1)])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": i, "source_id": source, "doc_type": t, "doc_type_raw": raw,
         "recorded_on": "2024-01-01", "principal_amount": 1000.0}
        for i, (_, raw, t) in liens.items()])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": i, "party_id": p, "role": "debtor"}
        for i, (p, _, _) in liens.items()])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        {"address_id": f"m{n}", "line1": f"{n} TEST ST", "city": "DENVER", "zip5": "80202"}
        for n in range(1, 5)])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"o{n}", "raw_name": f"TESTOWNER {w}", "party_kind": "person",
         "org_name_norm": None, "address_id": f"m{n}"}
        for n, w in enumerate(("ALPHA", "BRAVO", "CHARLIE", "DELTA"), 1)])  # fmt: skip
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": f"p{n}", "party_id": f"o{n}"} for n in range(1, 5)],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"p{n}", "situs_address_id": None} for n in range(1, 5)],
    )


def _matched(out: Path) -> set[str]:
    return {
        r[0]
        for r in duckdb.connect()
        .execute(f"SELECT DISTINCT instrument_uid FROM '{out.as_posix()}/matches.parquet'")
        .fetchall()
    }


def test_colorado_hospital_liens_never_reach_a_people_run(tmp_path: Path) -> None:
    """A hospital lien and its amendment are left out; the same debtor shapes on a statutory
    lien of another kind and a federal tax lien still match."""
    lk = tmp_path / "lake"
    _lake(lk, "co.sos.ucc")
    types = {"co.sos.ucc": ["TAX_LIEN_FEDERAL", "STATUTORY_LIEN"]}
    out = tmp_path / "out"
    run(lk, out, ["co.sos.ucc"], ["zz.parcels"], debtor_doc_types=types)
    assert _matched(out) == {"i3", "i4"}


def test_a_printed_type_is_read_this_way_only_where_it_names_the_lien(tmp_path: Path) -> None:
    """Another source's printed type can be a business's name ("... ANIMAL HOSPITAL"): only a
    recorder index with a config and Colorado's filings are read by their printed type."""
    lk = tmp_path / "lake"
    _lake(lk, "zz.liens")
    out = tmp_path / "out"
    run(lk, out, ["zz.liens"], ["zz.parcels"])
    assert _matched(out) == {"i1", "i2", "i3", "i4"}
