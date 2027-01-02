"""Sources added to the shared index without rebuilding it (equity.index_additions): a pull of
the export and its additions is the index a full build gives, table by table."""

from __future__ import annotations

import copy
import hashlib
import http.client
import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import index_additions as ia
from equity import restricted_docs, search, search_index
from equity.lake_sync import Store
from equity.search_index import SHARE_PREFIX, FileSource, connect
from tests.e2e import test_restricted_documents as liens
from tests.e2e.town import CIV, FCIV, FOWN, REC, town
from tests.e2e.world import write_sources
from tests.test_search_index import MemStore

MANIFEST = f"{SHARE_PREFIX}/manifest.json"


def quiet(_m: Any) -> None:
    return None


def _shared(lake: Path, db: Path, store: MemStore) -> None:
    """A full build of the lake, exported."""
    con = connect(db)
    source = FileSource(lake)
    search_index.build(con, source, log=quiet)
    search_index.index_supplements(con, source, log=quiet)
    search_index.compact(con)
    search_index.export(con, store, db.parent / "exp", log=quiet)
    con.close()


def _pulled(store: Any, db: Path) -> duckdb.DuckDBPyConnection:
    search_index.pull(store, db, db.parent / "w", log=quiet)
    return connect(db, read_only=True)


def _add(lake: Path, store: MemStore, ids: list[str], tmp: Path) -> dict[str, tuple[int, int]]:
    source, db = FileSource(lake), tmp / "add.duckdb"
    todo = ia.plan(source, json.loads(store.objects[MANIFEST]), ids)
    out = ia.build(source, db, todo, workers=1, log=quiet)
    ia.publish(db, store, tmp / "add", log=quiet)
    return out


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, MemStore, bytes]:
    """The whole town's lake, and a shared index of it without the Florida court, with an older
    Ohio recorder (one document and its people fewer) and an older Florida roll; then the
    three added, the court twice."""
    tmp = tmp_path_factory.mktemp("adds")
    whole = town()
    write_sources(tmp / "whole", whole)
    old = copy.deepcopy(whole)
    del old[FCIV]
    gone = old[REC]["instrument"].pop()["instrument_uid"]
    old[REC]["instrument_party"] = [r for r in old[REC]["instrument_party"]
                                    if r["instrument_uid"] != gone]  # fmt: skip
    old[REC]["party"].append({"party_id": "gone", "raw_name": "TESTOWNER WITHDRAWN PERSON"})
    old[FOWN]["party"][0]["raw_name"] = "TESTOWNER FORMER HOLDER"
    old[FOWN]["party"].append({"party_id": "gone", "raw_name": "TESTOWNER ANOTHER FORMER"})
    write_sources(tmp / "old", old)
    store = MemStore()
    _shared(tmp / "old", tmp / "old.duckdb", store)
    before = store.objects[MANIFEST]
    first = copy.deepcopy({FCIV: whole[FCIV]})  # the court's first reading lacks a person
    first[FCIV]["party"] = first[FCIV]["party"][:-1]
    write_sources(tmp / "first", first)
    _add(tmp / "first", store, [FCIV], tmp)
    assert set(_add(tmp / "whole", store, [REC, FOWN, FCIV, CIV], tmp)) == {REC, FOWN, FCIV}
    return tmp / "whole", tmp, store, before


