"""ACRIS citations by CRFN or reel and page resolved to instrument_ref rows. Offline, synthetic
lake (document ids, CRFNs and reels are made up; no real record)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import ref_links

SRC = "ny.nyc.acris.real"
BK = "36047"  # Brooklyn (borough 3)
QN = "36081"  # Queens (borough 4)
TYPES = {"recorded_on": "DATE", "retrieved_at": "TIMESTAMPTZ", "superseded_at": "TIMESTAMPTZ"}


def _part(lake: Path, table: str, rows: list[dict[str, Any]], name: str = "00000") -> None:
    folder = lake / SRC / table
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / "0.json"
    src.write_text("\n".join(json.dumps(r) for r in rows))
    types = {k: "VARCHAR" for k in rows[0]} | {k: t for k, t in TYPES.items() if k in rows[0]}
    duckdb.connect().execute(
        f"COPY (SELECT * FROM read_json('{src.as_posix()}', columns={types})) "
        f"TO '{(folder / f'{name}.parquet').as_posix()}' (FORMAT parquet)"
    )
    src.unlink()


def _prov(doc: str, old: bool = False) -> dict[str, Any]:
    return {"source_id": SRC, "source_record_id": f"sr-{doc}", "jurisdiction": BK,
            "record_key": doc, "source_uri": "https://data.cityofnewyork.us/x",
            "retrieved_at": "2026-12-01T00:00:00Z", "content_sha256": "a" * 64,
            "superseded_at": "2026-12-02T00:00:00Z" if old else None}  # fmt: skip


def _doc(doc: str, on: str, number: str | None = None, reel: str | None = None,
         page: str | None = None, county: str | None = BK,
         old: bool = False) -> dict[str, Any]:  # fmt: skip
    return {"instrument_uid": f"ny.nyc.acris:{doc}", "instrument_number": number or doc,
            "book_type": "REEL" if reel else None, "book": reel, "page": page,
            "recorded_on": on, **_prov(doc, old), "jurisdiction": county}  # fmt: skip


def _cites(doc: str, ref_type: str = "releases", crfns: tuple[str, ...] = (),
           reels: tuple[tuple[int, int, int, int], ...] = (),
           old: bool = False) -> dict[str, Any]:  # fmt: skip
    detail = {"document_id": doc, "ref_type": ref_type, "crfns": list(crfns),
              "reels": [dict(zip(("year", "borough", "reel", "page"), r, strict=True))
                        for r in reels]}  # fmt: skip
    return {"issue_code": "unresolved_reference", "target_table": "instrument_ref",
            "detail": json.dumps(detail), **_prov(doc, old)}  # fmt: skip


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    _part(lake, "instrument", [
        _doc("M1", "2013-05-01", number="2013000000101"),  # a mortgage, cited by CRFN
        _doc("S1", "2015-01-02", number="2015000000201"),  # its satisfaction
        _doc("M2", "1994-03-01", reel="1234", page="0056"),  # cited by reel and page
        _doc("S2", "2004-07-01", number="2004000000301"),
        _doc("M3", "1995-03-01", reel="1234", page="56"),  # same reel/page, another year
        _doc("D1", "2016-01-01", number="2016000000401"),  # two documents, one CRFN
        _doc("D2", "2016-01-01", number="2016000000401"),
        _doc("S3", "2017-01-01", number="2017000000501"),
        _doc("S4", "2010-01-01", number="2010000000601"),  # cites a later document
        _doc("S5", "2015-02-01", number="2015000000701"),  # cites a CRFN nobody has
        _doc("P1", "2018-01-01", number="2018000000801"),  # partial release, one parcel
        _doc("P2", "2018-02-01", number="2018000000901"),  # partial release, two parcels
        _doc("S6", "2015-03-01", number="2015000001001"),  # already cited by document_id
        _doc("M4", "1996-01-01", reel="77", page="8", county=QN),  # a Queens reel
        _doc("S7", "2005-01-01", number="2005000001101"),
        _doc("S8", "2005-02-01", number="2005000001201"),  # same reel, wrong borough
        _doc("S9", "2005-03-01", number="2005000001301"),  # superseded citation only
        _doc("A1", "2019-01-01", number="2019000001401"),  # an assignment
        _doc("MX", "1996-02-01", reel="77", page="8", county=None),  # no county
        _doc("SX", "2006-01-01", number="2006000001501"),  # cites borough 9: no such county
        _doc("MB", "2011-01-01", number="2011000001601"),  # a blanket mortgage on lots 1 and 2
        _doc("RA", "2012-01-01", number="2012000001701"),  # released on both lots (and lot 3)
        _doc("RS", "2012-02-01", number="2012000001801"),  # released on lot 1 only
        _doc("RN", "2012-03-01", number="2012000001901"),  # released on lot 3 only
    ])  # fmt: skip
    _part(lake, "data_issue", [
        _cites("S1", crfns=("2013000000101",)),
        _cites("S2", reels=((1994, 3, 1234, 56),)),
        _cites("S3", crfns=("2016000000401",)),
        _cites("S4", crfns=("2015000000201",)),
        _cites("S5", crfns=("2015999999999",)),
        _cites("P1", "partial_release", crfns=("2013000000101",)),
        _cites("P2", "partial_release", crfns=("2013000000101",)),
        _cites("S6", crfns=("2013000000101",)),
        _cites("S7", reels=((1996, 4, 77, 8),)),
        _cites("S8", reels=((1996, 3, 77, 8),)),
        _cites("S9", crfns=("2013000000101",), old=True),
        _cites("A1", "assigns", crfns=("2013000000101",), reels=((0, 3, 1234, 56),)),
        _cites("NOTLOADED", crfns=("2013000000101",)),
        _cites("SX", reels=((1996, 9, 77, 8),)),
        _cites("RA", crfns=("2011000001601",)),
        _cites("RS", crfns=("2011000001601",)),
        _cites("RN", crfns=("2011000001601",)),
    ])  # fmt: skip
    _part(lake, "instrument_parcel", [
        {"instrument_uid": "ny.nyc.acris:P1", "parcel_uid": f"{BK}-6101003000010001",
         **_prov("P1")},
        {"instrument_uid": "ny.nyc.acris:P2", "parcel_uid": f"{BK}-6101003000010001",
         **_prov("P2")},
        {"instrument_uid": "ny.nyc.acris:P2", "parcel_uid": f"{BK}-6101003000010002",
         **_prov("P2")},
        *[{"instrument_uid": f"ny.nyc.acris:{doc}", "parcel_uid": f"{BK}-610200400000{lot}",
           **_prov(doc)}
          for doc, lots in (("MB", "12"), ("RA", "123"), ("RS", "1"), ("RN", "3"))
          for lot in lots],
        # a superseded lot of the mortgage does not count
        {"instrument_uid": "ny.nyc.acris:MB", "parcel_uid": f"{BK}-6102004000009",
         **_prov("MB", old=True)},
    ])  # fmt: skip
    _part(lake, "instrument_ref", [
        {"from_uid": "ny.nyc.acris:S6", "to_uid": "ny.nyc.acris:M1", "ref_type": "releases",
         "method": "index_xref", **_prov("S6")},
    ])  # fmt: skip
    return lake


def _pairs(rows: list[dict[str, Any]]) -> set[tuple[str, str, str]]:
    return {(r["from_uid"].split(":")[1], r["to_uid"].split(":")[1], r["ref_type"]) for r in rows}


def test_citations_resolve_only_to_one_earlier_document(lake: Path) -> None:
    rows, tally = ref_links.resolve(lake, SRC)
    assert _pairs(rows) == {
        ("S1", "M1", "releases"),  # CRFN
        ("S2", "M2", "releases"),  # reel and page in the reel's year, leading zeros ignored
        ("P1", "M1", "partial_release"),  # partial release of a one-parcel document
        ("S7", "M4", "releases"),  # the borough picks the county
        ("A1", "M1", "assigns"),  # an assignment; its year-0 reel citation is not read
        ("RA", "MB", "releases"),  # recorded on every lot of the blanket mortgage
    }  # RS (some of its lots) and RN (none of them) free lots, not the mortgage
    assert tally == {"linked": 6, "linked_lots_together": 0, "already_linked": 1, "no_document": 3,
                     "several_documents": 1, "cites_itself": 0, "cited_is_later": 1,
                     "citing_not_loaded": 1, "scope_ambiguous": 1,
                     "release_misses_lots": 2}  # fmt: skip
    p1 = next(r for r in rows if r["ref_type"] == "partial_release")
    assert p1["scope_parcel_uid"] == f"{BK}-6101003000010001"
    s1 = next(r for r in rows if r["from_uid"].endswith(":S1"))
    assert s1["method"] == "index_xref" and s1["scope_parcel_uid"] is None
    assert s1["source_record_id"] == "sr-S1" and s1["content_sha256"] == "a" * 64


def test_releases_that_cover_the_lots_together_link_on_the_last(tmp_path: Path) -> None:
    """A mortgage on two lots, satisfied by one satisfaction on each (MT), or by a partial
    release on one lot and a satisfaction on the other (MU): the release that completes the
    cover is linked, not the one before it. One on a single lot of three, with no other, still
    frees no mortgage (MV)."""
    lake = tmp_path / "lake"
    _part(lake, "instrument", [
        _doc("MT", "2010-01-01", number="2010000002001"),
        _doc("T1", "2014-01-01", number="2014000002101"),  # satisfied on lot 1
        _doc("T2", "2014-06-01", number="2014000002201"),  # satisfied on lot 2: completes it
        _doc("T3", "2015-01-01", number="2015000002301"),  # satisfied again on lot 1, after
        _doc("MU", "2010-02-01", number="2010000002401"),
        _doc("PU", "2015-01-01", number="2015000002501"),  # partial release of lot 2
        _doc("TU", "2015-06-01", number="2015000002601"),  # satisfied on lot 1: completes it
        _doc("MV", "2010-03-01", number="2010000002701"),
        _doc("TV", "2016-01-01", number="2016000002801"),  # satisfied on lot 1 of 3 only
    ])  # fmt: skip
    _part(lake, "data_issue", [
        _cites("T1", crfns=("2010000002001",)),
        _cites("T2", crfns=("2010000002001",)),
        _cites("T3", crfns=("2010000002001",)),
        _cites("PU", "partial_release", crfns=("2010000002401",)),
        _cites("TU", crfns=("2010000002401",)),
        _cites("TV", crfns=("2010000002701",)),
    ])  # fmt: skip
    lots = {"MT": "12", "T1": "1", "T2": "2", "T3": "1", "MU": "12", "PU": "2", "TU": "1",
            "MV": "123", "TV": "1"}  # fmt: skip
    _part(lake, "instrument_parcel", [
        {"instrument_uid": f"ny.nyc.acris:{doc}", "parcel_uid": f"{BK}-610300500000{lot}",
         **_prov(doc)} for doc, ls in lots.items() for lot in ls
    ])  # fmt: skip
    rows, tally = ref_links.resolve(lake, SRC)
    assert _pairs(rows) == {
        ("T2", "MT", "releases"),
        ("PU", "MU", "partial_release"),
        ("TU", "MU", "releases"),
    }
    assert tally["linked_lots_together"] == 2 and tally["release_misses_lots"] == 3


def test_run_writes_beside_the_sources_refs_and_counts_them(lake: Path) -> None:
    counts = lake / SRC / "_counts.json"
    counts.write_text(json.dumps({"instrument_ref": 1}))
    parts = lake / SRC / "_parts"
    parts.mkdir()
    (parts / "00000.json").write_text(
        json.dumps(
            {
                "counts": {
                    "instrument": 24,
                    "data_issue": 17,
                    "instrument_parcel": 11,
                    "instrument_ref": 1,
                }
            }
        )
    )
    logged: list[str] = []
    assert ref_links.run(lake, [SRC], logged.append) == {SRC: 6}
    out = lake / SRC / "instrument_ref" / ref_links.FILE
    got = duckdb.connect().execute(f"SELECT from_uid, to_uid, method, row_id IS NOT NULL "
                                   f"FROM '{out.as_posix()}' ORDER BY 1").fetchall()  # fmt: skip
    assert len(got) == 6 and all(m == "index_xref" and has_id for _f, _t, m, has_id in got)
    assert json.loads(counts.read_text())["instrument_ref"] == 7
    assert logged and logged[0].startswith(f"{SRC}: 6 references (linked 6")
    # a second run reads the source's own refs, not its earlier output: the same rows
    assert ref_links.run(lake, [SRC], logged.append) == {SRC: 6}
    assert json.loads(counts.read_text())["instrument_ref"] == 7


def test_a_missing_part_stops_the_run(lake: Path) -> None:
    parts = lake / SRC / "_parts"
    parts.mkdir()
    (parts / "00001.json").write_text(json.dumps({"counts": {"data_issue": 4}}))
    with pytest.raises(RuntimeError, match="pull them first"):
        ref_links.resolve(lake, SRC)


def test_unknown_source_and_absent_source(lake: Path) -> None:
    with pytest.raises(SystemExit):
        ref_links.run(lake, ["zz.other"])
    logged: list[str] = []
    assert ref_links.run(lake, ["ny.nyc.acris.personal"], logged.append) == {}
    assert logged == [f"ny.nyc.acris.personal: not in {lake}"]


def test_batches_hold_the_same_rows(lake: Path) -> None:
    whole, _ = ref_links.resolve(lake, SRC)
    tally: dict[str, int] = {}
    batches = list(ref_links.links(lake, SRC, tally, batch=2))
    assert [len(b) for b in batches] == [2, 2, 2]
    assert [r for b in batches for r in b] == whole and tally["linked"] == 6
