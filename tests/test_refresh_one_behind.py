"""A refresh run is not failed by one source that another loader took further meanwhile. Three
runs of 2026-12-28 to 30 refreshed everything else and ended red for ia.polk.sheriff_writs."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from equity import alarms, lake, lake_sync, refresh

from .test_lake_sync import FakeBucket, make_store

NOW = datetime(2026, 12, 30, tzinfo=UTC)
POLK = "ia.polk.sheriff_writs"


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> FakeBucket:
    bucket, real = FakeBucket(), lake_sync.Store
    monkeypatch.setattr(lake_sync, "Store", lambda **kw: real(**{**kw, "transport": bucket,
                        "sleep": lambda s: None, "log": lambda m: None}))  # fmt: skip
    return bucket


def source(folder: Path, sid: str, who: str, done: int, of: int = 3) -> None:
    src = folder / sid
    (src / "instrument").mkdir(parents=True, exist_ok=True)
    (src / "_parts").mkdir(exist_ok=True)
    (src / "_plan.json").write_text(json.dumps([{"day": str(i)} for i in range(of)]))
    for i in range(done):
        (src / "instrument" / f"{i:05d}.parquet").write_text(f"{who} {i}")
        (src / "_parts" / f"{i:05d}.json").write_text(
            json.dumps({"params": {"day": str(i)}, "counts": {"instrument": 1}, "build": who})
        )
    if done == of:
        (src / "_counts.json").write_text(json.dumps({"instrument": of}))


def run(folder: Path, *ids: str) -> int:
    """The last step of the refresh workflow."""
    return lake_sync.main(["--lake", str(folder), "push", "--mirror", "--only", *ids])


def test_one_source_behind_is_skipped_with_a_warning_and_the_others_are_stored(
    bucket: FakeBucket, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source(tmp_path / "loader", "aa.writs", "loader", 3)
    lake_sync.main(["--lake", str(tmp_path / "loader"), "push"])
    here = tmp_path / "refresh"
    source(here, "aa.writs", "refresh", 1)
    for sid in ("bb.list", "cc.list"):
        source(here, sid, "refresh", 3)
    capsys.readouterr()
    assert run(here, "aa.writs", "bb.list", "cc.list") == 0
    out = capsys.readouterr().out
    assert "::warning::aa.writs: skipped" in out
    done = "".join(f"{s}: refreshed\n" for s in ("aa.writs", "bb.list", "cc.list"))
    work = alarms.count_work("refresh", done + out)
    assert (work.done, work.failed) == (2, 1)
    assert bucket.objects["aa.writs/instrument/00000.parquet"] == b"loader 0"
    assert {"bb.list/_counts.json", "cc.list/_counts.json"} <= bucket.objects.keys()


@pytest.mark.parametrize("ids", [("aa.writs", "bb.list", "cc.list"), ("aa.writs",)])
def test_several_behind_or_the_only_one_still_fail(
    bucket: FakeBucket, tmp_path: Path, ids: tuple[str, ...]
) -> None:
    for sid in ("aa.writs", "bb.list"):
        source(tmp_path / "loader", sid, "loader", 3)
        source(tmp_path / "refresh", sid, "refresh", 1)
    source(tmp_path / "refresh", "cc.list", "refresh", 3)
    lake_sync.main(["--lake", str(tmp_path / "loader"), "push"])
    assert run(tmp_path / "refresh", *ids) == 3


def test_a_source_that_is_overtaken_every_time_is_reported(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    """The other loader never looks at storage again: it pushes what it reads (--watch)."""
    theirs, history = tmp_path / "loader", tmp_path / "health"
    bucket.objects["health/2026-12-30.json"] = b"{}"
    source(theirs, "aa.writs", "loader", 1, of=9)
    lake_sync.main(["--lake", str(theirs), "push"])
    for n in (1, 2, 3):
        here = tmp_path / f"refresh{n}"
        source(here, "bb.list", "refresh", 3)
        source(theirs, "aa.writs", "loader", 1 + n, of=9)
        lake_sync.main(["--lake", str(theirs), "push"])
        before = {k: v for k, v in bucket.objects.items() if k.startswith("aa.writs/")}
        source(here, "aa.writs", "refresh", 0, of=9)
        assert run(here, "aa.writs", "bb.list") == 0
        assert before == {k: v for k, v in bucket.objects.items() if k.startswith("aa.writs/")}
        assert lake_sync.main(["--lake", str(theirs), "push"]) == 0
        alarms.fetch_latest(make_store(bucket), history)
        found = alarms.overtaken_problems(json.loads((history / alarms.SKIPPED).read_text()))
        assert [p.key for p in found] == ["overtaken:aa.writs"] * (n == 3)
    mine = tmp_path / "fourth"  # then a run stores it: nothing to report
    lake_sync.main(["--lake", str(mine), "pull-state", "--only", "aa.writs"])
    source(mine, "aa.writs", "loader", 9, of=9)
    source(mine, "bb.list", "refresh", 3)
    assert run(mine, "aa.writs", "bb.list") == 0
    alarms.fetch_latest(make_store(bucket), history)
    assert not alarms.overtaken_problems(json.loads((history / alarms.SKIPPED).read_text()))


def test_the_alarms_count_a_skipped_source_as_github_logs_it() -> None:
    log = ("aa: refreshed\nbb: build not finished\ncc: refreshed\n2026-12-30T00:00:00.0Z "
           "##[warning]{}: skipped, another loader stored more of it meanwhile; x\n")  # fmt: skip
    for skipped, done in (("aa", 1), ("bb", 2)):
        work = alarms.count_work("refresh", log.format(skipped))
        assert (work.done, work.failed) == (done, 1)


def test_nothing_else_stored_is_a_failure(bucket: FakeBucket, tmp_path: Path) -> None:
    source(tmp_path / "loader", "aa.writs", "loader", 3)
    lake_sync.main(["--lake", str(tmp_path / "loader"), "push"])
    here = tmp_path / "refresh"
    source(here, "aa.writs", "refresh", 1)
    source(here, "bb.held", "refresh", 3)
    (here / "bb.held" / "_unaccepted").write_text("rebuild")
    assert run(here, "aa.writs", "bb.held", "cc.not_here") == 3


def test_a_first_load_has_one_loader(tmp_path: Path) -> None:
    """The refresh and the hosted loader both built it, hence the parts it was behind."""
    rules = refresh.rules()
    source(tmp_path, POLK, "loader", 2)
    assert any(POLK in g["sources"].split() for g in lake.host_groups(tmp_path))
    assert refresh.due(tmp_path, NOW, rules, [POLK]) == []
    source(tmp_path, POLK, "loader", 3)  # finished: from now on it is polled, and only here
    assert not any(POLK in g["sources"].split() for g in lake.host_groups(tmp_path))
    assert refresh.due(tmp_path, NOW, rules, [POLK]) == [POLK]


def test_every_polled_source_is_loaded_by_someone(tmp_path: Path) -> None:
    """With nothing stored yet, each is either due here or in a group of the hosted loader."""
    rules = refresh.rules()
    polled = {s for s in refresh.registered()
              if (r := refresh.rule_for(s, rules)) and r.mode == "append"}  # fmt: skip
    hosted = {s for g in lake.host_groups(tmp_path) for s in g["sources"].split()}
    due = set(refresh.due(tmp_path, NOW + timedelta(days=1), rules, sorted(polled)))
    assert not due & hosted and polled - due <= hosted
