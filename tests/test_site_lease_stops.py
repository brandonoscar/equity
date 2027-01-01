"""Ways for a site to stay locked after its load, or for busy sites to keep the others waiting
(equity.site_lease), from a second review on 2026-12-30. Offline: bucket and clock are made up."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import health_history, lake, lake_sync, refresh, site_lease
from equity.lake_sync import LockedError
from equity.site_lease import Group, acquire

from .test_lake_sync import make_store
from .test_site_lease import NEBRASKA, Bucket, Clock

COUNTIES = ["ne.adams.recorder_index", "ne.antelope.recorder_index", "ne.banner.recorder_index"]
RULE = refresh.Rule(("*",), (), timedelta(days=7), "rebuild", None)
T0 = datetime(2026, 12, 1, tzinfo=UTC)


class Refusing(Bucket):
    """Storage that refuses to take a site back, so many times."""

    refusals = 1

    def __call__(self, method: str, url: str, data: Any, headers: Any) -> Any:
        if method == "POST" and data and b'"released": true' in bytes(data) and self.refusals:
            self.refusals -= 1
            raise OSError("HTTP 429")
        return super().__call__(method, url, data, headers)


@pytest.mark.parametrize("refusals", [1, 3])
def test_a_site_that_is_not_given_back_at_once_ends_no_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusals: int
) -> None:
    """One refused request is asked again. After three the site stays locked for up to half an
    hour, and the run that locked it waits for it."""
    bucket, clock, tick = Refusing(), Clock(), [0.0]
    bucket.refusals = refusals
    loaded: list[str] = []

    class Program:
        def __init__(self, command: list[str], **_: Any) -> None:
            self.sid, self.left, self.returncode = command[-1], 3, 0
            site_lease.kept_note(tmp_path, self.sid).unlink(missing_ok=True)
            try:
                self.lease = acquire(make_store(bucket), NEBRASKA, self.sid, clock)
            except LockedError:
                self.returncode, self.left = site_lease.BUSY, 1

        def poll(self) -> int | None:
            self.left -= 1
            if self.left > 0:
                return None
            if self.returncode == 0:
                self.lease.release()
                if self.lease.locks:
                    site_lease.kept_note(tmp_path, self.sid).touch()
                loaded.append(self.sid)
            return self.returncode

    def sleep(seconds: float) -> None:
        tick[0] += seconds
        clock.on(seconds=seconds)

    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path)
    monkeypatch.setattr(lake, "build_catalog", lambda: [])
    monkeypatch.setattr(subprocess, "Popen", Program)
    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(time, "monotonic", lambda: tick[0])
    lake.run_all(1, 0.0, COUNTIES)
    assert loaded == COUNTIES


def test_a_build_says_when_it_could_not_give_its_site_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket = Refusing()
    bucket.refusals = 3
    monkeypatch.setenv("SITE_LEASE", "1")
    monkeypatch.setattr(lake, "LAKE", tmp_path)
    monkeypatch.setattr(lake, "_store", lambda: make_store(bucket))
    monkeypatch.setattr(lake, "build_command", lambda *_: 0)
    monkeypatch.setattr(site_lease, "groups", lambda s: [Group("site.one")])
    note = site_lease.kept_note(tmp_path, COUNTIES[0])
    assert lake.main(["build", COUNTIES[0]]) == 0
    assert note.exists()
    monkeypatch.setattr(site_lease, "groups", lambda s: [Group("site.two")])
    assert lake.main(["build", COUNTIES[0]]) == 0
    assert not note.exists()


def test_busy_sources_do_not_take_every_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Six sources of one website that another machine reads for five days, and one that is free:
    a run takes six, every six hours."""
    monkeypatch.setattr(lake, "LAKE", tmp_path)
    monkeypatch.setenv("SITE_LEASE", "1")
    bucket = Bucket()
    monkeypatch.setattr(lake, "_store", lambda: make_store(bucket))
    monkeypatch.setattr(site_lease, "groups", lambda s: [Group(s.partition(".")[2][:4])])
    busy, free = [f"xx.busy{i}.parcels" for i in range(6)], "xx.free.parcels"
    for sid in (*busy, free):
        src = tmp_path / sid
        src.mkdir()
        (src / "_plan.json").write_text('[{"p": "1"}]')
        (src / "_counts.json").write_text('{"parcel": 5}')
        at = T0 - timedelta(days=10 if sid == free else 20)
        (src / "_refreshed.json").write_text(json.dumps({"at": at.isoformat(), "counts": {}}))
    acquire(make_store(bucket), [Group("busy")], "a five-day load elsewhere")
    for run in range(2):
        now = T0 + timedelta(hours=6 * run)
        places = refresh.due(tmp_path, now, [RULE], [*busy, free])[:6]
        if free in places:
            break
        for sid in places:
            src = tmp_path / sid
            (src / "_counts.json").unlink()
            (src / lake_sync.UNACCEPTED).write_text("rebuild")
            assert lake.main(["build", sid]) == site_lease.BUSY
            assert refresh.finish(sid, tmp_path, now, RULE) is None
            assert refresh.failed_try(src) is None  # nothing failed
            (src / "_counts.json").write_text('{"parcel": 5}')
            (src / lake_sync.UNACCEPTED).unlink()
    assert run == 1
    assert set(busy) < set(refresh.due(tmp_path, now, [RULE], [*busy, free]))  # due all the same


