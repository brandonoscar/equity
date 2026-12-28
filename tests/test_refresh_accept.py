"""A refresh cut off, killed or come back empty never replaces the stored build. Offline."""

from __future__ import annotations

import json
import tempfile
import time
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

import duckdb
import pytest

from equity import health_history, refresh
from equity.lake_sync import UNACCEPTED, Body, pull_state, push

from .test_ingest import Tiny
from .test_lake_sync import FakeBucket, make_store

NOW = datetime(2026, 12, 22, tzinfo=UTC)
WEEKLY = refresh.Rule(("*",), (), timedelta(hours=168), "rebuild")
LISTING = refresh.Rule(("*",), (), timedelta(hours=24), "listing", "instrument")
POLL = refresh.Rule(("*",), (), timedelta(hours=2), "append")
SID = "zz.src"
PARTS = 45


@pytest.fixture(autouse=True)
def adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Tiny)
    monkeypatch.setattr("equity.ingest.partitions", lambda a: [{} for _ in range(PARTS)])


@cache
def parquet(tag: str, table: str, rows: int) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        duckdb.sql(f"COPY (SELECT '{tag}' AS built, 1 AS n FROM range({rows or 1})) TO "
                   f"'{tmp}/x.parquet' (FORMAT PARQUET, COMPRESSION UNCOMPRESSED)")  # fmt: skip
        return Path(tmp, "x.parquet").read_bytes()


def build(src: Path, parts: int, rows: int, tag: str, of: int = PARTS) -> None:
    """What lake.build leaves after `parts` of `of` partitions, `rows` instruments in each."""
    (src / "_parts").mkdir(parents=True, exist_ok=True)
    if not (src / "_plan.json").exists():
        (src / "_plan.json").write_text(json.dumps([{}] * of))
    for i in range(parts):
        for table in ("fetch_log", *(("instrument",) if rows else ())):
            (src / table).mkdir(exist_ok=True)
            (src / table / f"{i:05d}.parquet").write_bytes(parquet(tag, table, rows))
        (src / "_parts" / f"{i:05d}.json").write_text(json.dumps({"counts": {}, "by": tag}))
    if parts == of:
        counts = {"fetch_log": of} | ({"instrument": rows * of} if rows else {})
        (src / "_counts.json").write_text(json.dumps(counts))


@pytest.fixture
def bucket(tmp_path: Path) -> FakeBucket:
    """Storage holding a good 45-part build of 4,500 rows, last refreshed 8 days ago."""
    b = FakeBucket()
    src = tmp_path / "first" / SID
    build(src, PARTS, 100, "old")
    (src / "_refreshed.json").write_text(
        json.dumps({"at": (NOW - timedelta(days=8)).isoformat(), "counts": {}})
    )
    push(make_store(b), tmp_path / "first")
    return b


def machine(bucket: FakeBucket, root: Path, name: str) -> Path:
    here = root / name
    here.mkdir()
    pull_state(make_store(bucket), here)
    return here


def data(bucket: FakeBucket) -> dict[str, bytes]:
    return {k: v for k, v in bucket.objects.items() if k.endswith(".parquet")}


def publish(bucket: FakeBucket, here: Path) -> list[str]:
    return push(make_store(bucket), here, only=frozenset({SID}), mirror=True).held


def counts(here: Path) -> dict[str, int]:
    out: dict[str, int] = json.loads((here / SID / "_counts.json").read_text())
    return out


@pytest.mark.parametrize("finished", [True, False], ids=["finish ran", "killed before finish"])
def test_a_rebuild_cut_after_any_part_leaves_the_old_build(
    bucket: FakeBucket, tmp_path: Path, finished: bool
) -> None:
    good = data(bucket)
    for cut in range(PARTS):
        here = machine(bucket, tmp_path, f"m{cut}")
        refresh.start(SID, here, NOW, WEEKLY)
        build(here / SID, cut, 100, "new")
        if finished:
            assert refresh.finish(SID, here, NOW, WEEKLY) is None
        assert publish(bucket, here) == [SID]
        after = machine(bucket, tmp_path, f"after{cut}")
        assert data(bucket) == good
        assert counts(after) == {"fetch_log": PARTS, "instrument": 4500}
        assert len(list((after / SID / "_parts").glob("*.json"))) == PARTS
        assert refresh.due(after, NOW + timedelta(days=8), [WEEKLY], [SID]) == [SID]


