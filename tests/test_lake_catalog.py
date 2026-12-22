"""DuckLake catalog over lake Parquet parts (equity.lake_catalog), on a synthetic local lake.
The data is local files only. The ducklake extension is loaded, or installed once by DuckDB
itself (as the fts tests do); where it cannot be installed (no network), these tests skip."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from equity import lake_catalog, lake_sync
from equity.lake_catalog import DirLister, Selection, StoreLister


def _ducklake_available() -> bool:
    con = duckdb.connect()
    try:
        lake_catalog.load_extensions(con, http=False)
    except duckdb.Error:
        return False
    finally:
        con.close()
    return True


pytestmark = pytest.mark.skipif(
    not _ducklake_available(),
    reason="DuckDB ducklake extension not installable here (INSTALL ducklake needs the network)",
)


def _part(lake: Path, source: str, table: str, name: str, select: str) -> Path:
    path = lake / source / table / f"{name}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"COPY ({select}) TO '{path.as_posix()}' (FORMAT PARQUET)")
    con.close()
    return path


def _party(lake: Path, source: str, name: str, rows: int, extra: str = "") -> Path:
    select = (
        f"SELECT '{source}:p' || range AS party_id, 'TESTOWNER ' || range AS raw_name, "
        f"'{source}' AS source_id{extra} FROM range({rows})"
    )
    return _part(lake, source, "party", name, select)


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    root = tmp_path / "lake"
    _party(root, "oh.testcounty.parcels", "00000", 3)
    _party(root, "oh.testcounty.parcels", "00001", 2)
    _party(root, "wv.testcounty.parcels", "00000", 4)
    _part(
        root,
        "wv.testcounty.parcels",
        "parcel",
        "00000",
        "SELECT 'wv:1' AS parcel_uid, 'wv.testcounty.parcels' AS source_id",
    )
    (root / "oh.testcounty.parcels" / "_counts.json").write_text('{"party": 5}')
    (root / "wv.testcounty.parcels" / "_counts.json").write_text('{"party": 4, "parcel": 1}')
    # Folders that are not sources: never registered.
    _party(root, "test.tiny", "00000", 1)
    _party(root, "_search_index", "00000", 1)
    return root


def _quiet(_m: str) -> None:
    pass


def _build(lake: Path, cat: Path, sel: Selection | None = None) -> lake_catalog.SyncReport:
    lister = DirLister(lake) if sel is not None else None
    return lake_catalog.sync(cat, sel, lister, workers=2, log=_quiet)


def _count(cat: Path, table: str) -> int:
    _cols, rows = lake_catalog.run_sql(f"SELECT count(*) FROM {table}", catalog=cat)
    return int(rows[0][0])


def test_parts_are_registered_where_they_are_not_copied(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "cat" / "lake.ducklake"
    before = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in lake.rglob("*.parquet")}
    rep = _build(lake, cat, Selection.make())
    assert rep.added == {"party": 3, "parcel": 1}
    assert rep.skipped == []
    # The catalog folder holds the metadata file only: no Parquet was written or copied.
    assert [p.name for p in cat.parent.iterdir()] == ["lake.ducklake"]
    assert not list(tmp_path.glob("cat/**/*.parquet"))
    assert {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in lake.rglob("*.parquet")} == before
    con = duckdb.connect(cat.as_posix(), read_only=True)
    paths = sorted(r[0] for r in con.execute("SELECT path FROM ducklake_data_file").fetchall())
    con.close()
    root = lake.resolve().as_posix()
    assert paths == sorted(
        f"{root}/{s}/{t}/{n}.parquet"
        for s, t, n in [
            ("oh.testcounty.parcels", "party", "00000"),
            ("oh.testcounty.parcels", "party", "00001"),
            ("wv.testcounty.parcels", "party", "00000"),
            ("wv.testcounty.parcels", "parcel", "00000"),
        ]
    )
    assert _count(cat, "party") == 9
    cols, rows = lake_catalog.run_sql(
        "SELECT raw_name FROM party WHERE party_id = ?", ["wv.testcounty.parcels:p3"], cat
    )
    assert cols == ["raw_name"] and rows == [("TESTOWNER 3",)]


def test_table_has_the_schema_columns(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    _build(lake, cat, Selection.make(tables=["party"]))
    cols, rows = lake_catalog.run_sql("DESCRIBE party", catalog=cat)
    names = [r[cols.index("column_name")] for r in rows]
    schema = [c for c, _t in lake_catalog.schema_columns()["party"]]
    assert names[: len(schema)] == schema
    _c, rows = lake_catalog.run_sql("SELECT count(*) FROM party WHERE row_id IS NULL", catalog=cat)
    assert rows == [(9,)]  # a column the parts lack reads as NULL


def test_scope_filters_states_and_tables(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    rep = _build(lake, cat, Selection.make(states=["WV"]))
    assert rep.added == {"party": 1, "parcel": 1}
    rep = _build(lake, cat, Selection.make(tables=["party"], states=["oh"]))
    assert rep.added == {"party": 2}
    assert _count(cat, "party") == 9
    info = lake_catalog.status(cat)
    assert info["scope"] == [
        {"tables": None, "states": ["wv"], "sources": None},
        {"tables": ["party"], "states": ["oh"], "sources": None},
    ]
    # A refresh with nothing new does nothing.
    assert lake_catalog.sync(cat, workers=2, log=_quiet).added == {}


def test_refresh_adds_new_parts_and_drops_vanished_ones(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    _build(lake, cat, Selection.make(tables=["party"]))
    _party(lake, "oh.testcounty.parcels", "00002", 7)
    rep = lake_catalog.sync(cat, workers=2, log=_quiet)
    assert rep.added == {"party": 1} and rep.rebuilt == []
    assert _count(cat, "party") == 16
    (lake / "oh.testcounty.parcels" / "party" / "00000.parquet").unlink()
    rep = lake_catalog.sync(cat, workers=2, log=_quiet)
    assert rep.rebuilt == ["party"] and rep.removed == {"party": 1}
    assert _count(cat, "party") == 13
    assert lake_catalog.status(cat)["tables"]["party"]["files"] == 3
    # A part rewritten in place (another size) is registered again with its new rows.
    _party(lake, "wv.testcounty.parcels", "00000", 40)
    rep = lake_catalog.sync(cat, workers=2, log=_quiet)
    assert rep.rebuilt == ["party"]
    assert _count(cat, "party") == 49
    # Every part of a table gone: the table goes too.
    for p in lake.glob("*/party/*.parquet"):
        p.unlink()
    lake_catalog.sync(cat, workers=2, log=_quiet)
    assert "party" not in lake_catalog.status(cat)["tables"]


def test_schema_drift_new_columns_and_refused_types(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    _build(lake, cat, Selection.make(tables=["party"]))
    # A later part brings a column no earlier part (nor the schema) has.
    _party(lake, "oh.testcounty.parcels", "00002", 2, extra=", 'X' AS added_later")
    # A part whose raw_name is a number: DuckLake will not read it as the table's VARCHAR.
    _part(
        lake, "oh.testcounty.parcels", "party", "00003", "SELECT 'oh:q' AS party_id, 42 AS raw_name"
    )
    rep = lake_catalog.sync(cat, workers=2, log=_quiet)
    assert rep.added == {"party": 2}
    assert [(t, Path(p).name) for t, p, _why in rep.skipped] == [("party", "00003.parquet")]
    _c, rows = lake_catalog.run_sql(
        "SELECT added_later, count(*) FROM party GROUP BY ALL ORDER BY ALL", catalog=cat
    )
    assert rows == [("X", 2), (None, 9)]
    info = lake_catalog.status(cat)
    assert [Path(s["path"]).name for s in info["skipped"]] == ["00003.parquet"]
    assert "raw_name" in info["skipped"][0]["reason"]
    # The skipped part is tried again on refresh, and still reported once.
    lake_catalog.sync(cat, workers=2, log=_quiet)
    assert len(lake_catalog.status(cat)["skipped"]) == 1
    # Once it is gone from the lake, so is its entry.
    (lake / "oh.testcounty.parcels" / "party" / "00003.parquet").unlink()
    lake_catalog.sync(cat, workers=2, log=_quiet)
    assert lake_catalog.status(cat)["skipped"] == []


def test_column_types_prefer_the_schema_then_the_majority() -> None:
    parts = [
        {"raw_name": "VARCHAR", "n": "INTEGER"},
        {"raw_name": "BIGINT", "n": "BIGINT"},
        {"raw_name": "BIGINT", "n": "BIGINT"},
    ]
    assert lake_catalog.column_types("party", parts) == {"raw_name": "VARCHAR", "n": "BIGINT"}
    assert lake_catalog.column_types("no_such_table", parts)["raw_name"] == "BIGINT"


def test_status_reports_files_rows_bytes_and_lake_counts(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    _build(lake, cat, Selection.make())
    info = lake_catalog.status(cat)
    assert info["base"] == lake.resolve().as_posix()
    assert info["built_at"] and info["refreshed_at"]
    assert info["tables"]["party"]["files"] == 3
    assert info["tables"]["party"]["rows"] == 9
    assert info["tables"]["party"]["bytes"] == sum(
        p.stat().st_size for p in lake.glob("[ow]*/party/*.parquet")
    )
    assert info["lake_counts"] == {
        "parcel": {"lake_counts_json": 1, "registered": 1},
        "party": {"lake_counts_json": 9, "registered": 9},
    }
    assert info["sources"] == 2 and info["unfinished_sources"] == 0
    assert len(info["lake_version"]) == 16
    assert info["ducklake_spec"]


def test_sql_is_read_only(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    _build(lake, cat, Selection.make())
    for bad in (
        "INSERT INTO party (party_id) VALUES ('x')",
        f"COPY (SELECT 1) TO '{tmp_path / 'x.csv'}'",
        "ATTACH ':memory:' AS m",
        "SELECT 1; DROP TABLE party",
        "CALL ducklake_cleanup_old_files('lake', cleanup_all => true)",
    ):
        with pytest.raises(ValueError, match="read-only"):
            lake_catalog.run_sql(bad, catalog=cat)
    # Attached READ_ONLY: even a table function that would change it is refused.
    with pytest.raises(duckdb.Error, match="read-only"):
        lake_catalog.run_sql(
            "SELECT * FROM ducklake_expire_snapshots('lake', versions => [1])", catalog=cat
        )
    assert _count(cat, "party") == 9


def test_connect_without_a_catalog_says_so(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="build"):
        lake_catalog.connect(tmp_path / "none.ducklake")


def test_build_needs_a_slice_and_one_base(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    with pytest.raises(ValueError, match="nothing to register"):
        lake_catalog.sync(cat, None, DirLister(lake), log=_quiet)
    _build(lake, cat, Selection.make(tables=["parcel"]))
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(ValueError, match="built over"):
        lake_catalog.sync(cat, Selection.make(), DirLister(other), log=_quiet)


def test_fresh_starts_over(lake: Path, tmp_path: Path) -> None:
    cat = tmp_path / "lake.ducklake"
    _build(lake, cat, Selection.make())
    lake_catalog.sync(
        cat, Selection.make(tables=["parcel"]), DirLister(lake), fresh=True, workers=2, log=_quiet
    )
    assert set(lake_catalog.status(cat)["tables"]) == {"parcel"}


def test_cli_build_status_sql_attach(
    lake: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cat = str(tmp_path / "lake.ducklake")
    with pytest.raises(SystemExit):
        lake_catalog.main(["--catalog", cat, "build", "--lake", str(lake)])
    capsys.readouterr()
    assert (
        lake_catalog.main(
            ["--catalog", cat, "build", "--lake", str(lake), "--states", "wv", "--workers", "2"]
        )
        == 0
    )
    assert "added 2 parts in 2 tables" in capsys.readouterr().out
    assert lake_catalog.main(["--catalog", cat, "refresh", "--workers", "2"]) == 0
    assert "added 0 parts" in capsys.readouterr().out
    assert lake_catalog.main(["--catalog", cat, "status"]) == 0
    out = capsys.readouterr().out
    assert "party" in out and "4 (vs 4)" in out
    assert lake_catalog.main(["--catalog", cat, "status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["tables"]["party"]["rows"] == 4
    assert (
        lake_catalog.main(
            ["--catalog", cat, "sql", "SELECT count(*) AS n FROM party", "--format", "json"]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == [{"n": 4}]
    assert (
        lake_catalog.main(
            [
                "--catalog",
                cat,
                "sql",
                "SELECT party_id FROM party WHERE raw_name = ? ORDER BY 1",
                "TESTOWNER 1",
                "--format",
                "csv",
            ]
        )
        == 0
    )
    assert capsys.readouterr().out.split() == ["party_id", "wv.testcounty.parcels:p1"]
    assert lake_catalog.main(["--catalog", cat, "attach"]) == 0
    assert "ATTACH 'ducklake:data/lake_catalog/lake.ducklake' AS lake (READ_ONLY)" in (
        capsys.readouterr().out
    )


def test_auth_secret_is_scoped_and_only_with_a_key() -> None:
    base = "https://p.test/storage/v1/object/lake"
    assert lake_catalog.auth_secret_sql(base, None) is None
    assert lake_catalog.auth_secret_sql("/local/lake", "k") is None
    sql = lake_catalog.auth_secret_sql(base, "se'cret")
    assert sql is not None
    assert "TEMPORARY SECRET" in sql and "PERSISTENT" not in sql
    assert f"SCOPE '{base}'" in sql and "'se''cret'" in sql and "'Bearer se''cret'" in sql


class _Bucket:
    """The Supabase Storage list / upload / download calls, in memory."""

    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        if "/object/list/" in url:
            prefix = json.loads(data if isinstance(data, bytes) else b"{}")["prefix"]
            names: dict[str, dict[str, int] | None] = {}
            for key, blob in self.objects.items():
                if key.startswith(prefix):
                    head, sep, _ = key[len(prefix) :].partition("/")
                    names[head] = None if sep else {"size": len(blob)}
            return json.dumps(
                [{"name": n, "metadata": m} for n, m in sorted(names.items())]
            ).encode()
        key = url.split("/object/lake/", 1)[1]
        if method == "POST":
            self.objects[key] = data.read_bytes() if isinstance(data, Path) else bytes(data or b"")
            return b"{}"
        if key not in self.objects:
            raise OSError(f"404 {key}")
        return self.objects[key]


def _store(bucket: _Bucket) -> lake_sync.Store:
    return lake_sync.Store(
        base_url="https://p.test/storage/v1", transport=bucket, retries=0, log=_quiet
    )


def test_store_lister_reads_the_bucket_listing() -> None:
    bucket = _Bucket(
        {
            "oh.a.parcels/_counts.json": b'{"party": 2}',
            "oh.a.parcels/party/00000.parquet": b"x" * 10,
            "oh.a.parcels/party/notes.txt": b"x",
            "oh.b.parcels/party/00000.parquet": b"x" * 5,
            "_search_index/manifest.json": b"{}",
            "derived/oh/m.parquet": b"x",
            "test.tiny/party/00000.parquet": b"x",
        }
    )
    lister = StoreLister(_store(bucket))
    assert lister.base == "https://p.test/storage/v1/object/lake"
    assert lister.sources() == ["oh.a.parcels", "oh.b.parcels"]
    assert lister.files("oh.a.parcels", "party") == {"00000.parquet": 10}
    assert lister.counts("oh.a.parcels") == {"party": 2}
    assert lister.counts("oh.b.parcels") is None
    listed = lake_catalog.inventory(lister, [Selection.make(tables=["party"])], 2, _quiet)
    assert listed["oh.a.parcels"].finished and not listed["oh.b.parcels"].finished
    assert listed["oh.b.parcels"].tables == {"party": {"00000.parquet": 5}}
    assert isinstance(lake_catalog.lister_for(lister.base), StoreLister)
    assert isinstance(lake_catalog.lister_for("/some/lake"), DirLister)


def test_publish_and_pull_through_the_bucket(
    lake: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat = tmp_path / "lake.ducklake"
    _build(lake, cat, Selection.make())
    bucket = _Bucket({})
    monkeypatch.setattr(lake_catalog, "PART_BYTES", 1_000_000)  # several parts
    keys = lake_catalog.publish(_store(bucket), cat, log=_quiet)
    assert len(keys) > 1 and keys[0] == "_lake_catalog/lake.ducklake.000"
    assert b"".join(bucket.objects[k] for k in keys) == cat.read_bytes()
    manifest = json.loads(bucket.objects[lake_catalog.SHARE_MANIFEST])
    assert manifest["tables"]["party"]["rows"] == 9 and manifest["parts"] == keys
    other = tmp_path / "elsewhere" / "lake.ducklake"
    lake_catalog.pull(_store(bucket), other, log=_quiet)
    assert _count(other, "party") == 9
    bucket.objects[keys[-1]] = b"corrupt"
    with pytest.raises(ValueError, match="SHA-256"):
        lake_catalog.pull(_store(bucket), other, log=_quiet)
    assert _count(other, "party") == 9  # the good copy is kept
