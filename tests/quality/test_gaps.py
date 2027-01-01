"""Long stretches a finished source holds next to nothing for (quality/gaps.py)."""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest

from equity.quality import gaps

START = date(2024, 1, 1)  # a Monday


def bundle(count: Callable[[date], int], days: int = 7 * 60, table: str = "instrument",
           read: Callable[[date], bool] = lambda d: True) -> dict[str, str]:  # fmt: skip
    """A build record: `count` records on each working day from START on."""
    out = {"_plan.json": "[]"}
    for i in range(days):
        d = START + timedelta(i)
        if read(d):
            n = count(d) if d.weekday() < 5 else 0
            mark = {"params": {"day": d.isoformat()}, "counts": {table: n} if n else {}}
            out[f"_parts/{i:05d}.json"] = json.dumps(mark)
    return out


def between(first: date, last: date) -> Callable[[date], int]:
    return lambda d: 0 if first <= d <= last else 20


def test_a_long_hole_is_found_with_its_edges_and_size() -> None:
    (g,) = gaps.of_source("xx.a", bundle(between(date(2024, 7, 1), date(2024, 8, 25))))
    assert (g.first, g.last, g.held, g.going) == (date(2024, 7, 1), date(2024, 8, 25), 0, False)
    assert (g.table, g.periods, g.missing) == ("instrument", 8, 800)


def test_a_hole_of_more_than_a_year_with_a_trickle_in_it_is_one_gap() -> None:
    def count(d: date) -> int:
        inside = date(2024, 7, 1) <= d <= date(2025, 9, 28)
        return (1 if d.weekday() == 2 else 0) if inside else 20

    (g,) = gaps.of_source("xx.a", bundle(count, days=7 * 120))
    assert (g.first, g.last, g.held) == (date(2024, 7, 1), date(2025, 9, 28), 65)


def test_a_source_that_falls_silent_is_still_going() -> None:
    (g,) = gaps.of_source("xx.a", bundle(between(date(2024, 9, 2), date(2030, 1, 1))))
    assert g.going and g.first == date(2024, 9, 2)


def test_judgments_that_stop_while_the_cases_go_on() -> None:
    cases = bundle(lambda d: 30, table="court_case")
    fewer = between(date(2024, 9, 2), date(2030, 1, 1))
    for k, v in cases.items():
        if k.startswith("_parts/"):
            mark = json.loads(v)
            day = date.fromisoformat(mark["params"]["day"])
            if day.weekday() < 5:
                mark["counts"]["judgment"] = fewer(day)
            cases[k] = json.dumps(mark)
    assert [(g.table, g.going) for g in gaps.of_source("xx.a", cases)] == [("judgment", True)]


@pytest.mark.parametrize("count", [
    between(date(2024, 12, 23), date(2025, 1, 5)),  # two weeks: an office's holidays
    lambda d: 1 if d.weekday() == 0 else 0,  # a small county
    lambda d: 20 if d >= date(2024, 7, 1) else 0,  # records that begin later
    lambda d: 5 if d >= date(2024, 7, 1) else 20,  # fewer, not none
])  # fmt: skip
def test_no_gap(count: Callable[[date], int]) -> None:
    assert gaps.of_source("xx.a", bundle(count)) == []


def test_days_not_read_yet_are_not_a_gap() -> None:
    def read(d: date) -> bool:
        return not date(2024, 7, 1) <= d <= date(2024, 10, 1)

    assert gaps.of_source("xx.a", bundle(lambda d: 20, read=read)) == []


def test_a_source_read_by_month() -> None:
    marks = {}
    for i in range(24):
        month = f"{2023 + i // 12}-{i % 12 + 1:02d}"
        counts = {} if month in ("2024-03", "2024-04", "2024-05") else {"judgment": 40}
        marks[f"_parts/{i:05d}.json"] = json.dumps({"params": {"month": month}, "counts": counts})
    (g,) = gaps.of_source("xx.a", marks)
    assert (g.first, g.last, g.missing) == (date(2024, 3, 1), date(2024, 5, 31), 120)


def test_a_source_without_dates_has_none() -> None:
    whole = {"_parts/00000.json": json.dumps({"params": {}, "counts": {"parcel": 9}})}
    assert gaps.of_source("xx.a", whole) == []


def test_the_command_reads_what_is_stored_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    kept = json.dumps(bundle(between(date(2024, 7, 1), date(2024, 8, 25)))).encode()
    asked: list[str] = []

    class Stored:
        def __init__(self, **_: object) -> None: ...

        def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
            return {}, ["xx.a", "xx.gone", "_locks"]

        def download(self, key: str) -> bytes:
            asked.append(key)
            if key.startswith("xx.gone/"):
                raise OSError("no such file")
            return kept

    monkeypatch.setattr(gaps, "Store", Stored)
    assert gaps.main(["--out", str(tmp_path)]) == 1  # one could not be read
    said = capsys.readouterr()
    assert "| `xx.a` | instrument | 2024-07-01 | 2024-08-25 | 0 | 800 |  |" in said.out
    assert "xx.gone: not read" in said.err and "1 sources read, 1 with a gap" in said.out
    assert gaps.main(["xx.a", "--out", str(tmp_path)]) == 0
    assert sorted(asked) == ["xx.a/_state.json", "xx.gone/_state.json"]
    assert gaps.main(["--offline", "--out", str(tmp_path)]) == 0


def test_a_source_with_no_record_here_is_not_called_free_of_gaps(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert gaps.main(["xx.typo", "--offline", "--out", str(tmp_path)]) == 1
    said = capsys.readouterr()
    assert "xx.typo: not read" in said.err and "0 sources read, 0 with a gap" in said.out


def test_offline_reads_a_loaders_own_lake_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "xx.a").mkdir()
    state = json.dumps(bundle(between(date(2024, 7, 1), date(2024, 8, 25))))
    (tmp_path / "xx.a" / "_state.json").write_text(state)
    for asked in (["xx.a"], []):
        assert gaps.main([*asked, "--offline", "--out", str(tmp_path)]) == 0
        assert "1 sources read, 1 with a gap" in capsys.readouterr().out


def test_a_finished_build_says_its_gaps(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    parts = tmp_path / "xx.a" / "_parts"
    parts.mkdir(parents=True)
    for name, mark in bundle(between(date(2024, 7, 1), date(2024, 8, 25))).items():
        if name.startswith("_parts/"):
            (tmp_path / "xx.a" / name).write_text(mark)
    assert len(gaps.note_gaps(tmp_path / "xx.a")) == 1
    assert capsys.readouterr().out == (
        "quality warning xx.a: 2024-07-01 to 2024-08-25 hold 0 instrument records, about 800 "
        "fewer than usual: read one of these days again\n"
    )


def test_the_loader_looks_for_gaps_when_a_build_finishes() -> None:
    from equity import lake

    assert "note_gaps(out)" in inspect.getsource(lake.build)