@pytest.mark.parametrize("rule", [WEEKLY, LISTING], ids=["rebuild", "listing"])
def test_an_empty_reload_is_refused_and_a_good_one_then_replaces(
    bucket: FakeBucket, tmp_path: Path, rule: refresh.Rule, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = data(bucket)
    here = machine(bucket, tmp_path, "empty")
    refresh.start(SID, here, NOW, rule)
    build(here / SID, PARTS, 0, "new")
    assert refresh.finish(SID, here, NOW, rule) is None
    assert not (here / SID / "_snapshots").exists()
    publish(bucket, here)
    assert data(bucket) == good

    later = machine(bucket, tmp_path, "later")
    assert counts(later)["instrument"] == 4500
    (alert,) = health_history.refresh_alerts(later, NOW)
    assert (alert["alert"], alert["detail"]) == (
        "refresh_refused", "empty: instrument: 4,500 -> 0 rows (try 1, 2026-12-22)")  # fmt: skip
    # Tried again after a wait, not in every run.
    assert refresh.due(later, NOW + timedelta(hours=4), [rule], [SID]) == []
    assert refresh.due(later, NOW + timedelta(hours=6), [rule], [SID]) == [SID]

    monkeypatch.setattr("equity.ingest.partitions", lambda a: [{} for _ in range(40)])
    monkeypatch.setattr("equity.tax_balances.tax_sources", lambda: set())
    monkeypatch.setattr("equity.registry_history.registry_sources", lambda: set())
    refresh.start(SID, later, NOW + timedelta(hours=6), rule)
    build(later / SID, 40, 100, "new", of=40)
    # The listing copy reads real Parquet, which these stand-in files are not.
    done = refresh.finish(SID, later, NOW + timedelta(hours=6), WEEKLY)
    assert done is not None and done["counts"]["instrument"] == 4000
    assert publish(bucket, later) == []
    stored = data(bucket)
    assert len(stored) == 80 and all(b"new" in v for v in stored.values())
    last = machine(bucket, tmp_path, "last")
    assert not (last / SID / "_refresh_failed.json").exists()
    assert not [k for k in bucket.objects if k.endswith(UNACCEPTED)]


def test_what_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def why(rule: refresh.Rule, had: dict[str, int], has: dict[str, int]) -> str | None:
        no = refresh.refusal(SID, rule, had, has)
        return no[0] if no else None

    old = {"instrument": 1000, "party": 2000, "fetch_log": 9000}
    assert why(WEEKLY, old, {"instrument": 1000, "party": 999}) == "shrank"
    assert why(WEEKLY, old, {"instrument": 850, "party": 1700}) is None  # nightly alert only
    assert why(WEEKLY, old, {"fetch_log": 9000}) == "empty"
    assert why(LISTING, old, {"instrument": 1, "party": 1}) is None  # sales are held, drop off
    assert why(LISTING, old, {"party": 2000}) == "empty"
    assert why(POLL, old, {}) is None
    owners = {"parcel": 45000, "ownership_period": 45000}
    assert why(WEEKLY, owners, {"parcel": 45000}) == "empty"  # one table lost, the rest fine
    assert why(WEEKLY, owners, {"parcel": 45000, "ownership_period": 9000}) == "shrank"
    assert why(WEEKLY, {"parcel": 900, "ownership_period": 9}, {"parcel": 900}) is None
    assert why(WEEKLY, {"instrument": 9}, {"instrument": 1}) is None
    assert why(WEEKLY, {"fetch_log": 9}, {"fetch_log": 9}) is None  # was empty before
    monkeypatch.setattr(refresh, "_load", lambda *a: {"may_shrink": ["zz.*"]})
    assert why(WEEKLY, old, {}) is None


def test_an_empty_sale_list_is_believed_after_three_reads_over_two_days(tmp_path: Path) -> None:
    src = tmp_path / SID
    build(src, PARTS, 100, "old")
    got = []
    for hours in (0, 6, 24, 47, 60):
        at = NOW + timedelta(hours=hours)
        refresh.start(SID, tmp_path, at, LISTING)
        build(src, PARTS, 0, "new")
        got.append(refresh.finish(SID, tmp_path, at, LISTING) is not None)
    assert got == [False, False, False, False, True]
    assert not (src / UNACCEPTED).exists() and not (src / "_refresh_failed.json").exists()


def test_a_failed_poll_leaves_the_feed_finished_and_a_first_load_is_stored_as_it_goes(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    here = machine(bucket, tmp_path, "poll")
    before = {k: v for k, v in bucket.objects.items() if not k.endswith("_state.json")}
    for m in (here / SID / "_parts").glob("*.json"):
        m.write_text(json.dumps({"counts": {}}))  # no rows: no stored part needs to be local
    refresh.start(SID, here, NOW, POLL)
    assert refresh.finish(SID, here, NOW, POLL) is None
    assert publish(bucket, here) == [SID]
    assert {k: v for k, v in bucket.objects.items() if not k.endswith("_state.json")} == before
    assert counts(machine(bucket, tmp_path, "after"))["instrument"] == 4500

    fresh = tmp_path / "fresh"
    build(fresh / SID, 3, 100, "new")  # never finished: its progress is stored
    refresh.finish(SID, fresh, NOW, POLL)
    assert push(make_store(bucket), fresh, only=frozenset({SID})).held == []


def test_a_source_that_never_finishes_goes_to_the_back_and_alerts(tmp_path: Path) -> None:
    old = (NOW - timedelta(days=9)).isoformat()
    for sid in ("aa.big", "bb.ok"):
        build(tmp_path / sid, PARTS, 1, "old")
    (tmp_path / "bb.ok" / "_refreshed.json").write_text(json.dumps({"at": old}))
    big = tmp_path / "aa.big"
    ids = ["aa.big", "bb.ok"]
    assert refresh.due(tmp_path, NOW, [WEEKLY], ids) == ids
    for n in range(3):
        assert len(health_history.refresh_alerts(tmp_path, NOW)) == 0
        rec = refresh.record_failure(big, NOW, "not finished", "3 of 45 parts built")
        assert rec["tries"] == n + 1
    assert [a["source_id"] for a in health_history.refresh_alerts(tmp_path, NOW)] == ["aa.big"]
    assert refresh.due(tmp_path, NOW + timedelta(hours=19), [WEEKLY], ids) == ["bb.ok"]
    assert refresh.due(tmp_path, NOW + timedelta(hours=21), [WEEKLY], ids) == ["bb.ok", "aa.big"]


def test_one_refused_source_does_not_block_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(refresh, "rules", lambda: [WEEKLY])
    monkeypatch.setattr("equity.tax_balances.tax_sources", lambda: set())
    monkeypatch.setattr("equity.registry_history.registry_sources", lambda: set())
    for sid in ("aa.bad", "bb.ok"):
        build(tmp_path / sid, PARTS, 100, "old")
    refresh.main(["--lake", str(tmp_path), "start", "aa.bad", "bb.ok"])
    build(tmp_path / "aa.bad", PARTS, 0, "new")
    build(tmp_path / "bb.ok", PARTS, 100, "new")
    assert refresh.main(["--lake", str(tmp_path), "finish", "aa.bad", "bb.ok"]) == 0
    out = capsys.readouterr().out
    assert "::warning::aa.bad: refresh not accepted, last good build kept: empty" in out
    assert "bb.ok: refreshed" in out
    assert push(make_store(FakeBucket()), tmp_path).held == ["aa.bad"]


def test_a_finished_poll_is_stored_even_if_the_job_dies_before_finish(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    here = machine(bucket, tmp_path, "poll")
    for m in (here / SID / "_parts").glob("*.json"):
        m.write_text(json.dumps({"counts": {}}))
    refresh.start(SID, here, NOW, POLL)
    build(here / SID, PARTS + 1, 100, "new", of=PARTS + 1)
    assert publish(bucket, here) == []
    assert f"{SID}/instrument/{PARTS:05d}.parquet" in bucket.objects
    assert counts(machine(bucket, tmp_path, "after"))["instrument"] == 4600


def test_one_failed_upload_does_not_leave_another_source_with_stale_parts(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    here = tmp_path / "both"
    build(here / SID, 40, 100, "new", of=40)
    build(here / "aa.down", 2, 100, "new", of=2)

    def flaky(method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
        if method == "POST" and "/object/lake/aa.down/" in url:
            raise OSError("storage is down")
        return bucket(method, url, data, headers)

    store = make_store(bucket)
    store.transport = flaky
    with pytest.raises(OSError, match="storage is down"):
        push(store, here, only=frozenset({SID, "aa.down"}), mirror=True)
    assert len(data(bucket)) == 80 and f"{SID}/instrument/00044.parquet" not in bucket.objects
    assert counts(machine(bucket, tmp_path, "after"))["instrument"] == 4000


def test_a_source_still_waiting_is_stored_when_another_fails(
    bucket: FakeBucket, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("equity.lake_sync.WORKERS", 1)
    here = tmp_path / "both"
    build(here / SID, 40, 100, "new", of=40)
    build(here / "aa.down", 2, 100, "new", of=2)
    build(here / "mm.slow", 2, 100, "new", of=2)  # keeps SID waiting while aa.down fails

    def flaky(method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
        if method == "POST" and "/object/lake/aa.down/" in url:
            raise OSError("storage is down")
        if method == "POST" and "/object/lake/mm.slow/" in url:
            time.sleep(0.05)
        return bucket(method, url, data, headers)

    store = make_store(bucket)
    store.transport = flaky
    with pytest.raises(OSError, match="storage is down"):
        push(store, here, only=frozenset({SID, "aa.down", "mm.slow"}), mirror=True)
    assert sum(k.startswith(f"{SID}/") for k in data(bucket)) == 80


def test_stale_parts_go_after_the_data_and_before_the_state(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    here = tmp_path / "new"
    build(here / SID, 40, 100, "new", of=40)
    bucket.calls.clear()
    publish(bucket, here)
    steps = [(m, u) for m, u, _ in bucket.calls if m in ("POST", "DELETE")
             and "/object/list/" not in u]  # fmt: skip
    gone = next(i for i, (m, _) in enumerate(steps) if m == "DELETE")
    assert all("_state.json" not in u and "_counts.json" not in u for _, u in steps[:gone])
    assert not any(u.endswith(".parquet") for _, u in steps[gone:])


def test_a_refusal_is_added_to_the_state_another_machine_stored_meanwhile(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    here = machine(bucket, tmp_path, "cut")
    refresh.start(SID, here, NOW, WEEKLY)
    build(here / SID, 3, 100, "new")
    refresh.finish(SID, here, NOW, WEEKLY)
    build(tmp_path / "hand" / SID, 50, 100, "hand", of=50)
    push(make_store(bucket), tmp_path / "hand")
    publish(bucket, here)
    after = machine(bucket, tmp_path, "after")
    assert counts(after)["instrument"] == 5000
    assert len(list((after / SID / "_parts").glob("*.json"))) == 50


def test_an_unreadable_failure_record_stops_nothing(tmp_path: Path) -> None:
    build(tmp_path / SID, PARTS, 100, "old")
    (tmp_path / SID / "_refresh_failed.json").write_text("")
    assert refresh.due(tmp_path, NOW, [WEEKLY], [SID]) == [SID]
    assert health_history.refresh_alerts(tmp_path, NOW) == []
    assert refresh.record_failure(tmp_path / SID, NOW, "empty", "x")["tries"] == 1