def _rows(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    skip = {"sources": "indexed_at", "supplement_runs": "loaded_at"}.get(table)
    cols = f"* EXCLUDE ({skip})" if skip else "*"
    return sorted(map(repr, con.execute(f"SELECT {cols} FROM {table}").fetchall()))


def test_it_is_the_index_a_full_build_gives(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path
) -> None:
    lake, _tmp, store, _before = built
    other = MemStore()
    _shared(lake, tmp_path / "all.duckdb", other)
    want, got = _pulled(other, tmp_path / "a.duckdb"), _pulled(store, tmp_path / "b.duckdb")
    names = [[r[0] for r in c.execute("SELECT table_name FROM duckdb_tables() ORDER BY 1")
              .fetchall()] for c in (want, got)]  # fmt: skip
    assert names[0] == names[1]
    # at_*: where rows stand in a table (locators), which is not the same: asked through below
    differ = [t for t in names[0] if not t.startswith("at_") and _rows(want, t) != _rows(got, t)]
    # words of a replaced name stay, used by nobody (as after any rebuild of one source)
    assert set(differ) <= {"word_edits", "word_sounds"}
    words = [{w for (w,) in c.execute("SELECT word FROM word_sounds").fetchall()}
             for c in (want, got)]  # fmt: skip
    assert words[0] <= words[1] and words[1] - words[0] <= {
        "WITHDRAWN", "PERSON", "FORMER", "HOLDER", "ANOTHER"}  # fmt: skip
    assert len(_rows(got, "leads")) > 100 and len(_rows(got, "judgments")) > 1
    assert search.search(got, "TESTOWNER WITHDRAWN PERSON") == []
    refs = got.execute("SELECT source_id || ':' || party_id FROM names WHERE source_id IN (?, ?)"
                       " ORDER BY 1", [FCIV, REC]).fetchall()  # fmt: skip
    for (ref,) in refs[:12]:
        assert str(search.show(got, ref)) == str(search.show(want, ref)), ref


def test_only_what_is_new_is_uploaded_and_the_export_stays(
    built: tuple[Path, Path, MemStore, bytes],
) -> None:
    _lake, _tmp, store, before = built
    base, now = json.loads(before), json.loads(store.objects[MANIFEST])
    assert now["tables"] == base["tables"] and now["folder"] == base["folder"]
    first, second = now["additions"]
    assert sorted(second["sources"]) == sorted([REC, FOWN, FCIV])
    assert not [t for t in second["tables"] if t.startswith("m")]  # nothing of the matcher's
    assert set(now["sources"]) == set(base["sources"]) | {FCIV}
    assert now["sources"][FCIV] == second["sources"][FCIV] != first["sources"][FCIV]
    # the court read again: the first reading is not downloaded any more
    assert [x["folder"] for x in ia.layers(now)] == [now["folder"], second["folder"]]


def test_a_full_export_without_the_additions_is_refused(
    built: tuple[Path, Path, MemStore, bytes],
) -> None:
    _lake, tmp, store, _before = built
    con = connect(tmp / "old.duckdb", read_only=True)
    with pytest.raises(search_index.ExportRefusedError, match=FCIV):
        search_index.export(con, store, tmp / "exp2", log=quiet)
    con.close()


def test_undo_goes_back_one_addition_at_a_time(
    built: tuple[Path, Path, MemStore, bytes],
) -> None:
    _lake, tmp, _store, before = built
    store = MemStore()
    store.objects = dict(built[2].objects)
    n = len(store.objects)
    ia.undo(store, log=quiet)
    assert list(json.loads(store.objects[MANIFEST])["additions"][-1]["sources"]) == [FCIV]
    ia.undo(store, log=quiet)
    assert store.objects[MANIFEST] == before and len(store.objects) == n
    with pytest.raises(ia.AdditionError, match="no addition"):
        ia.undo(store, log=quiet)
    con = _pulled(store, tmp / "undone.duckdb")
    assert con.execute("SELECT count(*) FROM judgments WHERE source_id = ?",
                       [FCIV]).fetchone() == (0,)  # fmt: skip


def test_a_copy_to_another_store_has_the_additions(
    built: tuple[Path, Path, MemStore, bytes],
) -> None:
    _lake, _tmp, store, before = built
    other = MemStore()
    search_index.copy_index(store, other, log=quiet)
    assert other.objects == store.objects
    ia.undo(other, log=quiet)
    ia.undo(other, log=quiet)
    assert other.objects[MANIFEST] == before


def test_a_source_dropped_before_comes_back_with_its_matcher_rows(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path
) -> None:
    _lake, tmp, _store, before = built
    store = MemStore()
    m = json.loads(before)
    m |= {"dropped": {FCIV: "2026-12-01", "xx.gone": "2026-12-01"},
          "dropped_states": {FCIV: "FL,OH", "xx.gone": "TX"}}  # fmt: skip
    store.objects = {**built[2].objects, MANIFEST: json.dumps(m).encode()}
    ia.publish(tmp / "add.duckdb", store, tmp_path / "up", log=quiet)
    now = json.loads(store.objects[MANIFEST])
    assert list(now["dropped"]) == ["xx.gone"] == list(now["dropped_states"])
    assert now["additions"][0]["matcher_again"] == ["FL", "OH"]


def test_a_pull_by_older_code_is_not_current(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It loads the export alone and keeps the same manifest: this code pulls again."""
    _lake, _tmp, store, _before = built
    db = tmp_path / "p.duckdb"
    with monkeypatch.context() as m:
        m.setattr(ia, "layers", lambda manifest: [manifest])
        _pulled(store, db).close()
    said: list[str] = []
    search_index.pull(store, db, tmp_path / "w2", log=said.append)
    assert not any("nothing downloaded" in x for x in said)
    said.clear()
    search_index.pull(store, db, tmp_path / "w2", log=said.append)
    assert any("nothing downloaded" in x for x in said)


def test_a_part_that_did_not_arrive_whole_stops_the_pull(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path
) -> None:
    store = MemStore()
    store.objects = dict(built[2].objects)
    m = json.loads(store.objects[MANIFEST])
    m["additions"][-1]["rows"]["judgments"] += 1
    store.objects[MANIFEST] = json.dumps(m).encode()
    with pytest.raises(ValueError, match=r"judgments: .* in the addition's parts"):
        search_index.pull(store, tmp_path / "p.duckdb", tmp_path / "w", log=quiet)


def test_the_plan_lists_only_what_changed_and_never_everything(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path
) -> None:
    lake, _tmp, store, before = built
    source = FileSource(lake)
    todo = ia.plan(source, json.loads(before), [REC, FCIV, CIV])
    assert [(r["source_id"], r["is"]) for r in todo] == [(FCIV, "new"), (REC, "changed")]
    assert todo[0]["judgments"] > 0 and todo[0]["files"] >= 3 and todo[0]["gb"] > 0
    assert "2 sources to add" in ia.report(todo)
    assert ia.plan(source, json.loads(store.objects[MANIFEST]), [REC, FCIV, CIV]) == []
    assert ia.build(source, tmp_path / "none.duckdb", []) == {}
    now, left = ia.take(todo, max_files=todo[0]["files"] + todo[1]["files"] - 1)
    assert ([r["source_id"] for r in now], [r["source_id"] for r in left]) == ([FCIV], [REC])
    assert ia.take(todo, max_gb=0.0) == ([], todo) and ia.take(todo) == (todo, [])
    ids, unread = ia.judgment_ids(source)
    assert ids == [FCIV] and "ny.westchester.civil_judgments" in unread


def test_nothing_is_published_without_a_whole_read(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path
) -> None:
    lake = tmp_path / "lake"
    write_sources(lake, {FCIV: town()[FCIV]})
    todo = ia.plan(FileSource(lake), {}, [FCIV])
    for f in (lake / FCIV / "judgment").glob("*.parquet"):
        f.unlink()
    with pytest.raises(ia.AdditionError, match="not read whole"):
        ia.build(FileSource(lake), tmp_path / "x.duckdb", todo, workers=1, log=quiet)
    with pytest.raises(ia.AdditionError, match="no shared index"):
        ia.publish(built[1] / "add.duckdb", MemStore(), tmp_path / "up", log=quiet)


def _names_by_number(store: MemStore) -> None:
    """An export as it was written before parts were named by their content: no folder, no
    hash in the names."""
    m = json.loads(store.objects[MANIFEST])
    folder = m.pop("folder")
    del m["supplements"]
    for t, names in m["tables"].items():
        for name in names:
            plain = f"{name.split('-')[0]}.parquet"
            store.objects[f"{SHARE_PREFIX}/{t}/{plain}"] = store.objects.pop(
                f"{SHARE_PREFIX}/{folder}/{t}/{name}")  # fmt: skip
            m["sha256"][f"{t}/{plain}"] = m["sha256"].pop(f"{t}/{name}")
        m["tables"][t] = [f"{n.split('-')[0]}.parquet" for n in names]
    store.objects[MANIFEST] = json.dumps(m).encode()


@pytest.mark.parametrize("cached", [False, True])
def test_an_export_with_the_old_part_names_takes_an_addition(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path, cached: bool
) -> None:
    """The shared export of 2026-11-28 is one. A table both have empty is the same part twice."""
    _lake, tmp, _store, before = built
    store = MemStore()
    store.objects = {**built[2].objects, MANIFEST: before}
    _names_by_number(store)
    ia.publish(tmp / "add.duckdb", store, tmp_path / "up", log=quiet)
    db = tmp_path / "p.duckdb"
    search_index.pull(store, db, tmp_path / "w", log=quiet,
                      cache=tmp_path / "c" if cached else None)  # fmt: skip
    con = connect(db, read_only=True)
    assert con.execute("SELECT count(*) > 0 FROM judgments WHERE source_id = ?",
                       [FCIV]).fetchone() == (True,)  # fmt: skip


def test_a_source_without_its_endings_is_left_out(tmp_path: Path) -> None:
    """A paid judgment whose ending was not read would look open."""
    lake = tmp_path / "lake"
    write_sources(lake, {FCIV: town()[FCIV], FOWN: town()[FOWN]})
    counts = lake / FCIV / "_counts.json"
    counts.write_text(json.dumps(json.loads(counts.read_text()) | {"judgment_event": 2}))
    todo = ia.plan(FileSource(lake), {}, [FCIV, FOWN])
    said: list[str] = []
    db = tmp_path / "x.duckdb"
    out = ia.build(FileSource(lake), db, todo, workers=1, log=said.append)
    assert set(out) == {FOWN} and any(f"{FCIV}: left out" in x for x in said)
    con = connect(db, read_only=True)
    for t in ("sources", "names", "judgments", "supplement_runs"):
        assert con.execute(f"SELECT count(*) FROM {t} WHERE source_id = ?",
                           [FCIV]).fetchone() == (0,), t  # fmt: skip


def test_a_build_that_stopped_leaves_nothing_to_publish(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stop(*_a: Any, **_k: Any) -> None:
        raise KeyboardInterrupt

    db = tmp_path / "x.duckdb"
    db.write_bytes(b"an earlier one")
    todo = ia.plan(FileSource(built[0]), {}, [FCIV])
    monkeypatch.setattr(search_index, "index_supplements", stop)
    with pytest.raises(KeyboardInterrupt):
        ia.build(FileSource(built[0]), db, todo, workers=1, log=quiet)
    assert not db.exists()


@pytest.mark.parametrize("how", ["read", "dropped"])
def test_an_older_file_does_not_replace_what_was_read_since(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path, how: str
) -> None:
    _lake, tmp, _store, _before = built
    m = json.loads(built[2].objects[MANIFEST])
    if how == "read":
        m["sources"][FCIV], m["indexed"][FCIV] = "newer", m["indexed"][FCIV] + 60
    else:
        m["dropped"] = {FCIV: "2099-01-01 00:00:00+00:00"}
        del m["sources"][FCIV]
    store = MemStore()
    store.objects = {MANIFEST: json.dumps(m).encode()}
    with pytest.raises(ia.AdditionError, match=FCIV):
        ia.publish(tmp / "add.duckdb", store, tmp_path / "up", log=quiet)
    assert list(store.objects) == [MANIFEST]


def test_the_plan_sees_endings_the_shared_index_never_read(
    built: tuple[Path, Path, MemStore, bytes],
) -> None:
    """The courts already in an export too old to have a table of endings, and a rule's table
    written again, change no source version."""
    lake, _tmp, store, before = built
    source, base = FileSource(lake), json.loads(before)
    now = json.loads(store.objects[MANIFEST])
    assert ia.plan(source, now, [FCIV]) == []
    base["sources"][FCIV] = source.version(FCIV)
    assert ia.plan(source, base, [FCIV]) == []  # nothing in the lake the export has no table for

    class Ended(FileSource):
        def tables(self, source_id: str) -> set[str]:
            return super().tables(source_id) | {"judgment_event"}

    assert ia.plan(Ended(lake), base, [FCIV]) == []
    del base["tables"]["judgment_events"]
    assert [r["source_id"] for r in ia.plan(Ended(lake), base, [FCIV])] == [FCIV]
    out = lake / FCIV / "rule_output"
    out.mkdir()
    (out / "court_land.parquet").write_bytes(b"written again")
    try:
        assert [r["source_id"] for r in ia.plan(source, now, [FCIV])] == [FCIV]
    finally:
        (out / "court_land.parquet").unlink()
        out.rmdir()


def test_an_export_from_before_an_addition_is_refused(
    built: tuple[Path, Path, MemStore, bytes],
) -> None:
    """It changed sources only, so no source is missing: the versions tell."""
    _lake, tmp, store, _before = built
    con = connect(tmp / "old.duckdb", read_only=True)
    lost = search_index.losses(con, json.loads(store.objects[MANIFEST]))
    con.close()
    assert any(REC in x and "older here" in x for x in lost)


def test_matcher_rows_stay_out_when_the_source_is_read_again(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path
) -> None:
    store = MemStore()
    store.objects = dict(built[2].objects)
    m = json.loads(store.objects[MANIFEST])
    m["additions"][0]["matcher_again"] = ["FL"]  # said by the addition a later one replaced
    assert len(ia.layers(m)) == 2
    con = connect(tmp_path / "m.duckdb")
    con.execute("DELETE FROM matcher_runs")
    con.execute("INSERT INTO matcher_runs (state) VALUES ('FL'), ('OH')")
    out = tmp_path / "m.parquet"
    con.execute(f"COPY matcher_runs TO '{out}' (FORMAT parquet)")
    con.close()
    data = out.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    store.objects[f"{SHARE_PREFIX}/{m['folder']}/matcher_runs/new.parquet"] = data
    m["tables"]["matcher_runs"], m["rows"]["matcher_runs"] = ["new.parquet"], 2
    m["sha256"]["matcher_runs/new.parquet"] = digest
    store.objects[MANIFEST] = json.dumps(m).encode()
    got = _pulled(store, tmp_path / "p.duckdb")
    assert got.execute("SELECT state FROM matcher_runs").fetchall() == [("OH",)]


def test_force_pulls_over_a_broken_index(
    built: tuple[Path, Path, MemStore, bytes], tmp_path: Path
) -> None:
    db = tmp_path / "p.duckdb"
    db.write_bytes(b"not a database")
    mark = search_index.manifest_path(db)
    mark.write_bytes(built[2].objects[MANIFEST])
    assert search_index.pull(built[2], db, tmp_path / "w", log=quiet, force=True) > 1


@pytest.mark.parametrize("hidden_when_built", [True, False])
def test_an_added_county_keeps_its_hidden_liens_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hidden_when_built: bool
) -> None:
    """Child-support and hospital liens of a recorder that comes as an addition, read by this
    code or by code from before the rule; a later pull does not start over when a type is no
    longer hidden."""
    write_sources(tmp_path / "base", {liens.ROLL: liens.WORLD[liens.ROLL]})
    write_sources(tmp_path / "rec", {liens.REC: liens.WORLD[liens.REC]})
    store = MemStore()
    _shared(tmp_path / "base", tmp_path / "base.duckdb", store)
    with monkeypatch.context() as m:
        if not hidden_when_built:
            m.setattr(restricted_docs, "hidden_types", lambda *_a, **_k: [])
        _add(tmp_path / "rec", store, [liens.REC], tmp_path)
    db = tmp_path / "p.duckdb"
    con = _pulled(store, db)
    liens._nowhere(con)
    con.close()
    if hidden_when_built:
        monkeypatch.setattr(restricted_docs, "hidden_types", lambda *_a, **_k: [])
        search_index.pull(store, db, tmp_path / "w", log=quiet, force=True)
        said: list[str] = []
        search_index.pull(store, db, tmp_path / "w", log=said.append)
        assert any("nothing downloaded" in x for x in said)


class Bucket:
    """The lake as storage serves it: `hook(method, key)` can refuse a request."""

    def __init__(self, lake: Path) -> None:
        self.lake = lake
        self.hook: Any = lambda _method, _key: None
        self.got: list[str] = []
        for d in lake.iterdir():
            bundle = {"_counts.json": (d / "_counts.json").read_text()}
            (d / "_state.json").write_text(json.dumps(bundle))
        self.store = Store(base_url="http://store", transport=self, sleep=quiet, log=quiet)

    def __call__(self, method: str, url: str, data: Any, _headers: dict[str, str]) -> bytes:
        if method == "POST":
            prefix = json.loads(data)["prefix"]
            self.hook("LIST", prefix)
            return json.dumps([self._entry(p) for p in sorted((self.lake / prefix).glob("*"))]
                              ).encode()  # fmt: skip
        key = url.split("/object/lake/")[1]
        self.hook("GET", key)
        self.got.append(key)
        return (self.lake / key).read_bytes()

    @staticmethod
    def _entry(p: Path) -> dict[str, Any]:
        if p.is_dir():
            return {"name": p.name}
        md5 = hashlib.md5(p.read_bytes(), usedforsecurity=False).hexdigest()
        return {"name": p.name, "metadata": {"size": p.stat().st_size, "eTag": md5}}

    def fetched(self, home: Path, *ids: str, log: Any = quiet) -> tuple[Any, list[dict[str, Any]]]:
        remote = search_index.RemoteSource(self.store)
        todo = ia.plan(remote, {}, ids)
        local = ia.Fetched(remote, home)
        local.fetch(ids, log=log)
        return local, todo

    def write(self, sid: str, table: str, sql: str) -> None:
        folder = self.lake / sid / table
        folder.mkdir(exist_ok=True)
        duckdb.connect().execute(f"COPY ({sql}) TO '{folder / '00000.parquet'}' (FORMAT parquet)")


@pytest.fixture
def bucket(tmp_path: Path) -> Bucket:
    write_sources(tmp_path / "bucket", town())
    return Bucket(tmp_path / "bucket")


@pytest.mark.parametrize("why", [OSError("HTTP Error 500"), http.client.IncompleteRead(b"x", 9)])
def test_a_refused_download_is_tried_again_and_costs_one_source_at_most(
    bucket: Bucket, tmp_path: Path, why: Exception
) -> None:
    """The shared storage answers 429 and 500 when several sessions read it at once."""
    asked: set[str] = set()

    def crowded(_method: str, key: str) -> None:
        if key.endswith(".parquet") and (key not in asked or key.startswith(FOWN)):
            asked.add(key)
            raise why

    bucket.hook = crowded
    said: list[str] = []
    local, todo = bucket.fetched(tmp_path / "home", FCIV, FOWN, REC, log=said.append)
    db = tmp_path / "x.duckdb"
    assert set(ia.build(local, db, todo, workers=2, log=quiet)) == {FCIV, REC}
    assert any(f"{FOWN}: not downloaded" in line for line in said)
    con = connect(db, read_only=True)
    versions = dict(con.execute("SELECT source_id, version FROM sources").fetchall())
    con.close()
    assert versions == {s: local.version(s) for s in (FCIV, REC)}  # so the next plan skips them


def test_a_download_started_again_takes_what_is_missing_or_has_changed(
    bucket: Bucket, tmp_path: Path
) -> None:
    bucket.fetched(tmp_path / "home", FCIV)
    bucket.got.clear()
    bucket.fetched(tmp_path / "home", FCIV)
    assert not [k for k in bucket.got if k.endswith(".parquet")]
    stored = next((bucket.lake / FCIV / "judgment").glob("*.parquet"))
    data = bytearray(stored.read_bytes())
    data[10] ^= 1  # as long as it was
    stored.write_bytes(data)
    bucket.fetched(tmp_path / "home", FCIV)
    assert (tmp_path / "home" / FCIV / "judgment" / stored.name).read_bytes() == data


def test_the_build_needs_no_network_after_the_downloads(bucket: Bucket, tmp_path: Path) -> None:
    local, todo = bucket.fetched(tmp_path / "home", FCIV, REC)

    def down(_method: str, _key: str) -> None:
        raise OSError("HTTP Error 500")

    bucket.hook = down
    assert set(ia.build(local, tmp_path / "x.duckdb", todo, log=quiet)) == {FCIV, REC}


def test_a_rule_that_ran_again_while_others_downloaded_is_read_next_time(
    bucket: Bucket, tmp_path: Path
) -> None:
    def ran(said: str) -> None:
        bucket.write(REC, "judgment_lien_filing", f"SELECT '{REC}' AS source_id, 'x' AS "
                     f"instrument_uid, '{said}' AS judgment_class")  # fmt: skip

    ran("OLD")
    local, todo = bucket.fetched(tmp_path / "home", REC)
    db = tmp_path / "x.duckdb"
    ia.build(local, db, todo, log=quiet)
    con = connect(db, read_only=True)
    about = {**search_index.source_words(con), "tables": dict.fromkeys(search_index.TABLES)}
    con.close()
    assert ia.plan(search_index.RemoteSource(bucket.store), about, [REC]) == []
    ran("A LATER CLASS")
    assert ia.plan(search_index.RemoteSource(bucket.store), about, [REC])
    ran("OLD")
    local, todo = bucket.fetched(tmp_path / "home2", REC)
    ran("A LATER CLASS")  # between the download and the read
    ia.build(local, db, todo, log=quiet)
    con = connect(db, read_only=True)
    about |= search_index.source_words(con)
    con.close()
    assert ia.plan(search_index.RemoteSource(bucket.store), about, [REC])


def test_it_downloads_what_the_plan_counted(bucket: Bucket, tmp_path: Path) -> None:
    bucket.write(FCIV, "docket_entry", "SELECT 1 AS x")  # in no count of the source's
    _, todo = bucket.fetched(tmp_path / "home", FCIV)
    assert len([k for k in bucket.got if k.endswith(".parquet")]) == todo[0]["files"]


def test_a_build_stopped_while_downloading_leaves_no_older_file_to_publish(
    bucket: Bucket, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_index, "_store", lambda: bucket.store)
    monkeypatch.setattr(search_index, "_index_store", MemStore)
    db = tmp_path / "data" / "x.duckdb"
    assert ia.main(["--db", str(db), "build", "--only", REC]) == 0 and db.exists()

    def stop(method: str, _key: str) -> None:
        if method == "GET" and _key.endswith(".parquet"):
            raise KeyboardInterrupt

    bucket.hook = stop
    with pytest.raises(KeyboardInterrupt):
        ia.main(["--db", str(db), "build", "--only", FCIV])
    assert not db.exists()


def test_a_source_being_read_again_is_not_added_by_name(
    bucket: Bucket, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    """A load that starts over takes back its finished counts; its old files are still stored."""
    (bucket.lake / FCIV / "_state.json").write_text(json.dumps({"_withdrawn.json": "{}"}))
    monkeypatch.setattr(search_index, "_store", lambda: bucket.store)
    monkeypatch.setattr(search_index, "_index_store", MemStore)
    db = tmp_path / "data" / "x.duckdb"
    assert ia.main(["--db", str(db), "build", "--only", FCIV, REC]) == 0
    con = connect(db, read_only=True)
    assert con.execute("SELECT source_id FROM sources").fetchall() == [(REC,)]
    con.close()
    assert f"{FCIV}: no finished build in the lake" in capsys.readouterr().out


@pytest.fixture
def command(bucket: Bucket, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(search_index, "_store", lambda: bucket.store)
    monkeypatch.setattr(search_index, "_index_store", MemStore)
    db = tmp_path / "data" / "x.duckdb"
    return db, lambda *a: ia.main(["--db", str(db), *a])


def built_in(db: Path) -> list[str]:
    con = connect(db, read_only=True)
    try:
        return [r[0] for r in con.execute("SELECT source_id FROM sources ORDER BY 1").fetchall()]
    finally:
        con.close()


def test_names_that_match_nothing_stop_before_the_last_build_is_removed(
    command: Any, capsys: Any
) -> None:
    db, run = command
    assert run("build", "--only", REC, "no.such") == 0
    assert "::warning::no.such was left out" in capsys.readouterr().out
    assert run("build", "--only", "no.such") == 1
    assert built_in(db) == [REC]


def test_a_named_source_refused_twice_is_asked_for_again(command: Any, bucket: Bucket) -> None:
    db, run = command
    asked: list[str] = []

    def refuse(_method: str, key: str) -> None:
        if key.endswith("_state.json"):
            asked.append(key)
            if len(asked) <= 2:
                raise OSError("HTTP Error 500")

    bucket.hook = refuse
    assert run("build", "--only", FCIV) == 0
    assert built_in(db) == [FCIV]


@pytest.mark.parametrize(
    ("note", "kept"), [({"_withdrawn.json": "{}"}, [FCIV]), (None, [FCIV, REC])]
)
def test_a_source_read_again_while_it_downloads_is_left_out(
    command: Any, bucket: Bucket, note: dict[str, str] | None, kept: list[str]
) -> None:
    """A load that starts over mixes old files and new; a failed refresh only leaves a note."""
    db, run = command
    state = bucket.lake / REC / "_state.json"
    after = note or {**json.loads(state.read_text()), "_refresh_failed.json": "{}"}

    def start_over(method: str, key: str) -> None:
        if method == "GET" and key.startswith(FCIV) and key.endswith(".parquet"):
            state.write_text(json.dumps(after))

    bucket.hook = start_over
    assert run("build", "--only", FCIV, REC) == 0
    assert built_in(db) == sorted(kept)
