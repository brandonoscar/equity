"""A deed-link re-run after a recorder's repeated days are read again (Chester PA, December 2026).
Offline, made-up documents: a repeated document counts twice at its book and page, so the rule
leaves it unlinked until the repeat is gone; the re-run then adds links and loses none."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from equity import deed_links

REC, ROLL = "zz.rec", "zz.parcels"
SPEC = deed_links.parse({"recorders": {REC: {"parcels": ROLL, "doc_types": ["DEED"]}}})[REC]
COLUMNS = ("instrument_uid", "book", "page", "doc_type", "recorded_on", "jurisdiction", "source_id",
           "source_record_id", "record_key", "source_uri", "retrieved_at", "content_sha256",
           "superseded_at")  # fmt: skip
DATES = {"recorded_on": "DATE", "observed_on": "DATE", "retrieved_at": "TIMESTAMPTZ",
         "superseded_at": "TIMESTAMPTZ"}  # fmt: skip


def _write(path: Path, columns: tuple[str, ...], rows: list[tuple[Any, ...]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({', '.join(f'{c} {DATES.get(c, "VARCHAR")}' for c in columns)})")
    con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(columns))})", rows)
    con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT parquet)")
    con.close()


def _day(lake: Path, day: str, pages: list[int]) -> None:
    """One recording day's file: the deeds at these pages of book 9001."""
    _write(lake / REC / "instrument" / f"{day}.parquet", COLUMNS, [
        (f"d{p}", "9001", str(p), "DEED", "2020-05-01", "99001", REC, f"sr-{p}", f"d{p}",
         "https://x.test", "2026-12-01T00:00:00Z", "a" * 64, None) for p in pages])  # fmt: skip


def _pairs(lake: Path) -> set[tuple[str, str]]:
    return {(r["instrument_uid"], r["parcel_uid"]) for r in deed_links.links(lake, REC, SPEC)}


def test_a_rerun_without_the_repeats_adds_links_and_loses_none(tmp_path: Path) -> None:
    roll = ("parcel_uid", "deed_book", "deed_page", "source_record_id", "observed_on",
            "superseded_at")  # fmt: skip
    damaged, reread = tmp_path / "damaged", tmp_path / "reread"
    for lake in (damaged, reread):
        _write(lake / ROLL / "owner_snapshot" / "00000.parquet", roll, [
            (f"99001-{p}", "09001", f"{p:05d}", f"roll-{p}", "2026-12-01", None)
            for p in (1, 2, 3, 4)])  # fmt: skip
    _day(damaged, "00000", [1, 2])
    _day(damaged, "00001", [2])  # the second day stored a document of the first again
    _day(reread, "00000", [1, 2])
    _day(reread, "00001", [3])  # what the second day really holds
    before, after = _pairs(damaged), _pairs(reread)
    assert before == {("d1", "99001-1")}
    assert after == {("d1", "99001-1"), ("d2", "99001-2"), ("d3", "99001-3")}
    assert before < after