def test_a_busy_site_keeps_the_record_of_failed_tries(tmp_path: Path) -> None:
    src = tmp_path / COUNTIES[0]
    src.mkdir()
    refresh.record_failure(src, T0, "shrank", "half the rows")
    refresh.record_busy(src, T0 + timedelta(hours=6))
    assert (refresh.failed_try(src) or {})["reason"] == "shrank"
    assert refresh.record_failure(src, T0 + timedelta(hours=12), "shrank", "again")["tries"] == 2


def test_a_second_stop_while_the_site_is_given_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """`timeout` stops the group, then the workflow runs pkill: two SIGTERMs."""
    bucket = Bucket()
    store = make_store(bucket)
    monkeypatch.setattr(site_lease, "groups", lambda s: NEBRASKA)

    def send(method: str, url: str, data: Any, headers: Any) -> Any:
        if method == "POST" and data and b'"released": true' in bytes(data):
            os.kill(os.getpid(), signal.SIGTERM)
        return bucket(method, url, data, headers)

    store.transport = send

    def load() -> int:
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(5)
        return 0

    with pytest.raises(SystemExit):
        site_lease.guarded(store, COUNTIES[0], load)
    acquire(make_store(bucket), NEBRASKA, "next")


def test_a_run_of_only_busy_sources_is_no_failed_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = COUNTIES[0]
    (tmp_path / sid).mkdir()
    (tmp_path / sid / "_plan.json").write_text("[{}]")
    (tmp_path / sid / lake_sync.UNACCEPTED).write_text("rebuild")
    site_lease.busy_note(tmp_path, sid).touch()
    monkeypatch.setattr(refresh, "rule_for", lambda s, r: RULE)
    assert refresh.main(["--lake", str(tmp_path), "finish", sid]) == 0
    assert (tmp_path / sid / "_refresh_failed.json").exists()  # only says when it was busy
    assert health_history.refresh_alerts(tmp_path, T0) == []
    monkeypatch.setattr(site_lease, "busy_note", lambda lake, s: tmp_path / "none")
    assert refresh.main(["--lake", str(tmp_path), "finish", sid]) == 1


def test_a_stop_while_the_site_is_taken_leaves_no_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The signal arrives while storage answers the request that made the lock."""
    bucket = Bucket()
    store = make_store(bucket)
    monkeypatch.setattr(site_lease, "groups", lambda s: NEBRASKA)

    def send(method: str, url: str, data: Any, headers: Any) -> Any:
        out = bucket(method, url, data, headers)
        if method == "POST" and "_locks" in url and b'"released": true' not in bytes(data):
            os.kill(os.getpid(), signal.SIGTERM)
        return out

    store.transport = send
    loaded: list[int] = []

    def load() -> int:
        loaded.append(1)
        return 0

    with pytest.raises(SystemExit) as stopped:
        site_lease.guarded(store, COUNTIES[0], load)
    assert stopped.value.code == 128 + signal.SIGTERM and not loaded
    acquire(make_store(bucket), NEBRASKA, "next")


def test_a_site_kept_because_its_vendor_is_full_is_noted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The site is taken, the vendor's group is full, and storage refuses to take the site back."""
    bucket = Refusing()
    bucket.refusals = 3
    monkeypatch.setattr(site_lease, "groups", lambda s: [Group("site.a"), Group("group.t")])
    acquire(make_store(bucket), [Group("group.t")], "another loader")
    kept = tmp_path / "kept"
    assert site_lease.guarded(make_store(bucket), COUNTIES[0], lambda: 0, kept) == site_lease.BUSY
    assert kept.exists()


