"""Faults a second reader found in the repair tool: what other machines do between its steps."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import source_lock
from equity.lake_sync import pull_parts, pull_state, push
from equity.quality import repair_days as r

from .test_repair_days import (
    DAYS,
    LATER,
    SID,
    STAMP,
    Lake,
    as_before_the_manifests,
    parquet,
    table,
)


def test_an_old_lock_note_does_not_block_for_ever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repair stopped here half way, and another machine put it right once the lock lapsed."""
    clock = [source_lock._now()]

    def now() -> datetime:
        return clock[0]

    monkeypatch.setattr(source_lock, "_now", now)
    monkeypatch.setattr(source_lock.take, "__defaults__", (3.0, now))
    whole = Lake(tmp_path)
    whole.read()
    asked = whole.down_after(10**9)
    whole.replace()
    lake = Lake(tmp_path / "b")
    lake.read()
    here = lake.stage
    lake.down_after(asked[0] - 8)
    with pytest.raises(r.RepairError):
        lake.replace()
    lake.store.transport = lake.bucket
    clock[0] += timedelta(hours=4)
    lake.stage = tmp_path / "other"
    lake.undo()
    clock[0] += timedelta(days=30)
    lake.stage = here
    lake.read()
    assert lake.replace(LATER) == 3


def test_a_day_undone_elsewhere_is_read_again_here(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    here = lake.stage
    lake.read()
    lake.replace()
    lake.stage = tmp_path / "other"
    lake.undo()
    lake.stage = here
    lake.read()
    assert len(lake.asked) == 6
    assert lake.replace(LATER) == 3


def test_a_repaired_day_stored_again_is_read_again(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    lake.replace()
    for name in ("instrument", "party", "data_issue"):
        key = f"{SID}/{name}/00000.parquet"
        lake.bucket.objects[key] = lake.first[key]
    lake.read()
    assert lake.asked == [*DAYS, DAYS[0]]


def test_a_day_stored_while_the_backup_is_saved_is_not_overwritten(tmp_path: Path) -> None:
    """LAKE_LOCKS is off by default, so a loader's push does not see the repair's lock."""
    lake = Lake(tmp_path)
    lake.read()
    here = tmp_path / "loader" / "lake"
    pull_state(lake.store, here, frozenset({SID}))
    pull_parts(lake.store, here, [SID])
    rows = [f"{DAYS[0]}-{x}" for x in "abcXYZ"]
    parquet(here / SID / "instrument" / "00000.parquet", "instrument", rows)
    marker = here / SID / "_parts" / "00000.json"
    counts = {"instrument": 6, "party": 1, "data_issue": 1}
    marker.write_text(
        json.dumps({**json.loads(marker.read_text()), "build": "other", "counts": counts})
    )
    done: list[bool] = []

    def call(method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
        if method == "POST" and f"/{r.BACKUP}/" in url and not done:
            done.append(True)
            lake.store.transport = lake.bucket
            assert not push(lake.store, here).behind
        return lake.bucket(method, url, data, headers)

    lake.store.transport = call
    with pytest.raises(r.RepairError, match="nothing was changed"):
        lake.replace()
    assert done
    assert lake.keys("instrument", "00000") == rows


def test_a_backup_without_a_manifest_that_lacks_a_whole_day_is_refused(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    lake.replace()
    as_before_the_manifests(lake)
    saved = f"{r.BACKUP}/{SID}/{STAMP}/"
    for key in [k for k in lake.bucket.objects if k.startswith(saved) and "/00001." in k]:
        del lake.bucket.objects[key]
    before = lake.source()
    with pytest.raises(r.RepairError, match="has no file of 1 days"):
        lake.undo()
    assert lake.source() == before


def test_an_old_backup_still_works_after_a_later_repair_was_undone(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read(DAYS[0])
    lake.replace()
    as_before_the_manifests(lake)
    lake.stage = tmp_path / "b"
    lake.site[DAYS[0]] = {"instrument": [f"{DAYS[0]}-{x}" for x in "abcd"], "party": ["p1"]}
    lake.read(DAYS[0])
    lake.replace(LATER)
    lake.undo(LATER)
    lake.undo()
    assert lake.as_first()


def test_a_name_that_is_gone_from_one_side_of_a_deed_holds_the_day(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    for side in (old, new):
        table(side, "party", "party_id, raw_name", "('p', 'TESTOWNER A')", "('q', 'TESTOWNER A')")
        table(side, "instrument", "instrument_uid, doc_type", "('a', 'DEED')")
    columns = "instrument_uid, role, seq, party_id"
    grantor, grantee = "('a', 'grantor', 1, 'p')", "('a', 'grantee', 1, 'q')"
    table(old, "instrument_party", columns, grantor, grantee)
    table(new, "instrument_party", columns, grantor)
    found = r.compare(old, new, "00000", DAYS[0], {})
    assert found.lost == {"instrument_party names": 1}


def test_one_day_the_site_does_not_give_blocks_no_other(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    parquet(tmp_path / "x.parquet", "party", ["p1", "p1"])
    lake.bucket.objects[f"{SID}/party/00002.parquet"] = (tmp_path / "x.parquet").read_bytes()
    lake.site[DAYS[2]] = ValueError("no")
    lake.read()
    assert lake.replace() == 2
