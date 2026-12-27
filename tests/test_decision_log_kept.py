"""A person's decision survives the weekly match, which runs on a machine that keeps nothing.
Synthetic ids, a storage fake."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from equity import match_review as mr
from equity.lake_sync import Store, push_dir
from equity.matching import decisions
from tests.test_lake_sync import FakeBucket
from tests.test_match_review import DEBTOR, MATCHES, OWNER, log_rows, rule_run


def person(out: Path, level: str = "rejected") -> None:
    mr.decide(out, DEBTOR, OWNER, level, "reviewer", "checked by hand")


def weekly(store: Store, out: Path, matches: list = MATCHES, during: object = None) -> None:  # type: ignore[type-arg]
    """The steps of .github/workflows/match.yml for one state."""
    decisions.join_log(store, "zz", out)
    rule_run(out, matches)
    if callable(during):
        during()
    decisions.join_log(store, "zz", out)
    push_dir(store, out, "derived/zz")
    shutil.rmtree(out)


@pytest.fixture
def store() -> Store:
    return Store(transport=FakeBucket(), sleep=lambda _: None, retries=0, log=lambda _: None)


def by_person(store: Store, out: Path) -> int:
    decisions.join_log(store, "zz", out)
    return len(log_rows(out, "decided_by = 'reviewer' AND superseded_at IS NULL"))


def test_a_decision_survives_and_one_made_during_the_run_too(store: Store, tmp_path: Path) -> None:
    runner, laptop = tmp_path / "runner", tmp_path / "laptop"
    weekly(store, runner)
    decisions.join_log(store, "zz", laptop)
    person(laptop)
    n = len(log_rows(laptop, "decided_by = 'reviewer'"))
    assert n > 0

    def save() -> None:
        decisions.join_log(store, "zz", laptop)
        store.upload(f"derived/zz/{decisions.LOG}", laptop / decisions.LOG)

    weekly(store, runner, during=save)
    assert by_person(store, tmp_path / "a") == n
    weekly(store, runner)
    assert by_person(store, tmp_path / "b") == n
    rows = log_rows(tmp_path / "b")
    assert len({r[0] for r in rows}) == len(rows) == len(MATCHES) + n


def test_a_rule_decision_made_again_is_in_force_again(store: Store, tmp_path: Path) -> None:
    out = tmp_path / "r"
    weekly(store, out)
    weekly(store, out, MATCHES[1:])
    decisions.join_log(store, "zz", tmp_path / "a")
    assert len(log_rows(tmp_path / "a", "superseded_at IS NOT NULL")) == 1
    weekly(store, out)
    decisions.join_log(store, "zz", tmp_path / "b")
    assert log_rows(tmp_path / "b", "superseded_at IS NOT NULL") == []


def test_a_stored_log_that_cannot_be_read_stops_the_run(store: Store, tmp_path: Path) -> None:
    assert decisions.join_log(store, "zz", tmp_path / "new") == 0  # a run's first time
    store.upload(f"derived/zz/{decisions.LOG}", b"not parquet")
    with pytest.raises(Exception, match=r"(?i)parquet"):
        decisions.join_log(store, "zz", tmp_path / "x")
    with pytest.raises(ValueError, match="bad run name"):
        decisions.join_log(store, "../zz", tmp_path / "x")


def test_the_command_line(
    store: Store,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(decisions, "Store", lambda **_: store)
    args = ["--run", "ZZ", "--derived", str(tmp_path)]
    assert decisions.main(["save", *args]) == 1  # nothing to store
    rule_run(tmp_path / "zz")
    person(tmp_path / "zz")
    assert decisions.main(["save", *args]) == 0
    shutil.rmtree(tmp_path / "zz")
    assert decisions.main(["join", *args]) == 0
    assert log_rows(tmp_path / "zz", "decided_by = 'reviewer'")
    assert "stored decisions added" in capsys.readouterr().out


def test_the_weekly_workflow_joins_before_matching_and_before_the_upload() -> None:
    text = Path(".github/workflows/match.yml").read_text()
    join, match, up = "decisions join", 'matching.resolve --state "$state" > ', "push-dir"
    assert text.count(join) == 2
    assert text.index(join) < text.index(match) < text.rindex(join) < text.index(up)
