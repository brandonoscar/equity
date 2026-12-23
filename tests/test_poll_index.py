"""Polled feeds: what is already stored, kept as small key files. Offline."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar

import duckdb
import pytest

from equity import lake, poll_index, refresh
from equity.lake_sync import START_FAILED, pull_state, push

from .test_ingest import Tiny
from .test_lake_sync import FakeBucket, make_store

NOW = datetime(2026, 12, 22, tzinfo=UTC)
RULE = refresh.Rule(("*",), (), timedelta(hours=2), "append")
SID = "test.tiny"


class Polled(Tiny):
    append_polls: ClassVar[bool] = True


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[FakeBucket, Path]:
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Polled)
    return FakeBucket(), tmp_path


def poll(bucket: FakeBucket, root: Path, n: int, ids: str, mp: pytest.MonkeyPatch) -> Path:
    """One refresh run on a machine that starts empty, as the workflow does it."""
    here = root / f"run{n}"
    here.mkdir()
    mp.setattr(lake, "LAKE", here)
    store = make_store(bucket)
    pull_state(store, here)
    assert poll_index.pull_polls(store, here, [SID], log=lambda m: None) == [SID]
    refresh.start(SID, here, NOW, RULE)
    src = here / SID
    plan = json.loads((src / "_plan.json").read_text()) if n else [{}]
    plan[-1]["ids"] = ids
    (src / "_plan.json").write_text(json.dumps(plan))
    lake.build(SID, raw_dir=root / "raw")
    assert refresh.finish(SID, here, NOW + timedelta(hours=n), RULE) is not None
    push(store, here, only=frozenset({SID}), mirror=True)
    return src


def stored(bucket: FakeBucket, root: Path) -> list[str]:
    out = root / "all"
    out.mkdir(exist_ok=True)
    for i, (k, v) in enumerate(bucket.objects.items()):
        if k.startswith(f"{SID}/parcel/"):
            (out / f"{i}.parquet").write_bytes(v)
    rows = duckdb.sql(f"SELECT parcel_uid FROM '{out}/*.parquet' ORDER BY 1").fetchall()
    return [r[0] for r in rows]


def test_each_run_stores_only_new_rows_without_the_old_parts(
    world: tuple[FakeBucket, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket, root = world
    poll(bucket, root, 0, "1,2", monkeypatch)
    poll(bucket, root, 1, "1,2,3", monkeypatch)
    bucket.calls.clear()
    src = poll(bucket, root, 2, "2,3,4", monkeypatch)
    assert stored(bucket, root) == ["99001-1", "99001-2", "99001-3", "99001-4"]
    got = [u for m, u, _ in bucket.calls if m == "GET" and "/parcel/" in u]
    assert got == []  # no old part was downloaded
    assert sorted(p.name for p in (src / "parcel").glob("*")) == ["00002.parquet"]
    assert f"{SID}/parcel/00000.parquet" in bucket.objects  # and none was mirrored away
    assert not any("_pulled" in k for k in bucket.objects)


def test_a_push_cut_before_the_keys_is_caught_up_from_the_parts(
    world: tuple[FakeBucket, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket, root = world
    poll(bucket, root, 0, "1", monkeypatch)
    old = {k: v for k, v in bucket.objects.items() if "/_known/" in k}
    poll(bucket, root, 1, "1,2", monkeypatch)
    bucket.objects.update(old)  # the second run's keys never arrived
    poll(bucket, root, 2, "1,2,3", monkeypatch)
    assert stored(bucket, root) == ["99001-1", "99001-2", "99001-3"]


def test_changed_columns_or_markers_make_the_keys_again(
    world: tuple[FakeBucket, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket, root = world
    poll(bucket, root, 0, "1", monkeypatch)
    key = f"{SID}/_known/_meta.json"
    meta = json.loads(bucket.objects[key])
    for n, change in enumerate(({"columns": {"parcel": ["old"]}}, {"parts": {"00000": "x"}}), 1):
        bucket.objects[key] = json.dumps({**meta, **change}).encode()
        poll(bucket, root, n, "1,2", monkeypatch)
        assert stored(bucket, root) == ["99001-1", "99001-2"]


def test_a_part_storage_lost_is_reported_and_does_not_stop_polling(
    world: tuple[FakeBucket, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket, root = world
    poll(bucket, root, 0, "1", monkeypatch)
    for k in [k for k in bucket.objects if "/_known/" in k or "/parcel/" in k]:
        del bucket.objects[k]
    here = root / "look"
    pull_state(make_store(bucket), here)
    log: list[str] = []
    poll_index.pull_polls(make_store(bucket), here, [SID], log=log.append)
    assert any("no files for finished parts ['00000']" in m for m in log)
    poll(bucket, root, 1, "1,2", monkeypatch)
    assert stored(bucket, root) == ["99001-1", "99001-2"]  # stored again when seen again


def test_a_feed_that_cannot_be_pulled_is_skipped_and_not_recorded(
    world: tuple[FakeBucket, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bucket, root = world
    poll(bucket, root, 0, "1", monkeypatch)
    for k in [k for k in bucket.objects if "/_known/" in k]:
        del bucket.objects[k]
    here = root / "bad"
    pull_state(make_store(bucket), here)

    def broken(method: str, url: str, data: object, headers: dict[str, str]) -> bytes:
        raise OSError("storage is down")

    store = make_store(bucket)
    store.transport = broken
    assert poll_index.pull_polls(store, here, [SID], log=lambda m: None) == []
    assert (here / SID / START_FAILED).exists()
    monkeypatch.setattr(refresh, "rules", lambda: [RULE])
    before = (here / SID / "_refreshed.json").read_text()
    assert refresh.main(["--lake", str(here), "start", SID]) == 0
    monkeypatch.setattr(lake, "LAKE", here)
    monkeypatch.setattr(lake, "build_catalog", lambda: [])
    lake.run_all(1, 0, [SID])
    assert refresh.main(["--lake", str(here), "finish", SID]) == 1  # nothing refreshed
    out = capsys.readouterr().out
    assert "skipped" in out and "last good build kept: not started" in out
    assert (here / SID / "_refreshed.json").read_text() == before


def test_one_source_that_fails_to_start_does_not_stop_the_next(
    world: tuple[FakeBucket, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, root = world
    monkeypatch.setattr(refresh, "rules", lambda: [RULE])
    for sid in ("aa.bad", "bb.good"):
        (root / sid / "_parts").mkdir(parents=True)
        (root / sid / "_plan.json").write_text("[{}]")
        (root / sid / "_counts.json").write_text("{}")
    (root / "aa.bad" / "_parts" / "00000.json").write_text("{}")
    assert refresh.main(["--lake", str(root), "start", "aa.bad", "bb.good"]) == 0
    out = capsys.readouterr().out
    assert "::warning::aa.bad: start failed" in out and "bb.good: poll 1 added" in out
    assert (root / "aa.bad" / START_FAILED).exists()


def test_an_offloaded_marker_no_longer_blocks_a_feed_whose_parts_were_pulled(
    world: tuple[FakeBucket, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket, root = world
    src = poll(bucket, root, 0, "1", monkeypatch)
    (src / "_offloaded").write_text("x")
    push(make_store(bucket), root / "run0", only=frozenset({SID}))
    poll(bucket, root, 1, "1,2", monkeypatch)
    assert stored(bucket, root) == ["99001-1", "99001-2"]
    assert "_offloaded" not in json.loads(bucket.objects[f"{SID}/_state.json"])


def test_pull_reads_whole_tables_only_for_dated_tax_snapshots(
    world: tuple[FakeBucket, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket, root = world
    poll(bucket, root, 0, "1", monkeypatch)
    for whole in (False, True):
        here = root / f"pull{whole}"
        pull_state(make_store(bucket), here)
        monkeypatch.setattr(
            "equity.tax_balances.tax_sources", lambda w=whole: {SID} if w else set()
        )
        refresh.pull(make_store(bucket), here, [SID])
        assert (here / SID / "parcel" / "00000.parquet").exists() is whole


def test_platform_configs_are_the_callers_own_copies() -> None:
    from equity.adapters.recorder_platform import platform_configs

    first = platform_configs("edoctec_records")
    assert first
    want = json.dumps(first, default=str, sort_keys=True)
    first[0].clear()
    assert json.dumps(platform_configs("edoctec_records"), default=str, sort_keys=True) == want
