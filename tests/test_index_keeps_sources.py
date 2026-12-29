"""The search index never loses a source to a read error, nor keeps one that was removed; and
an export that would take sources or rows from the shared one is refused."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import search_index
from equity.lake_sync import Store
from equity.search import address_search, search
from equity.search_index import (
    SHARE_PREFIX,
    ExportRefusedError,
    FileSource,
    RemoteSource,
    build,
    compact,
    connect,
    export,
    index_supplements,
    leftovers,
    pull,
    refresh,
)
from tests.test_search_index import MemStore, _finish, _party, _write

A, B = "oh.testone.parcels", "oh.testtwo.parcels"


def quiet(_m: str) -> None:
    pass


def _source(lake: Path, sid: str, name: str, street: str, shared: str) -> None:
    """A source with two owners: one at an address of its own, one at an address both use."""
    n = sid.split(".")[1]
    _write(lake, sid, "party", [_party(f"{n}1", name, "person", sid, f"a_{n}"),
                                _party(f"{n}2", shared, "person", sid, "a_both")])  # fmt: skip
    _write(lake, sid, "address", [
        {"address_id": i, "line1": line, "line2": None, "unit": None, "city": "TESTVILLE",
         "state": "OH", "zip5": "43004", "zip4": None, "raw": line}
        for i, line in ((f"a_{n}", street), ("a_both", "9 SHARED RD"))
    ])  # fmt: skip
    _write(lake, sid, "tax_delinquency_snapshot", [
        {"source_id": sid, "parcel_uid": f"{n}-1", "certificate_no": "7", "status_raw": "OPEN",
         "times_listed": 1, "observed_on": "2026-01-01", "superseded_at": None}
    ])  # fmt: skip
    _finish(lake, sid, {"party": 2, "address": 2, "tax_delinquency_snapshot": 1})


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    _source(tmp_path / "lake", A, "TESTOWNER ALDERWICK", "1 ALDER ST", "TESTOWNER COMMON")
    _source(tmp_path / "lake", B, "TESTOWNER BRACKENBY", "2 BRACKEN AVE", "TESTOWNER COMMON")
    return tmp_path / "lake"


@pytest.fixture
def con(lake: Path, tmp_path: Path) -> duckdb.DuckDBPyConnection:
    c = connect(tmp_path / "i.duckdb")
    build(c, FileSource(lake), log=quiet)
    index_supplements(c, FileSource(lake), log=quiet)
    return c


def _ids(con: duckdb.DuckDBPyConnection, table: str = "sources") -> set[str]:
    return {r[0] for r in con.execute(f"SELECT DISTINCT source_id FROM {table}").fetchall()}


def _bucket(lake: Path) -> dict[str, dict[str, str]]:
    return {s: {"_counts.json": (lake / s / "_counts.json").read_text()} for s in (A, B)}


def _remote(bundles: dict[str, dict[str, str]], broken: set[str]) -> RemoteSource:
    """The bucket: these folders, of which reading any in `broken` times out."""

    def transport(method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
        if "/object/list/" in url:
            prefix = json.loads(data)["prefix"]
            if prefix.rstrip("/") in broken:
                raise TimeoutError("timed out")
            if prefix == "":
                return json.dumps([{"name": s, "metadata": None} for s in bundles]).encode()
            sid = prefix.rstrip("/")
            found = [{"name": "_state.json", "metadata": {"size": 1}}] if sid in bundles else []
            return json.dumps(found).encode()
        sid = url.split("/object/lake/")[1].split("/")[0]
        if sid in broken:
            raise TimeoutError("timed out")
        return json.dumps(bundles[sid]).encode()

    return RemoteSource(Store(base_url="https://x.test/storage/v1", transport=transport,
                              sleep=lambda _s: None, log=quiet))  # fmt: skip


def test_a_timeout_does_not_drop_a_source(lake: Path, con: duckdb.DuckDBPyConnection) -> None:
    con.execute("UPDATE sources SET version = 'x'")
    remote = _remote(_bucket(lake), broken={B})
    con.execute("UPDATE sources SET version = ? WHERE source_id = ?", [remote.version(A), A])
    said: list[str] = []
    assert build(con, remote, log=said.append) == []
    assert _ids(con) == _ids(con, "names") == {A, B}
    assert said == [f"kept {B}: could not tell whether it is gone (TimeoutError)"]


def test_a_source_whose_folder_is_gone_from_the_bucket_is_dropped(
    lake: Path, con: duckdb.DuckDBPyConnection
) -> None:
    bucket = _bucket(lake)
    del bucket[B]
    remote = _remote(bucket, broken=set())
    con.execute("UPDATE sources SET version = ? WHERE source_id = ?", [remote.version(A), A])
    build(con, remote, log=quiet)
    assert _ids(con) == {A} and _ids(con, "dropped_sources") == {B}


def test_a_source_being_built_again_keeps_its_rows(
    lake: Path, con: duckdb.DuckDBPyConnection
) -> None:
    (lake / B / "_counts.json").unlink()
    said: list[str] = []
    build(con, FileSource(lake), log=said.append)
    assert _ids(con) == {A, B} and "still in the lake" in said[0]


def test_a_removed_source_leaves_nothing_searchable(
    lake: Path, con: duckdb.DuckDBPyConnection
) -> None:
    assert address_search(con, "2 Bracken Ave", "43004")["parties"]
    assert search(con, "testowner brackenby")
    shutil.rmtree(lake / B)
    build(con, FileSource(lake), log=quiet)
    index_supplements(con, FileSource(lake), log=quiet)
    assert not [h for h in search(con, "testowner brackenby") if h.source_id == B]
    assert address_search(con, "2 Bracken Ave", "43004") == {"parcels": [], "parties": []}
    assert con.execute("SELECT address_id FROM addresses ORDER BY 1").fetchall() == [
        ("a_both",), ("a_testone",)]  # the address both used stays  # fmt: skip
    assert _ids(con, "tax_delinquencies") == _ids(con, "supplement_runs") == {A}
    words = {r[0] for r in con.execute("SELECT word FROM word_sounds").fetchall()}
    assert "BRACKENBY" not in words and {"TESTOWNER", "COMMON", "ALDERWICK"} <= words
    assert not con.execute("SELECT 1 FROM word_edits WHERE word = 'BRACKENBY'").fetchall()
    assert leftovers(con) == {}


def test_leftovers_lists_what_an_old_removal_kept(con: duckdb.DuckDBPyConnection) -> None:
    assert leftovers(con) == {}
    for t in search_index.PER_SOURCE:  # what a drop used to clear
        con.execute(f"DELETE FROM {t} WHERE source_id = ?", [B])
    con.execute("DELETE FROM sources WHERE source_id = ?", [B])
    got = leftovers(con)
    assert got["tax_delinquencies"] == got["supplement_runs"] == {B: 1}
    assert got["addresses"] == {"(nothing uses)": 1} and "word_sounds" in got


def test_every_source_gone_at_once_drops_none(tmp_path: Path) -> None:
    lake, c = tmp_path / "lake", connect(tmp_path / "m.duckdb")
    ids = [f"oh.test{i:02}.parcels" for i in range(8)]
    for s in ids:
        _source(lake, s, "TESTOWNER ALDERWICK", "1 ALDER ST", "TESTOWNER COMMON")
    build(c, FileSource(lake), log=quiet)
    for s in ids:
        shutil.rmtree(lake / s)
    said: list[str] = []
    build(c, FileSource(lake), log=said.append)
    assert _ids(c) == set(ids) and said[0].startswith("dropped nothing: 8 of 8 sources")


@pytest.mark.parametrize("workers", [1, 2])
def test_a_source_whose_files_were_moved_away_keeps_its_rows(
    lake: Path, con: duckdb.DuckDBPyConnection, tmp_path: Path, workers: int
) -> None:
    before = con.execute("SELECT count(*) FROM names WHERE source_id = ?", [B]).fetchone()
    for t in ("party", "tax_delinquency_snapshot"):
        shutil.rmtree(lake / B / t)
    _finish(lake, B, {"party": 3, "address": 2, "tax_delinquency_snapshot": 1})  # a new version
    said: list[str] = []
    src = FileSource(lake)
    assert build(con, src, log=said.append, workers=workers, scratch=tmp_path / "w") == []
    index_supplements(con, src, log=said.append)
    assert con.execute("SELECT count(*) FROM names WHERE source_id = ?", [B]).fetchone() == before
    assert _ids(con, "tax_delinquencies") == {A, B}
    assert said[0] == f"kept {B} as it was: no files for party"
    # and when the files are back, they are read
    _source(lake, B, "TESTOWNER BRACKENBY", "2 BRACKEN AVE", "TESTOWNER COMMON")
    _finish(lake, B, {"party": 3, "address": 2, "tax_delinquency_snapshot": 1})
    assert build(con, src, log=quiet) == [B] and index_supplements(con, src, log=quiet) == [B]


def test_an_export_without_a_source_the_last_one_had_is_refused(
    con: duckdb.DuckDBPyConnection, tmp_path: Path, lake: Path
) -> None:
    store = MemStore()
    export(con, store, tmp_path / "e", log=quiet)
    shared = dict(store.objects)
    con.execute("DELETE FROM sources WHERE source_id = ?", [B])
    with pytest.raises(ExportRefusedError, match=f"source {B} is missing"):
        export(con, store, tmp_path / "e", log=quiet)
    assert store.objects == shared  # nothing sent
    export(con, store, tmp_path / "e", log=quiet, accept_losses=True)
    # a source dropped because its folder is gone is no loss, and a pull remembers it
    build(con, FileSource(lake), log=quiet)
    export(con, store, tmp_path / "e", log=quiet)
    shutil.rmtree(lake / B)
    build(con, FileSource(lake), log=quiet)
    con.execute("DELETE FROM dropped_sources WHERE source_id <> ?", [B])
    assert not [x for x in search_index.losses(con, _manifest(store)) if x.startswith("source")]


def _manifest(store: MemStore) -> dict[str, Any]:
    got: dict[str, Any] = json.loads(store.objects[f"{SHARE_PREFIX}/manifest.json"])
    return got


def test_an_export_with_far_fewer_rows_is_refused(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    store = MemStore()
    export(con, store, tmp_path / "e", log=quiet)
    con.execute("DELETE FROM names WHERE source_id = ?", [B])
    con.execute("UPDATE sources SET rows = '{}' WHERE source_id = ?", [B])
    with pytest.raises(ExportRefusedError) as e:
        export(con, store, tmp_path / "e", log=quiet)
    assert f"source {B} had" in str(e.value) and "table names had 4 rows and has 2" in str(e.value)


def test_an_export_cut_short_leaves_the_last_one_to_pull(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    class Cut(MemStore):
        after, silent = 10**6, False

        def upload(self, key: str, data: bytes) -> None:
            self.after -= 1
            if self.after < 0 and not self.silent:
                raise OSError("cut off")
            super().upload(key, data[:-1] if self.after < 0 else data)

    store = Cut()
    export(con, store, tmp_path / "e", log=quiet)
    raw = store.objects[f"{SHARE_PREFIX}/manifest.json"]
    con.execute("UPDATE names SET raw_name = 'TESTOWNER CHANGED'")
    for silent, exc in ((False, OSError), (True, RuntimeError)):
        store.after, store.silent = 5, silent  # an error, or a part stored short
        with pytest.raises(exc):
            export(con, store, tmp_path / "e", log=quiet)
        assert store.objects[f"{SHARE_PREFIX}/manifest.json"] == raw
    db = tmp_path / "p.duckdb"
    assert pull(store, db, tmp_path / "w", log=quiet) == 2
    got = connect(db, read_only=True)
    assert got.execute("SELECT count(*) FROM names WHERE raw_name LIKE '%CHANGED'").fetchone() == (
        0,
    )


def test_a_part_that_arrives_damaged_is_fetched_again_or_refused(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    class Damaged(MemStore):
        bad = 0

        def download(self, key: str) -> bytes:
            data = super().download(key)
            if "/names/" in key and self.bad:
                self.bad -= 1
                return data[:-3]
            return data

    store = Damaged()
    export(con, store, tmp_path / "e", log=quiet)
    db = tmp_path / "p.duckdb"
    store.bad = 1
    assert pull(store, db, tmp_path / "w", log=quiet) == 2
    store.bad = 2
    with pytest.raises(ValueError, match=r"names/data_0.* is not the part"):
        pull(store, tmp_path / "q.duckdb", tmp_path / "w2", log=quiet)
    assert not (tmp_path / "q.duckdb").exists()
    m = _manifest(store)
    m["rows"]["owners"] = 99
    store.objects[f"{SHARE_PREFIX}/manifest.json"] = json.dumps(m).encode()
    with pytest.raises(ValueError, match="owners: 0 rows loaded, 99 exported"):
        pull(store, tmp_path / "q.duckdb", tmp_path / "w3", log=quiet)


def test_an_export_from_before_folders_still_pulls(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    store = MemStore()
    export(con, store, tmp_path / "e", log=quiet)
    m = _manifest(store)
    folder = m.pop("folder")
    for k in ("rows", "source_rows", "dropped"):
        del m[k]
    store.objects = {k.replace(f"/{folder}/", "/"): v for k, v in store.objects.items()}
    store.objects[f"{SHARE_PREFIX}/manifest.json"] = json.dumps(m).encode()
    assert pull(store, tmp_path / "p.duckdb", tmp_path / "w", log=quiet) == 2


def test_refresh_stores_a_removal_and_stops_when_the_shared_index_cannot_be_read(
    lake: Path, tmp_path: Path
) -> None:
    store, db, said = MemStore(), tmp_path / "r.duckdb", list[str]()

    def run(path: Path, share: Any = store) -> int:
        return refresh(path, workers=1, min_free_gb=0, log=said.append, source=FileSource(lake),
                       store=share)  # fmt: skip

    assert run(db) == 0
    shutil.rmtree(lake / B)
    # a small index: a whole source is a large share of its rows, so the export asks the owner
    assert run(db) == 1 and said[-1].startswith("not exported")
    c = connect(db)
    assert _ids(c) == {A} and leftovers(c) == {}
    compact(c)
    c.close()

    class Down(MemStore):
        def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
            raise TimeoutError("timed out")

    with pytest.raises(TimeoutError):  # not "no shared index": building one would lack sources
        run(tmp_path / "new.duckdb", Down())
    assert not (tmp_path / "new.duckdb").exists()