@pytest.mark.parametrize("every_time", [False, True])
def test_a_site_an_earlier_run_kept_is_waited_for_but_not_for_ever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, every_time: bool
) -> None:
    tick = [0.0]
    site_lease.kept_note(tmp_path, COUNTIES[0]).touch()

    class Program:
        returncode = 0

        def __init__(self, command: list[str], **_: Any) -> None:
            self.sid = command[-1]

        def poll(self) -> int:
            note = site_lease.kept_note(tmp_path, self.sid)
            note.touch() if every_time else note.unlink(missing_ok=True)
            self.returncode = site_lease.BUSY if every_time or tick[0] < 1700 else 0
            return self.returncode

    def sleep(seconds: float) -> None:
        tick[0] += seconds
        assert tick[0] < 24 * 3600, "still waiting after a day"

    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path)
    monkeypatch.setattr(lake, "build_catalog", lambda: [])
    monkeypatch.setattr(subprocess, "Popen", Program)
    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(time, "monotonic", lambda: tick[0])
    lake.run_all(2, 0.0, COUNTIES)
    assert tick[0] > 1700


def test_a_busy_note_says_nothing_about_a_later_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sid = COUNTIES[0]
    monkeypatch.setattr(refresh, "rule_for", lambda s, r: RULE)
    site_lease.busy_note(tmp_path, sid).touch()
    assert refresh.main(["--lake", str(tmp_path), "finish", sid]) == 0  # never polled: no folder
    (tmp_path / sid).mkdir()
    (tmp_path / sid / "_plan.json").write_text("[{}]")
    (tmp_path / sid / lake_sync.START_FAILED).write_text("its parts could not be pulled")
    site_lease.busy_note(tmp_path, sid).touch()
    assert refresh.main(["--lake", str(tmp_path), "finish", sid]) == 1
    assert "not started" in capsys.readouterr().out


def test_a_lock_that_may_have_been_made_is_noted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Storage makes the lock, its answer is lost, and it cannot be asked afterwards."""
    bucket, down = Bucket(), [False]
    monkeypatch.setattr(site_lease, "groups", lambda s: [Group("site.a")])

    def send(method: str, url: str, data: Any, headers: Any) -> Any:
        out = None if down[0] else bucket(method, url, data, headers)
        down[0] = down[0] or (method == "POST" and "_locks/site" in url)
        if down[0]:
            raise TimeoutError("timed out")
        return out

    store = make_store(bucket)
    store.transport = send
    kept = tmp_path / "kept"
    with pytest.raises(OSError, match="may be locked"):
        site_lease.guarded(store, COUNTIES[0], lambda: 0, kept)
    assert kept.exists()


def test_a_stop_while_a_busy_site_is_asked_for_is_a_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    bucket = Bucket()
    monkeypatch.setattr(site_lease, "groups", lambda s: [Group("site.a")])
    acquire(make_store(bucket), [Group("site.a")], "another loader")
    store = make_store(bucket)

    def send(method: str, url: str, data: Any, headers: Any) -> Any:
        if not signalled:
            signalled.append(1)
            os.kill(os.getpid(), signal.SIGTERM)
        return bucket(method, url, data, headers)

    signalled: list[int] = []
    store.transport = send
    with pytest.raises(SystemExit) as stopped:
        site_lease.guarded(store, COUNTIES[0], lambda: 0)
    assert stopped.value.code == 128 + signal.SIGTERM
