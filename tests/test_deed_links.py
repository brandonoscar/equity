"""Recorded deeds linked to parcels by the roll's deed book and page. Offline, synthetic lake."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import deed_links

REC, ROLL = "zz.rec", "zz.parcels"
SPEC = deed_links.parse({"recorders": {REC: {"parcels": ROLL, "doc_types": ["DEED"]}}})[REC]


def _part(lake: Path, source: str, table: str, rows: list[dict[str, Any]]) -> None:
    folder = lake / source / table
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / "0.json"
    src.write_text("\n".join(json.dumps(r) for r in rows))
    types = {k: "VARCHAR" for k in rows[0]} | {
        k: t for k, t in (("recorded_on", "DATE"), ("observed_on", "DATE"),
                          ("retrieved_at", "TIMESTAMPTZ"), ("superseded_at", "TIMESTAMPTZ"))
        if k in rows[0]}  # fmt: skip
    duckdb.connect().execute(
        f"COPY (SELECT * FROM read_json('{src.as_posix()}', columns={types})) "
        f"TO '{(folder / '00000.parquet').as_posix()}' (FORMAT parquet)"
    )
    src.unlink()


def _doc(uid: str, book: str | None, page: str | None, doc_type: str = "DEED",
         on: str = "2020-05-01", county: str = "99001",
         old: bool = False) -> dict[str, Any]:  # fmt: skip
    return {"instrument_uid": uid, "book": book, "page": page, "doc_type": doc_type,
            "recorded_on": on, "jurisdiction": county, "source_id": REC,
            "source_record_id": f"sr-{uid}", "record_key": uid, "source_uri": "https://x.test",
            "retrieved_at": "2026-12-01T00:00:00Z", "content_sha256": "a" * 64,
            "superseded_at": "2026-12-02T00:00:00Z" if old else None}  # fmt: skip


def _ref(parcel: str, book: str | None, page: str | None, old: bool = False) -> dict[str, Any]:
    return {"parcel_uid": parcel, "deed_book": book, "deed_page": page,
            "source_record_id": f"roll-{parcel}", "observed_on": "2026-12-01",
            "superseded_at": "2026-12-02T00:00:00Z" if old else None}  # fmt: skip


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    _part(lake, REC, "instrument", [
        _doc("d1", "3322", "44"),
        _doc("d2", "3322", "45"),  # two parcels
        _doc("d3", "3322", "46"),
        _doc("d4", "3322", "46", "MORTGAGE"),  # shares d3's book and page: neither links
        _doc("m1", "3322", "47", "MORTGAGE"),  # not a listed doc_type
        _doc("d5", "3322", "48", on="2026-12-15"),  # recorded after the roll was read
        _doc("d6", None, None),
        _doc("d7", "3322", "49", old=True),  # superseded
        _doc("d8", "0", "000"),
    ])  # fmt: skip
    _part(lake, ROLL, "owner_snapshot", [
        _ref("99001-A", "003322", "00044"),  # leading zeros ignored
        _ref("99001-A", "3322", "44"),  # the parcel's second owner: still one link
        _ref("99001-B", "3322", "45"),
        _ref("99001-C", "3322", "45"),
        _ref("99001-D", "3322", "46"),
        _ref("99001-E", "3322", "47"),
        _ref("99001-F", "3322", "48"),
        _ref("99001-G", None, None),
        _ref("99001-H", "3322", "49"),
        _ref("99001-I", "0", "0"),
        _ref("99001-J", "3322", "44", old=True),
        _ref("99002-K", "3322", "44"),  # the same book and page in another county
    ])  # fmt: skip
    return lake


def test_links_need_one_document_at_the_same_county_book_and_page(lake: Path) -> None:
    rows = deed_links.links(lake, REC, SPEC)
    assert [(r["instrument_uid"], r["parcel_uid"]) for r in rows] == [
        ("d1", "99001-A"), ("d2", "99001-B"), ("d2", "99001-C")]  # fmt: skip
    assert {r["method"] for r in rows} == {"book_page_xref"}
    assert rows[0]["source_record_id"] == "sr-d1" and rows[0]["source_id"] == REC
    assert rows[0]["evidence"] == {
        "rule": "deed_link.book_page@1", "book": "3322", "page": "44",
        "parcel_source_id": ROLL, "parcel_source_record_id": "roll-99001-A",
        "parcel_observed_on": "2026-12-01"}  # fmt: skip


def test_a_clerk_who_numbers_deeds_links_by_year_and_number(tmp_path: Path) -> None:
    """The roll prints deed 2022-1234 as book 22022, page 1234 (Dutchess NY); a mortgage may
    carry the same number, and other book forms are not a deed number."""
    lake = tmp_path / "lake"
    docs = [("d1", "2022-1234", "DEED"), ("m1", "2022-1234", "MORTGAGE"),
            ("d2", "2022-77", "DEED"), ("m2", "2022-88", "MORTGAGE"),
            ("d3", "2022-99T", "DEED")]  # fmt: skip
    rows = [{**_doc(uid, None, None, kind), "instrument_number": no} for uid, no, kind in docs]
    _part(lake, REC, "instrument", rows)
    _part(lake, ROLL, "owner_snapshot", [
        _ref("99001-A", "22022", "1234"), _ref("99001-B", "22022", "0077"),
        _ref("99001-C", "22022", "88"),  # the number of a mortgage only
        _ref("99001-D", "2022", "1234"), _ref("99001-E", "12022", "1234"),
        _ref("99001-F", "22022", "99")])  # fmt: skip
    spec = deed_links.parse({"recorders": {REC: {
        "parcels": ROLL, "doc_types": ["DEED"], "number": "(20[0-9]{2})-([0-9]+)",
        "roll_book": "2(20[0-9]{2})"}}})[REC]  # fmt: skip
    rows = deed_links.links(lake, REC, spec)
    assert [(r["instrument_uid"], r["parcel_uid"]) for r in rows] == [
        ("d1", "99001-A"), ("d2", "99001-B")]  # fmt: skip
    assert rows[0]["evidence"]["rule"] == "deed_link.deed_number@1"
    assert (rows[0]["evidence"]["book"], rows[0]["evidence"]["page"]) == ("2022", "1234")


def test_write_passes_the_schema_and_counts_a_finished_build(lake: Path) -> None:
    src = lake / REC
    rows = deed_links.links(lake, REC, SPEC)
    assert deed_links.write(rows, src) == 3
    assert not (src / "_counts.json").exists()  # an unfinished build stays unfinished
    (src / "_parts").mkdir()
    (src / "_parts/00000.json").write_text('{"params": {}, "counts": {"instrument": 9}}')
    (src / "_counts.json").write_text('{"instrument": 9}')
    for _ in range(2):  # running again replaces, never adds
        deed_links.write(rows, src)
        assert json.loads((src / "_counts.json").read_text()) == {
            "instrument": 9, "instrument_parcel": 3}  # fmt: skip
        got = duckdb.connect().execute(
            f"SELECT count(*), count(DISTINCT row_id) FROM '{src / 'instrument_parcel'}/*.parquet'"
        ).fetchone()  # fmt: skip
        assert got == (3, 3)
    # a second builder's file in the same table is counted, whichever runs last
    deed_links.write_batches([rows[:1]], src, "instrument_parcel", "county_guides.parquet")
    assert json.loads((src / "_counts.json").read_text())["instrument_parcel"] == 4
    deed_links.write(rows, src)
    assert json.loads((src / "_counts.json").read_text())["instrument_parcel"] == 4
    assert duckdb.sql("SELECT 1").fetchall() == [(1,)]  # duckdb's shared connection is left free
    deed_links.write_batches([], src, "instrument_parcel", "county_guides.parquet")
    deed_links.write([], src)
    assert not list((src / "instrument_parcel").glob("*.parquet"))
    assert json.loads((src / "_counts.json").read_text()) == {"instrument": 9}


def test_counts_are_left_alone_where_the_parts_are_not_recorded(lake: Path) -> None:
    """pull-parts alone brings no markers: nothing here says how many links the build holds."""
    src = lake / REC
    (src / "_counts.json").write_text('{"instrument": 9, "instrument_parcel": 800}')
    deed_links.write(deed_links.links(lake, REC, SPEC), src)
    assert json.loads((src / "_counts.json").read_text())["instrument_parcel"] == 800


def test_a_pair_is_stored_once_whichever_builder_ran_last(
    lake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """equity.county_guides leaves out the pairs that are here; run after it, this takes them
    out of its file."""
    src = lake / REC
    rows = deed_links.links(lake, REC, SPEC)
    other = [rows[0], {**rows[1], "parcel_uid": "99001-Z"}]
    beside = src / "instrument_parcel" / "county_guides.parquet"
    monkeypatch.setattr(deed_links, "load", lambda: {REC: SPEC})
    for pairs, left in ((other, 1), (rows[:1], 0)):
        deed_links.write_batches([pairs], src, "instrument_parcel", beside.name)
        deed_links.run(lake, log=lambda _: None)
        got = duckdb.connect().execute(
            f"SELECT instrument_uid, parcel_uid FROM '{src / 'instrument_parcel'}/*.parquet'"
        ).fetchall()  # fmt: skip
        assert len(got) == len(set(got)) == 3 + left and beside.exists() == bool(left)


def test_parcel_data_that_is_not_here_is_an_error_not_zero_links(lake: Path) -> None:
    _part(lake, REC, "instrument", [_doc("x1", "1", "1", county="99003")])
    with pytest.raises(RuntimeError, match="no deed reference for county 99003"):
        deed_links.links(lake, REC, SPEC)
    with pytest.raises(RuntimeError, match="pull them first"):
        deed_links.links(lake, REC, deed_links.RecorderSpec("zz.none", ("DEED",)))


def test_a_partly_downloaded_recorder_is_refused(lake: Path) -> None:
    parts = lake / REC / "_parts"
    parts.mkdir()
    for part, n in (("00000", 9), ("00001", 0)):  # a day without documents has no Parquet
        (parts / f"{part}.json").write_text(json.dumps({"counts": {"instrument": n}}))
    assert len(deed_links.links(lake, REC, SPEC)) == 3
    (parts / "00002.json").write_text('{"counts": {"instrument": 4}}')
    with pytest.raises(RuntimeError, match="1 finished parts are not in"):
        deed_links.links(lake, REC, SPEC)


def test_a_partly_downloaded_owner_list_is_refused(lake: Path) -> None:
    parts = lake / SPEC.parcels / "_parts"
    parts.mkdir()
    (parts / "00099.json").write_text('{"counts": {"parcel": 4}}')  # no owner in that part
    assert len(deed_links.links(lake, REC, SPEC)) == 3
    (parts / "00099.json").write_text('{"counts": {"parcel": 4, "owner_snapshot": 4}}')
    with pytest.raises(RuntimeError, match="1 finished parts are not in"):
        deed_links.links(lake, REC, SPEC)


def test_config_is_checked() -> None:
    from equity.adapters.registry import by_source_id

    for source_id, spec in deed_links.load().items():
        assert by_source_id(source_id) and by_source_id(spec.parcels)
    for bad in (
        {},
        {"r": {"doc_types": ["DEED"]}},
        {"r": {"parcels": "p", "doc_types": ["X"]}},
        {"r": {"parcels": "p", "doc_types": ["DEED"], "number": "(a)-(b)"}},
        {"r": {"parcels": "p", "doc_types": ["DEED"], "number": "(a", "roll_book": "(a)"}},
        {"r": {"parcels": "p", "doc_types": ["DEED"], "number": "(a)", "roll_book": "(a)"}},
    ):
        with pytest.raises(ValueError, match=r"deed_links\.yaml"):
            deed_links.parse({"recorders": bad})
