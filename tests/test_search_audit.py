"""Search-index audit: a clean build audits clean, and a drop or a changed value in the index
is caught both ways (synthetic lake, pseudonymized)."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from equity import search_audit as sa
from equity import search_index as si


def _write_lake(lake: Path) -> str:
    """A one-source lake with a party table and an instrument table, plus the _counts.json
    FileSource needs. Names are pseudonyms."""
    sid = "zz.test.recorder_index"
    src = lake / sid
    con = duckdb.connect()
    parties = [
        (sid, "p1", "TESTOWNER ANN", "unknown"),
        (sid, "p2", "FIRST TEST BANK NA", "org"),
        (sid, "p3", "TESTOWNER BEN", "unknown"),
        (sid, "p4", "TESTOWNER CAM", "unknown"),
    ]
    (src / "party").mkdir(parents=True)
    con.execute(
        "CREATE TABLE party (source_id VARCHAR, party_id VARCHAR, raw_name VARCHAR, "
        "party_kind VARCHAR, superseded_at TIMESTAMP)"
    )
    con.executemany("INSERT INTO party VALUES (?, ?, ?, ?, NULL)", parties)
    con.execute(f"COPY party TO '{src / 'party' / 'p.parquet'}' (FORMAT parquet)")

    instruments = [(sid, "i1", "JUDGMENT_LIEN"), (sid, "i2", "DEED")]
    (src / "instrument").mkdir(parents=True)
    con.execute(
        "CREATE TABLE instrument (source_id VARCHAR, instrument_uid VARCHAR, "
        "doc_type VARCHAR, superseded_at TIMESTAMP)"
    )
    con.executemany("INSERT INTO instrument VALUES (?, ?, ?, NULL)", instruments)
    con.execute(f"COPY instrument TO '{src / 'instrument' / 'i.parquet'}' (FORMAT parquet)")

    (src / "_counts.json").write_text(
        json.dumps({"party": len(parties), "instrument": len(instruments)})
    )
    return sid


def _build(lake: Path, db: Path) -> None:
    con = si.connect(db)
    si.build(con, si.FileSource(lake), only=None, log=lambda _m: None)
    con.close()


def test_clean_build_audits_clean(tmp_path: Path) -> None:
    lake, db = tmp_path / "lake", tmp_path / "idx.duckdb"
    sid = _write_lake(lake)
    _build(lake, db)
    result = sa.run(db, lake)
    assert result["clean"] is True
    assert result["discrepancies"] == []
    # names (from party) and instruments were both audited for the source
    tables = {
        a.table
        for a in sa.audit_source(
            si.connect(db, read_only=True), si.FileSource(lake), sid, ["names", "instruments"]
        )
    }
    assert tables == {"names", "instruments"}


def test_dropped_row_is_missing_from_index(tmp_path: Path) -> None:
    lake, db = tmp_path / "lake", tmp_path / "idx.duckdb"
    _write_lake(lake)
    _build(lake, db)
    con = si.connect(db)
    con.execute("DELETE FROM names WHERE party_id = 'p1'")
    con.close()
    result = sa.run(db, lake)
    assert result["clean"] is False
    disc = [d for d in result["discrepancies"] if d["table"] == "names"]  # type: ignore[index]
    assert len(disc) == 1
    assert disc[0]["missing_from_index"] == 1 and disc[0]["extra_in_index"] == 0


def test_changed_value_is_caught_both_ways(tmp_path: Path) -> None:
    lake, db = tmp_path / "lake", tmp_path / "idx.duckdb"
    _write_lake(lake)
    _build(lake, db)
    con = si.connect(db)
    con.execute("UPDATE names SET raw_name = 'TESTOWNER ZZZ' WHERE party_id = 'p3'")
    con.close()
    result = sa.run(db, lake)
    disc = [d for d in result["discrepancies"] if d["table"] == "names"]  # type: ignore[index]
    assert len(disc) == 1
    # the lake still yields the original row (missing) and the index holds the changed one (extra)
    assert disc[0]["missing_from_index"] == 1 and disc[0]["extra_in_index"] == 1


def test_only_audits_indexed_sources(tmp_path: Path) -> None:
    lake, db = tmp_path / "lake", tmp_path / "idx.duckdb"
    _write_lake(lake)
    _build(lake, db)
    result = sa.run(db, lake, only=["zz.test.recorder_index", "zz.absent.source"])
    assert result["not_indexed"] == ["zz.absent.source"]
    assert result["clean"] is True
