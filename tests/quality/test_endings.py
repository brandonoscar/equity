"""equity.quality.endings: endings per source and year, and the alarm on a sharp drop."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from equity.quality import endings

A, B, NONE = "xx.test.court_a", "xx.test.court_b", "xx.test.court_none"


def _lake(tmp_path: Path, ended: dict[str, int], n: int = 400) -> Path:
    """n judgments per source, entered 2020 and 2021 by halves; the first ended[src] of them
    satisfied, every tenth of the rest vacated in source B."""
    lake = tmp_path / "lake"
    con = duckdb.connect()
    for src, k in ended.items():
        for table in ("judgment", "judgment_event"):
            (lake / src / table).mkdir(parents=True, exist_ok=True)
        con.execute(f"""COPY (SELECT 'r' || i AS row_id, '{src}' AS source_id, 'j' || i AS
                        judgment_uid, DATE '2020-01-01' + INTERVAL (i % 2) YEAR AS entered_on,
                        NULL::TIMESTAMP AS superseded_at FROM range({n}) t(i))
                        TO '{(lake / src / "judgment" / "p.parquet").as_posix()}'
                        (FORMAT PARQUET)""")  # fmt: skip
        con.execute(f"""COPY (SELECT 'e' || i AS row_id, '{src}' AS source_id, 'j' || i AS
                        judgment_uid, CASE WHEN i < {k} THEN 'satisfied' ELSE 'vacated' END
                        AS event, DATE '2023-01-01' AS event_date, NULL::DECIMAL(14,2) AS amount
                        FROM range({n}) t(i)
                        WHERE i < {k} OR ('{src}' = '{B}' AND i % 10 = 0))
                        TO '{(lake / src / "judgment_event" / "p.parquet").as_posix()}'
                        (FORMAT PARQUET)""")  # fmt: skip
    return lake


def test_measure_counts_by_source_year_and_reason(tmp_path: Path) -> None:
    lake = _lake(tmp_path, {A: 100, B: 40, NONE: 0})
    got = {m.source_id: m for m in endings.measure(lake, [A, B, NONE])}
    assert (got[A].judgments, got[A].ended, got[A].label) == (400, 100, "prints endings")
    assert got[A].years["2020"].by_reason == {"satisfied": 50}
    assert got[B].ended == 40 + 36  # 40 satisfied, then every tenth of the rest vacated
    assert sum(y.by_reason.get("vacated", 0) for y in got[B].years.values()) == 36
    assert got[NONE].label == "never prints endings"
    round_trip = endings.from_json(json.loads(json.dumps(endings.to_json(got.values()))))
    assert endings.to_json(round_trip) == endings.to_json(got.values())


def test_a_planted_drop_raises_the_alarm_and_a_small_one_does_not(tmp_path: Path) -> None:
    before = endings.measure(_lake(tmp_path / "1", {A: 200, B: 100, NONE: 0}), [A, B, NONE])
    # A loses 3 of every 4 endings (planted); B loses 1 in 10 (normal churn)
    after = endings.measure(_lake(tmp_path / "2", {A: 50, B: 90, NONE: 0}), [A, B, NONE])
    alarms = endings.compare(before, after)
    assert [(a.source_id, a.why) for a in alarms] == [
        (A, "ending rate fell from 50.0% to 12.5%")]  # fmt: skip
    assert endings.compare(before, before) == []


def test_endings_that_vanish_raise_the_alarm(tmp_path: Path) -> None:
    before = endings.measure(_lake(tmp_path / "1", {A: 20}), [A])  # 5%: under MIN_POINTS
    after = endings.measure(_lake(tmp_path / "2", {A: 0}), [A])
    assert [a.why for a in endings.compare(before, after)] == ["had 20 endings, now none"]


def test_too_few_judgments_or_new_years_do_not_alarm(tmp_path: Path) -> None:
    small = endings.measure(_lake(tmp_path / "1", {A: 40}, n=80), [A])
    gone = endings.measure(_lake(tmp_path / "2", {A: 0}, n=80), [A])
    assert endings.compare(small, gone) == []  # under MIN_JUDGMENTS judgments


def test_cli_compare_exits_1_on_an_alarm(tmp_path: Path) -> None:
    for name, k in (("before", 200), ("after", 10)):
        lake = _lake(tmp_path / name, {A: k})
        assert endings.main(["measure", "--lake", str(lake), A,
                             "--out", str(tmp_path / f"{name}.json")]) == 0  # fmt: skip
    assert endings.main(["compare", str(tmp_path / "before.json"),
                         str(tmp_path / "after.json")]) == 1  # fmt: skip
    assert endings.main(["compare", str(tmp_path / "before.json"),
                         str(tmp_path / "before.json")]) == 0  # fmt: skip
