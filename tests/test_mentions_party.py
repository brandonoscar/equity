"""The mentions `party` column: a party-derived row (name, business, mailing address) carries
`source_id:party_id`; a parcel, document or case row carries NULL. The column is what lets a
two-step connection go from a value to the one entity's other records, not to everyone who
happens to share the name (piece 21 / PR 346)."""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity import mentions, remote_lookup


def _write(con: duckdb.DuckDBPyConnection, path: Path, select: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({select}) TO '{path}' (FORMAT parquet)")


def _lake(tmp: Path) -> Path:
    """One source where ACME LLC (party p1) grants on instrument i1 and owns parcel par1 — the
    same party in two different records — plus a second, same-named ACME (party p2) on i2."""
    con = duckdb.connect()
    src = "oh.test.recorder_index"
    d = tmp / "lake" / src
    _write(
        con,
        d / "party" / "0.parquet",
        "SELECT * FROM (VALUES "
        "('p1','ACME LLC','ORG','a1'), ('p2','ACME LLC','ORG',NULL), "
        "('p3','JANE DOE','PERSON','a1')) t(party_id, raw_name, party_kind, address_id) "
        f"CROSS JOIN (SELECT '{src}' source_id)",
    )
    _write(
        con,
        d / "address" / "0.parquet",
        "SELECT 'a1' address_id, '10 MAIN ST' line1, NULL line2, 'COLUMBUS' city, "
        "'OH' state, '43004' zip5",
    )
    _write(
        con,
        d / "instrument" / "0.parquet",
        "SELECT * FROM (VALUES ('i1','DOC123','DEED',DATE '2020-01-01'), "
        "('i2','DOC999','DEED',DATE '2021-02-02')) "
        f"t(instrument_uid, instrument_number, doc_type, recorded_on) "
        f"CROSS JOIN (SELECT '{src}' source_id)",
    )
    _write(
        con,
        d / "instrument_party" / "0.parquet",
        "SELECT * FROM (VALUES ('i1','p1','grantor'), ('i2','p2','grantor'), "
        "('i1','p3','grantee')) t(instrument_uid, party_id, role) "
        f"CROSS JOIN (SELECT '{src}' source_id)",
    )
    _write(
        con,
        d / "parcel" / "0.parquet",
        f"SELECT 'par1' parcel_uid, '123-45' parid_raw, NULL situs_address_id, '{src}' source_id",
    )
    _write(
        con,
        d / "owner_snapshot" / "0.parquet",
        "SELECT 'par1' parcel_uid, 'p1' party_id, DATE '2022-03-03' observed_on, "
        f"'{src}' source_id",
    )
    return tmp / "lake"


def test_party_column_present_and_scoped(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    out = tmp_path / "mentions"
    mentions.build(lake, ["oh.test.recorder_index"], out, "v1")
    con = duckdb.connect()
    files = [str(p) for p in (out / "v1" / "value").glob("*/*.parquet")]
    rows = con.execute(
        f"SELECT value, kind, role, record, party FROM read_parquet({files})"
    ).fetchall()
    by = {(v, k, role, rec): party for v, k, role, rec, party in rows}

    # ACME p1 appears as grantor on i1 and as owner of par1 — same party ref both times.
    assert by[("ACME LLC", "business", "grantor", "i1")] == "oh.test.recorder_index:p1"
    assert by[("ACME LLC", "business", "owner", "par1")] == "oh.test.recorder_index:p1"
    # The same-named second ACME (p2) is a different party ref, so the two never merge.
    assert by[("ACME LLC", "business", "grantor", "i2")] == "oh.test.recorder_index:p2"
    # A person's name row is scoped too.
    assert by[("JANE DOE", "name", "grantee", "i1")] == "oh.test.recorder_index:p3"
    # A mailing address carried through a party keeps that party's ref.
    assert any(
        k == "address" and role == "mailing" and party == "oh.test.recorder_index:p1"
        for (v, k, role, rec), party in by.items()
    )
    # Parcel, document and situs rows have no party.
    assert by[("DOC123", "document", "deed", "i1")] is None
    assert by[("par1", "parcel", "subject", "par1")] is None


def test_lookup_returns_party_and_reaches_both_records(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    out = tmp_path / "mentions"
    mentions.build(lake, ["oh.test.recorder_index"], out, "v1")
    blocks = remote_lookup.LocalBlocks(root=out)
    con = remote_lookup._con()
    key = remote_lookup.normalize(con, "business", "ACME LLC")
    res = remote_lookup.lookup(blocks, "v1", "value", key, con=con)
    assert res.rows, "ACME LLC should be found"
    assert all("party" in r for r in res.rows)
    # The one real ACME (p1) is reachable in two distinct records through its party ref.
    p1_records = {r["record"] for r in res.rows if r["party"] == "oh.test.recorder_index:p1"}
    assert p1_records == {"i1", "par1"}
    # The same-named p2 stays separate.
    assert {r["record"] for r in res.rows if r["party"] == "oh.test.recorder_index:p2"} == {"i2"}


def test_manifest_has_coverage(tmp_path: Path) -> None:
    import json

    lake = _lake(tmp_path)
    out = tmp_path / "mentions"
    mentions.build(lake, ["oh.test.recorder_index"], out, "v1")
    manifest = json.loads((out / "v1" / "_manifest.json").read_text())
    cover = manifest["coverage"]
    assert cover["states"] == ["oh"]
    src = cover["per_source"]["oh.test.recorder_index"]
    assert src["rows"] > 0
    # kinds present in the synthetic source
    assert "business" in src["kinds"] and "parcel" in src["kinds"]


def test_answer_distinguishes_not_covered_from_nothing_found(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    out = tmp_path / "mentions"
    mentions.build(lake, ["oh.test.recorder_index"], out, "v1")
    blocks = remote_lookup.LocalBlocks(root=out)

    hit = remote_lookup.answer(blocks, "v1", "business", "ACME LLC")
    assert hit["present"] is True
    assert hit["found"] > 0
    assert hit["hit_sources"] == ["oh.test.recorder_index"]
    assert "coverage" in hit and "not collected here" in hit["note"]

    # A name the build does not contain: found == 0, but coverage + note are still there, so a
    # caller can see this is "not in the covered sources", not "proven absent".
    miss = remote_lookup.answer(blocks, "v1", "name", "NOBODY MCNOWHERE")
    assert miss["present"] is True
    assert miss["found"] == 0
    assert miss["coverage"]["states"] == ["oh"]
    assert "not collected here" in miss["note"]

    # A build that is not present here reports present=False, never a bare empty result.
    absent = remote_lookup.answer(blocks, "v9", "name", "ACME LLC")
    assert absent["present"] is False
