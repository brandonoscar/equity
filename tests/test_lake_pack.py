"""equity.lake_pack: a downloaded table's small files in a few, the same rows. Offline."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from equity import lake_pack
from equity.lake_sync import PULLED, Store, pull_parts, push
from tests.test_lake_sync import FakeBucket, make_store

SOURCE = "oh.testburg.judgments"
TABLE = "party"


@pytest.fixture(autouse=True)
def few(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lake_pack, "MIN_FILES", 5)
    monkeypatch.setattr(lake_pack, "BATCH", 4)


def day(path: Path, n: int, extra: str = "") -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    duckdb.execute(
        f"COPY (SELECT 'p{n}' AS party_id, 'TESTOWNER {n}' AS raw_name{extra})"
        f" TO '{path.as_posix()}' (FORMAT PARQUET)"
    )
    return path.read_bytes()


@pytest.fixture
def stored(tmp_path: Path) -> tuple[FakeBucket, Store]:
    """Ten days of one source; the later ones also have a column the first lack."""
    bucket = FakeBucket()
    for n in range(10):
        extra = ", 'org' AS party_kind" if n > 6 else ""
        key = f"{SOURCE}/{TABLE}/{n:05d}.parquet"
        bucket.objects[key] = day(tmp_path / "made" / f"{n}.parquet", n, extra)
    return bucket, make_store(bucket)


def rows(lake: Path) -> list[tuple[object, ...]]:
    files = (lake / SOURCE / TABLE / "*.parquet").as_posix()
    return duckdb.execute(
        f"SELECT * FROM read_parquet('{files}', union_by_name = true) ORDER BY party_id"
    ).fetchall()


def names(lake: Path) -> list[str]:
    return sorted(p.name for p in (lake / SOURCE / TABLE).iterdir())


def test_a_packed_table_holds_the_same_rows_in_fewer_files(
    tmp_path: Path, stored: tuple[FakeBucket, Store]
) -> None:
    lake = tmp_path / "lake"
    assert pull_parts(stored[1], lake, [SOURCE]) == 10
    before = rows(lake)
    assert lake_pack.main(["--lake", str(lake), SOURCE, "oh.not.there"]) == 0
    assert names(lake) == [f"pack-0000{i}.parquet" for i in range(3)]
    assert rows(lake) == before
    assert not (lake / SOURCE / lake_pack.WORK).exists()


def test_the_next_run_downloads_only_what_is_new(
    tmp_path: Path, stored: tuple[FakeBucket, Store]
) -> None:
    bucket, store = stored
    lake = tmp_path / "lake"
    pull_parts(store, lake, [SOURCE])
    lake_pack.pack(lake, [SOURCE])
    assert pull_parts(store, lake, [SOURCE]) == 0
    for n in range(10, 15):
        bucket.objects[f"{SOURCE}/{TABLE}/{n:05d}.parquet"] = day(tmp_path / f"{n}.parquet", n)
    assert pull_parts(store, lake, [SOURCE]) == 5
    assert len(rows(lake)) == 15
    assert lake_pack.pack(lake, [SOURCE]) == 5  # packed beside the first packs
    assert len(names(lake)) == 5
    assert len(rows(lake)) == 15
    assert pull_parts(store, lake, [SOURCE]) == 0


def test_a_packed_file_stored_again_is_not_read_twice(
    tmp_path: Path, stored: tuple[FakeBucket, Store]
) -> None:
    bucket, store = stored
    lake = tmp_path / "lake"
    pull_parts(store, lake, [SOURCE])
    lake_pack.pack(lake, [SOURCE])
    bucket.objects[f"{SOURCE}/{TABLE}/00003.parquet"] = day(
        tmp_path / "again.parquet", 3, ", 'a longer row than it was' AS address_id"
    )
    assert pull_parts(store, lake, [SOURCE]) == 10
    assert len(rows(lake)) == 10
    assert not (lake / SOURCE / lake_pack.PACKED).exists()


def test_a_pack_stopped_before_it_was_moved_in_is_downloaded_again(
    tmp_path: Path, stored: tuple[FakeBucket, Store], monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    pull_parts(stored[1], lake, [SOURCE])

    def killed(self: Path, target: Path) -> Path:
        if self.parent.name == TABLE:
            raise KeyboardInterrupt
        return rename(self, target)

    rename = Path.rename
    monkeypatch.setattr(Path, "replace", killed)
    with pytest.raises(KeyboardInterrupt):
        lake_pack.pack(lake, [SOURCE])
    monkeypatch.undo()
    assert names(lake) == []
    assert pull_parts(stored[1], lake, [SOURCE]) == 10
    assert len(rows(lake)) == 10


def test_a_pack_that_lost_rows_keeps_the_files(
    tmp_path: Path, stored: tuple[FakeBucket, Store], monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    pull_parts(stored[1], lake, [SOURCE])
    counts = iter([4, 3])
    monkeypatch.setattr(lake_pack, "_rows", lambda con, files: next(counts))
    with pytest.raises(RuntimeError, match="4 rows packed as 3"):
        lake_pack.pack(lake, [SOURCE])
    assert len(names(lake)) == 10


def test_few_or_big_files_and_builds_of_this_machine_are_left(
    tmp_path: Path, stored: tuple[FakeBucket, Store], monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    pull_parts(stored[1], lake, [SOURCE])
    monkeypatch.setattr(lake_pack, "MIN_FILES", 11)
    assert lake_pack.pack(lake, [SOURCE]) == 0
    monkeypatch.setattr(lake_pack, "MIN_FILES", 5)
    monkeypatch.setattr(lake_pack, "SMALL_BYTES", 10)
    assert lake_pack.pack(lake, [SOURCE]) == 0
    monkeypatch.undo()
    (lake / SOURCE / PULLED).unlink()
    assert lake_pack.pack(lake, [SOURCE]) == 0
    assert len(names(lake)) == 10


def test_a_packed_source_is_never_stored(tmp_path: Path, stored: tuple[FakeBucket, Store]) -> None:
    bucket, store = stored
    lake = tmp_path / "lake"
    pull_parts(store, lake, [SOURCE])
    lake_pack.pack(lake, [SOURCE])
    before = dict(bucket.objects)
    push(store, lake)
    assert bucket.objects == before
    packed = json.loads((lake / SOURCE / lake_pack.PACKED).read_text())[TABLE]
    assert len(packed["parts"]) == 10
